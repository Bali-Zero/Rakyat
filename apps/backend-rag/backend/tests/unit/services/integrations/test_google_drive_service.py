"""
Unit tests for GoogleDriveService.

Tests OAuth flow, token management, and file operations
with all external dependencies mocked.
"""

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_mock_response(status_code: int = 200, json_data: dict | None = None) -> MagicMock:
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status_code
    resp.json.return_value = json_data or {}
    resp.headers = {"content-type": "application/json"}
    return resp


def _make_pool(conn: AsyncMock | None = None):
    """Create a properly mocked asyncpg pool with async context manager."""
    pool = MagicMock()
    conn = conn or AsyncMock()

    class _Ctx:
        async def __aenter__(self) -> AsyncMock:
            return conn

        async def __aexit__(self, *args: Any) -> None:
            pass

    pool.acquire = MagicMock(return_value=_Ctx())
    pool._conn = conn
    return pool, conn


def _make_service(
    *,
    client_id: str = "test-client-id",
    client_secret: str = "test-client-secret",
    redirect_uri: str = "https://example.com/callback",
    root_folder_id: str | None = "root-folder-123",
    pool=None,
    conn=None,
):
    """Create GoogleDriveService with mock db_pool and settings."""
    mock_settings = MagicMock()
    mock_settings.google_drive_client_id = client_id
    mock_settings.google_drive_client_secret = client_secret
    mock_settings.google_drive_redirect_uri = redirect_uri
    mock_settings.google_drive_root_folder_id = root_folder_id

    if pool is None:
        pool, conn = _make_pool(conn)

    with patch(
        "backend.services.integrations.google_drive_service.settings",
        mock_settings,
    ):
        from backend.services.integrations.google_drive_service import (
            GoogleDriveService,
        )

        svc = GoogleDriveService(db_pool=pool)

    return svc, pool, conn


# ---------------------------------------------------------------------------
# Tests: Static / configuration helpers
# ---------------------------------------------------------------------------


class TestSanitizeDriveQueryString:
    def test_no_special_chars(self):
        from backend.services.integrations.google_drive_service import GoogleDriveService

        assert GoogleDriveService._sanitize_drive_query_string("hello world") == "hello world"

    def test_single_quote_escaped(self):
        from backend.services.integrations.google_drive_service import GoogleDriveService

        assert GoogleDriveService._sanitize_drive_query_string("it's a test") == "it\\'s a test"

    def test_backslash_escaped(self):
        from backend.services.integrations.google_drive_service import GoogleDriveService

        assert GoogleDriveService._sanitize_drive_query_string("a\\b") == "a\\\\b"

    def test_both_escaped(self):
        from backend.services.integrations.google_drive_service import GoogleDriveService

        result = GoogleDriveService._sanitize_drive_query_string("it's a \\test")
        assert result == "it\\'s a \\\\test"


class TestIsConfigured:
    def test_configured_when_both_present(self):
        svc, _, _ = _make_service()
        assert svc.is_configured() is True

    def test_not_configured_missing_client_id(self):
        svc, _, _ = _make_service(client_id="")
        assert svc.is_configured() is False

    def test_not_configured_missing_secret(self):
        svc, _, _ = _make_service(client_secret="")
        assert svc.is_configured() is False


class TestGetAuthorizationUrl:
    def test_returns_url_with_params(self):
        svc, _, _ = _make_service()
        url = svc.get_authorization_url(state="csrf-token-123")
        assert "accounts.google.com" in url
        assert "client_id=test-client-id" in url
        assert "state=csrf-token-123" in url
        assert "access_type=offline" in url

    def test_raises_when_not_configured(self):
        svc, _, _ = _make_service(client_id="", client_secret="")
        with pytest.raises(ValueError, match="not configured"):
            svc.get_authorization_url(state="x")


# ---------------------------------------------------------------------------
# Tests: HTTP client lifecycle
# ---------------------------------------------------------------------------


class TestGetClient:
    def test_creates_client_on_first_call(self):
        svc, _, _ = _make_service()
        client = svc._get_client()
        assert isinstance(client, httpx.AsyncClient)

    def test_reuses_open_client(self):
        svc, _, _ = _make_service()
        c1 = svc._get_client()
        c2 = svc._get_client()
        assert c1 is c2


@pytest.mark.asyncio
class TestClose:
    async def test_close_open_client(self):
        svc, _, _ = _make_service()
        mock_client = AsyncMock()
        mock_client.is_closed = False
        svc._client = mock_client
        await svc.close()
        mock_client.aclose.assert_awaited_once()

    async def test_close_already_closed(self):
        svc, _, _ = _make_service()
        mock_client = AsyncMock()
        mock_client.is_closed = True
        svc._client = mock_client
        await svc.close()
        mock_client.aclose.assert_not_awaited()

    async def test_close_no_client(self):
        svc, _, _ = _make_service()
        assert svc._client is None
        await svc.close()
        # No client was ever created: close() must be a safe no-op and must
        # not create/assign one as a side effect.
        assert svc._client is None


# ---------------------------------------------------------------------------
# Tests: Token exchange
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestExchangeCode:
    async def test_successful_exchange(self):
        svc, _, conn = _make_service()
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.post.return_value = _make_mock_response(
            200,
            {"access_token": "at-123", "refresh_token": "rt-456", "expires_in": 3600},
        )
        svc._client = mock_client

        result = await svc.exchange_code("auth-code", "user-1")
        assert result["access_token"] == "at-123"
        conn.execute.assert_awaited_once()

    async def test_exchange_failure(self):
        svc, _, _ = _make_service()
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.post.return_value = _make_mock_response(
            400,
            {"error": "invalid_grant", "error_description": "Bad code"},
        )
        svc._client = mock_client

        with pytest.raises(ValueError, match="Bad code"):
            await svc.exchange_code("bad-code", "user-1")


# ---------------------------------------------------------------------------
# Tests: Token refresh
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestGetValidToken:
    async def test_returns_valid_token(self):
        future = datetime.now(timezone.utc) + timedelta(hours=1)
        conn = AsyncMock()
        conn.fetchrow.return_value = {
            "access_token": "valid-token",
            "refresh_token": "rt",
            "expires_at": future,
        }
        svc, _, _ = _make_service(conn=conn)

        result = await svc.get_valid_token("user-1")
        assert result == "valid-token"

    async def test_returns_none_no_token(self):
        conn = AsyncMock()
        conn.fetchrow.return_value = None
        svc, _, _ = _make_service(conn=conn)

        result = await svc.get_valid_token("user-1")
        assert result is None

    async def test_refreshes_expired_token(self):
        past = datetime.now(timezone.utc) - timedelta(hours=1)
        conn = AsyncMock()
        conn.fetchrow.return_value = {
            "access_token": "expired-token",
            "refresh_token": "rt-valid",
            "expires_at": past,
        }
        svc, _, _ = _make_service(conn=conn)

        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.post.return_value = _make_mock_response(
            200,
            {"access_token": "new-token", "expires_in": 3600},
        )
        svc._client = mock_client

        result = await svc.get_valid_token("user-1")
        assert result == "new-token"

    async def test_returns_none_expired_no_refresh(self):
        past = datetime.now(timezone.utc) - timedelta(hours=1)
        conn = AsyncMock()
        conn.fetchrow.return_value = {
            "access_token": "expired",
            "refresh_token": None,
            "expires_at": past,
        }
        svc, _, _ = _make_service(conn=conn)

        result = await svc.get_valid_token("user-1")
        assert result is None


@pytest.mark.asyncio
class TestRefreshToken:
    async def test_refresh_failure_returns_none(self):
        svc, _, _ = _make_service()
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.post.return_value = _make_mock_response(401, {})
        svc._client = mock_client

        result = await svc._refresh_token("user-1", "bad-rt")
        assert result is None


# ---------------------------------------------------------------------------
# Tests: Connection check / disconnect
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestIsConnected:
    async def test_connected_when_valid_token(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        assert await svc.is_connected("user-1") is True

    async def test_not_connected_when_no_token(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value=None)
        assert await svc.is_connected("user-1") is False


@pytest.mark.asyncio
class TestDisconnect:
    async def test_disconnect_with_existing_token(self):
        conn = AsyncMock()
        conn.fetchrow.return_value = {"access_token": "to-revoke"}
        svc, _, _ = _make_service(conn=conn)

        mock_client = AsyncMock()
        mock_client.is_closed = False
        svc._client = mock_client

        result = await svc.disconnect("user-1")
        assert result is True
        mock_client.post.assert_awaited_once()
        conn.execute.assert_awaited_once()

    async def test_disconnect_no_existing_token(self):
        conn = AsyncMock()
        conn.fetchrow.return_value = None
        svc, _, _ = _make_service(conn=conn)

        result = await svc.disconnect("user-1")
        assert result is True


# ---------------------------------------------------------------------------
# Tests: File operations
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestListFiles:
    async def test_list_files_success(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token-123")

        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.get.return_value = _make_mock_response(
            200,
            {"files": [{"id": "f1", "name": "doc.pdf"}], "nextPageToken": "page2"},
        )
        svc._client = mock_client

        result = await svc.list_files("user-1")
        assert len(result["files"]) == 1
        assert result["next_page_token"] == "page2"

    async def test_list_files_not_connected(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value=None)
        with pytest.raises(ValueError, match="not connected"):
            await svc.list_files("user-1")

    async def test_list_files_api_error(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.get.return_value = _make_mock_response(403, {"error": {"message": "Forbidden"}})
        svc._client = mock_client
        with pytest.raises(ValueError, match="Forbidden"):
            await svc.list_files("user-1")


@pytest.mark.asyncio
class TestGetFile:
    async def test_get_file_success(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.get.return_value = _make_mock_response(200, {"id": "f1", "name": "test.pdf"})
        svc._client = mock_client
        result = await svc.get_file("user-1", "f1")
        assert result["name"] == "test.pdf"

    async def test_get_file_not_connected(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value=None)
        with pytest.raises(ValueError, match="not connected"):
            await svc.get_file("user-1", "f1")


@pytest.mark.asyncio
class TestSearchFiles:
    async def test_search_returns_results(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.get.return_value = _make_mock_response(200, {"files": [{"id": "f1"}]})
        svc._client = mock_client
        result = await svc.search_files("user-1", "passport")
        assert len(result) == 1

    async def test_search_empty_on_failure(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.get.return_value = _make_mock_response(500, {})
        svc._client = mock_client
        result = await svc.search_files("user-1", "passport")
        assert result == []


@pytest.mark.asyncio
class TestGetFolderPath:
    async def test_folder_path_traversal(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.get.side_effect = [
            _make_mock_response(200, {"id": "f1", "name": "Sub", "parents": ["root-folder-123"]}),
        ]
        svc._client = mock_client
        result = await svc.get_folder_path("user-1", "f1")
        assert len(result) == 1
        assert result[0]["name"] == "Sub"


@pytest.mark.asyncio
class TestGetUserFolder:
    async def test_finds_user_folder(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.get.return_value = _make_mock_response(
            200, {"files": [{"id": "uf-1", "name": "Anton"}]}
        )
        svc._client = mock_client
        result = await svc.get_user_folder("user-1", "anton@balizero.com")
        assert result["name"] == "Anton"

    async def test_returns_none_when_no_token(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value=None)
        result = await svc.get_user_folder("user-1", "anton@balizero.com")
        assert result is None


@pytest.mark.asyncio
class TestCreateFolder:
    async def test_create_success(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.post.return_value = _make_mock_response(
            200, {"id": "nf", "name": "tf", "webViewLink": "url"}
        )
        svc._client = mock_client
        result = await svc.create_folder("user-1", "tf", parent_id="p1")
        assert result["id"] == "nf"

    async def test_create_failure(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.post.return_value = _make_mock_response(
            403, {"error": {"message": "quota exceeded"}}
        )
        svc._client = mock_client
        with pytest.raises(ValueError, match="quota exceeded"):
            await svc.create_folder("user-1", "tf")


@pytest.mark.asyncio
class TestListFolderFiles:
    async def test_list_with_pagination(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.get.return_value = _make_mock_response(
            200,
            {
                "files": [
                    {
                        "id": "f1",
                        "name": "a.pdf",
                        "mimeType": "application/pdf",
                        "size": "1024",
                        "modifiedTime": "2026-01-01",
                        "createdTime": "2026-01-01",
                    },
                    {"id": "f2", "name": "b/", "mimeType": "application/vnd.google-apps.folder"},
                ],
            },
        )
        svc._client = mock_client
        result = await svc.list_folder_files("user-1", "folder-1", limit=10, offset=0)
        assert result["total"] == 2
        assert result["files"][0]["size_bytes"] == 1024
        assert result["files"][1]["is_folder"] is True

    async def test_cursor_pagination_uses_page_token(self):
        """When page_token is provided, Drive pageToken param is sent and result uses cursor."""
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.get.return_value = _make_mock_response(
            200,
            {
                "files": [
                    {
                        "id": "f3",
                        "name": "c.pdf",
                        "mimeType": "application/pdf",
                        "size": "512",
                        "modifiedTime": "2026-01-01",
                        "createdTime": "2026-01-01",
                    }
                ],
                "nextPageToken": "cursor-next",
            },
        )
        svc._client = mock_client
        result = await svc.list_folder_files(
            "user-1", "folder-1", limit=50, page_token="cursor-abc"
        )
        # pageToken must appear in the params sent to Drive
        call_params = mock_client.get.call_args[1]["params"]
        assert call_params.get("pageToken") == "cursor-abc"
        assert result["next_page_token"] == "cursor-next"
        assert result["has_more"] is True
        assert result["files"][0]["id"] == "f3"

    async def test_no_page_token_returns_none_when_no_more(self):
        """Without page_token and no more data, next_page_token is None and has_more False."""
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.get.return_value = _make_mock_response(
            200,
            {
                "files": [
                    {
                        "id": "f1",
                        "name": "a.pdf",
                        "mimeType": "application/pdf",
                        "size": "100",
                        "modifiedTime": "2026-01-01",
                        "createdTime": "2026-01-01",
                    }
                ],
            },
        )
        svc._client = mock_client
        result = await svc.list_folder_files("user-1", "folder-1", limit=10, offset=0)
        assert result["next_page_token"] is None
        assert result["has_more"] is False


@pytest.mark.asyncio
class TestUploadFileToFolder:
    async def test_upload_success(self):
        svc, _, _ = _make_service()
        svc.get_valid_token = AsyncMock(return_value="token")
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.post.return_value = _make_mock_response(
            200, {"id": "up1", "name": "p.pdf", "size": "2048"}
        )
        mock_client.patch.return_value = _make_mock_response(200, {})
        svc._client = mock_client

        result = await svc.upload_file_to_folder("user-1", "f1", b"PDF", "p.pdf")
        assert result["id"] == "up1"
        assert result["download_url"] == "/api/documents/proxy/up1"


@pytest.mark.asyncio
class TestGetFolderStats:
    async def test_delegates_to_get_folder_structure(self):
        svc, _, _ = _make_service()
        svc.get_folder_structure = AsyncMock(
            return_value={
                "root_folder_id": "r1",
                "folders": [
                    {
                        "name": "00_Profile",
                        "file_count": 5,
                        "total_size_bytes": 1048576,
                        "last_modified": None,
                    }
                ],
                "total_files": 5,
                "total_size_bytes": 1048576,
            }
        )
        result = await svc.get_folder_stats("user-1", "r1")
        assert result["total_files"] == 5
        assert result["total_size_mb"] == 1.0
        assert "00_Profile" in result["by_category"]


_PATH_REWRITING_IDS = [
    "../about",
    "abc/permissions",
    "abc?alt=media",
    "abc#frag",
    "abc%2Fpermissions",
    "a b",
    "abc.def",
    "abc\n",
    "a" * 257,
]


def _connected_service_with_client():
    svc, _, _ = _make_service()
    svc.get_valid_token = AsyncMock(return_value="token")
    mock_client = AsyncMock()
    mock_client.is_closed = False
    svc._client = mock_client
    return svc, mock_client


@pytest.mark.asyncio
class TestDriveIdIsOnePathSegment:
    @pytest.mark.parametrize("bad", [*_PATH_REWRITING_IDS, "", None, 12])
    async def test_get_file_refuses_before_any_request(self, bad):
        svc, mock_client = _connected_service_with_client()
        with pytest.raises(ValueError, match="Malformed Drive id"):
            await svc.get_file("user-1", bad)
        mock_client.get.assert_not_called()
        svc.get_valid_token.assert_not_called()

    @pytest.mark.parametrize("bad", _PATH_REWRITING_IDS)
    async def test_get_folder_path_refuses_before_any_request(self, bad):
        svc, mock_client = _connected_service_with_client()
        with pytest.raises(ValueError, match="Malformed Drive id"):
            await svc.get_folder_path("user-1", bad)
        svc.get_valid_token.assert_not_called()
        mock_client.get.assert_not_called()

    async def test_get_folder_path_checks_the_parent_drive_answered_with(self):
        svc, mock_client = _connected_service_with_client()
        mock_client.get.side_effect = [
            _make_mock_response(200, {"id": "f1", "name": "Sub", "parents": ["up/../about"]}),
        ]
        with pytest.raises(ValueError, match="Malformed Drive id"):
            await svc.get_folder_path("user-1", "f1")
        assert mock_client.get.call_count == 1

    @pytest.mark.parametrize("good", ["f1", "root-folder-123", "1MUzGL73pcbY_-", "A" * 256])
    async def test_an_id_or_alias_of_one_segment_reaches_drive_unchanged(self, good):
        svc, mock_client = _connected_service_with_client()
        mock_client.get.return_value = _make_mock_response(200, {"id": good, "name": "x"})
        assert (await svc.get_file("user-1", good))["id"] == good
        assert mock_client.get.call_args.args[0] == f"{svc.API_BASE}/files/{good}"

    @pytest.mark.parametrize("bad", _PATH_REWRITING_IDS)
    async def test_upload_checks_the_id_drive_answered_with(self, bad):
        svc, mock_client = _connected_service_with_client()
        mock_client.post.return_value = _make_mock_response(200, {"id": bad, "name": "p.pdf"})
        with pytest.raises(ValueError, match="Malformed Drive id"):
            await svc.upload_file_to_folder("user-1", "f1", b"PDF", "p.pdf")
        mock_client.patch.assert_not_called()

    async def test_upload_sends_the_content_to_the_id_drive_answered_with(self):
        svc, mock_client = _connected_service_with_client()
        mock_client.post.return_value = _make_mock_response(200, {"id": "up1", "name": "p.pdf"})
        mock_client.patch.return_value = _make_mock_response(200, {})
        await svc.upload_file_to_folder("user-1", "f1", b"PDF", "p.pdf")
        assert mock_client.patch.call_args.args[0] == f"{svc.API_BASE}/files/up1"

    @pytest.mark.parametrize(
        "bad", [*_PATH_REWRITING_IDS, "x' in parents or name contains 'a", "f1'"]
    )
    async def test_list_files_refuses_a_folder_id_before_any_request(self, bad):
        """The folder id sits between quotes in the Drive search string: one
        that holds a quote ends the string and adds a clause of the caller's."""
        svc, mock_client = _connected_service_with_client()
        with pytest.raises(ValueError, match="Malformed Drive id"):
            await svc.list_files("user-1", folder_id=bad)
        svc.get_valid_token.assert_not_called()
        mock_client.get.assert_not_called()

    @pytest.mark.parametrize("good", ["root", "f1", "1MUzGL73pcbY_-", "A" * 256])
    async def test_list_files_searches_inside_the_folder_it_checked(self, good):
        svc, mock_client = _connected_service_with_client()
        mock_client.get.return_value = _make_mock_response(200, {"files": []})
        await svc.list_files("user-1", folder_id=good)
        params = mock_client.get.call_args.kwargs["params"]
        assert params["q"] == f"'{good}' in parents and trashed = false"

    async def test_list_files_with_an_empty_folder_id_lists_the_root(self):
        svc, mock_client = _connected_service_with_client()
        mock_client.get.return_value = _make_mock_response(200, {"files": []})
        await svc.list_files("user-1", folder_id="")
        params = mock_client.get.call_args.kwargs["params"]
        assert params["q"] == f"'{svc.root_folder_id or 'root'}' in parents and trashed = false"

    def test_each_url_is_built_from_the_value_the_check_returned(self):
        """A check whose result is dropped still refuses, but nothing ties the
        URL to it, and a new URL site has to be counted here before it ships."""
        import inspect

        from backend.services.integrations.google_drive_service import GoogleDriveService

        src = inspect.getsource(GoogleDriveService)
        assert src.count("        file_id = _drive_id_segment(file_id)\n") == 2
        assert src.count("            folder_id = _drive_id_segment(folder_id)\n") == 2
        assert src.count("            current_id = _drive_id_segment(current_id)\n") == 1
        # list_folder_files: the folder id it writes into a Drive search string.
        assert src.count("\n        folder_id = _drive_id_segment(folder_id)\n") == 1
        # get_folder_structure: the root id and each subfolder id Drive answered with.
        assert src.count("\n        root_folder_id = _drive_id_segment(root_folder_id)\n") == 1
        assert src.count('            folder_id = _drive_id_segment(subfolder["id"])\n') == 1
        assert src.count("_drive_id_segment(") == 8
        assert src.count("{self.API_BASE}/files/{file_id}") == 2
        assert src.count("{self.API_BASE}/files/{current_id}") == 1
        assert src.count("/files/{") == 3

    @pytest.mark.parametrize(
        "bad", [*_PATH_REWRITING_IDS, "x' in parents or name contains 'a", "f1'", "", None]
    )
    async def test_folder_structure_refuses_a_root_id_before_any_request(self, bad):
        """get_folder_structure writes the root id between quotes in a Drive
        search string, as list_files does with its folder id."""
        svc, mock_client = _connected_service_with_client()
        with pytest.raises(ValueError, match="Malformed Drive id"):
            await svc.get_folder_structure("user-1", bad)
        svc.get_valid_token.assert_not_called()
        mock_client.get.assert_not_called()

    async def test_folder_stats_refuses_through_the_structure(self):
        svc, mock_client = _connected_service_with_client()
        with pytest.raises(ValueError, match="Malformed Drive id"):
            await svc.get_folder_stats("user-1", "x' in parents or name contains 'a")
        svc.get_valid_token.assert_not_called()
        mock_client.get.assert_not_called()

    @pytest.mark.parametrize("good", ["root", "f1", "1MUzGL73pcbY_-", "A" * 256])
    async def test_folder_structure_searches_inside_the_root_it_checked(self, good):
        svc, mock_client = _connected_service_with_client()
        mock_client.get.side_effect = [
            _make_mock_response(200, {"files": [{"id": "sub-1", "name": "00_Profile"}]}),
            _make_mock_response(200, {"files": [{"id": "x1", "size": "10"}]}),
        ]
        result = await svc.get_folder_structure("user-1", good)
        queries = [call.kwargs["params"]["q"] for call in mock_client.get.call_args_list]
        assert queries == [
            f"'{good}' in parents and mimeType = 'application/vnd.google-apps.folder'"
            " and trashed = false",
            "'sub-1' in parents and trashed = false",
        ]
        assert result["root_folder_id"] == good
        assert [(f["id"], f["file_count"]) for f in result["folders"]] == [("sub-1", 1)]

    @pytest.mark.parametrize("bad", ["s1' in parents or name contains 'a", "../about", ""])
    async def test_folder_structure_checks_the_subfolder_id_drive_answered_with(self, bad):
        svc, mock_client = _connected_service_with_client()
        mock_client.get.side_effect = [
            _make_mock_response(200, {"files": [{"id": bad, "name": "Sub"}]}),
        ]
        with pytest.raises(ValueError, match="Malformed Drive id"):
            await svc.get_folder_structure("user-1", "f1")
        assert mock_client.get.call_count == 1

    async def test_the_root_alias_and_an_empty_id_ask_drive_nothing(self):
        svc, mock_client = _connected_service_with_client()
        assert await svc.get_folder_path("user-1", "root") == []
        assert await svc.get_folder_path("user-1", "") == []
        mock_client.get.assert_not_called()
