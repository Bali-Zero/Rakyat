"""Regression: the clients LIST must not inline base64 data-URI avatars.

Live 2026-07-10: GET /api/crm/clients?limit=200 returned ~7.5MB because
`avatar_url` holds base64 data:image blobs (avg ~20KB, max 518KB, 383 clients).
The list now returns `avatar_url=None` + `has_avatar=True` for data-URI avatars
(http URLs pass through), and the image is served lazily by
GET /api/crm/clients/{id}/avatar.
"""

import base64
import traceback

import pytest
from fastapi import HTTPException

from backend.app.setup.route_walk import iter_leaf_routes


class TestClientResponseHasAvatar:
    def test_field_present_default_false(self):
        from backend.app.routers.crm_clients import ClientResponse

        assert "has_avatar" in ClientResponse.model_fields
        assert ClientResponse.model_fields["has_avatar"].default is False


class TestAvatarRouteRegistered:
    def test_route_registered(self):
        from backend.app.routers import crm_clients

        paths = [r.path for r in iter_leaf_routes(crm_clients.router)]
        assert "/api/crm/clients/{client_id}/avatar" in paths


class TestAvatarEndpoint:
    """Exercise the decode/redirect/404 branches directly."""

    @staticmethod
    def _pool(avatar_value):
        from unittest.mock import AsyncMock, MagicMock

        conn = MagicMock()
        conn.fetchval = AsyncMock(return_value=avatar_value)

        class _Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *a):
                return None

        pool = MagicMock()
        pool.acquire = MagicMock(return_value=_Ctx())
        return pool

    @pytest.fixture(autouse=True)
    def _patch_access(self, monkeypatch):
        # verify_client_access is imported into the router module namespace.
        from unittest.mock import AsyncMock

        import backend.app.routers.crm_clients as mod

        monkeypatch.setattr(mod, "verify_client_access", AsyncMock(return_value=None))

    @pytest.mark.asyncio
    async def test_data_uri_returns_image_bytes(self):
        from backend.app.routers.crm_clients import get_client_avatar

        payload = b"\xff\xd8\xff\xe0hello-jpeg"
        b64 = base64.b64encode(payload).decode()
        data_uri = f"data:image/png;base64,{b64}"

        resp = await get_client_avatar(
            client_id=1, db_pool=self._pool(data_uri), current_user={"email": "z@balizero.com"}
        )
        assert resp.body == payload
        assert resp.media_type == "image/png"
        assert "max-age" in resp.headers.get("cache-control", "")

    @pytest.mark.asyncio
    async def test_http_url_redirects(self):
        from backend.app.routers.crm_clients import get_client_avatar

        resp = await get_client_avatar(
            client_id=1,
            db_pool=self._pool("https://cdn.example.com/a.jpg"),
            current_user={"email": "z@balizero.com"},
        )
        assert resp.status_code == 302
        assert resp.headers["location"] == "https://cdn.example.com/a.jpg"

    @staticmethod
    def _storage(monkeypatch, content_type="image/png", fails=None):
        """Our storage, holding one photo."""
        import io
        from unittest.mock import MagicMock

        from backend.services.canva_renderer_v2 import _tigris
        from backend.services.crm import client_photos

        s3 = MagicMock()
        s3.get_object.side_effect = fails or (
            lambda **_: {"Body": io.BytesIO(b"photo"), "ContentType": content_type}
        )
        monkeypatch.setattr(client_photos, "_store", lambda: s3)
        return s3, f"https://{_tigris.PUBLIC_HOST}/client-avatar/1/ab12cd34.png"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("stored", "sent"), [("image/png", "image/png"), ("text/html", "image/jpeg")]
    )
    async def test_photo_in_our_storage_is_read_with_our_key(self, monkeypatch, stored, sent):
        """No redirect: the browser never learns an address that opens without a login."""
        from backend.app.routers.crm_clients import get_client_avatar
        from backend.services.canva_renderer_v2 import _tigris

        s3, url = self._storage(monkeypatch, stored)
        resp = await get_client_avatar(
            client_id=1, db_pool=self._pool(url), current_user={"email": "z@balizero.com"}
        )
        assert (resp.status_code, resp.body, resp.media_type) == (200, b"photo", sent)
        assert "location" not in resp.headers
        assert resp.headers["cache-control"].startswith("private")
        s3.get_object.assert_called_once_with(
            Bucket=_tigris.BUCKET, Key="client-avatar/1/ab12cd34.png"
        )

    @pytest.mark.asyncio
    async def test_who_may_not_see_the_client_gets_no_photo(self, monkeypatch):
        from unittest.mock import AsyncMock

        import backend.app.routers.crm_clients as mod

        s3, url = self._storage(monkeypatch)
        refuse = AsyncMock(side_effect=HTTPException(status_code=403, detail="no"))
        monkeypatch.setattr(mod, "verify_client_access", refuse)
        with pytest.raises(HTTPException) as exc:
            await mod.get_client_avatar(
                client_id=1, db_pool=self._pool(url), current_user={"email": "x@balizero.com"}
            )
        assert exc.value.status_code == 403
        s3.get_object.assert_not_called()

    @pytest.mark.asyncio
    async def test_storage_down_is_502_and_names_no_address(self, monkeypatch, caplog):
        from backend.app.routers.crm_clients import get_client_avatar

        _, url = self._storage(monkeypatch, fails=RuntimeError("client-avatar/1/ab12cd34.png"))
        with pytest.raises(HTTPException) as exc:
            await get_client_avatar(
                client_id=1, db_pool=self._pool(url), current_user={"email": "z@balizero.com"}
            )
        assert exc.value.status_code == 502
        assert "ab12cd34" not in caplog.text + str(exc.value.detail)
        # Nor in the chain of errors, which is what the error tracker records.
        assert "ab12cd34" not in "".join(traceback.format_exception(exc.value))

    @pytest.mark.asyncio
    async def test_photo_missing_from_the_storage_is_no_photo(self, monkeypatch, caplog):
        from botocore.exceptions import ClientError

        from backend.app.routers.crm_clients import get_client_avatar

        missing = ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        _, url = self._storage(monkeypatch, fails=missing)
        with pytest.raises(HTTPException) as exc:
            await get_client_avatar(
                client_id=1, db_pool=self._pool(url), current_user={"email": "z@balizero.com"}
            )
        assert exc.value.status_code == 404
        assert caplog.text == ""

    @pytest.mark.asyncio
    async def test_stalled_storage_keeps_waiting_only_the_photos(self, monkeypatch):
        """Everything else that leaves the event loop shares one small pool: photos stay out of it."""
        import asyncio
        import threading

        from backend.app.routers.crm_clients import get_client_avatar
        from backend.services.crm import client_photos

        back, threads = threading.Event(), []

        def stalled(**_):
            threads.append(threading.current_thread().name)
            back.wait(5)
            raise RuntimeError("down")

        _, url = self._storage(monkeypatch, fails=stalled)
        monkeypatch.setattr(client_photos, "_LIMIT_S", 0.2)
        asking = [
            get_client_avatar(
                client_id=1, db_pool=self._pool(url), current_user={"email": "z@balizero.com"}
            )
            for _ in range(client_photos._THREADS + 4)
        ]
        try:
            refused = await asyncio.gather(*asking, return_exceptions=True)
        finally:
            back.set()
        assert {answer.status_code for answer in refused} == {502}
        # The last four never got a thread, and gave up their place.
        assert len(threads) == client_photos._THREADS
        assert all(name.startswith("client-photo") for name in threads)

    def test_the_storage_client_gives_up_soon_and_is_built_once(self, monkeypatch):
        from backend.services.canva_renderer_v2 import _tigris
        from backend.services.crm import client_photos

        built = []
        monkeypatch.setattr(
            _tigris, "get_s3_client", lambda config: built.append(config) or "client"
        )
        client_photos._new_store.cache_clear()
        try:
            assert [client_photos._store(), client_photos._store()] == ["client", "client"]
        finally:
            client_photos._new_store.cache_clear()
        (config,) = built
        assert (config.connect_timeout, config.read_timeout) == (2, 5)
        assert config.retries["total_max_attempts"] == 2

    @pytest.mark.asyncio
    async def test_other_files_of_the_same_storage_still_redirect(self, monkeypatch):
        """Only photos of clients are read here: the public covers stay public."""
        from backend.app.routers.crm_clients import get_client_avatar
        from backend.services.canva_renderer_v2 import _tigris

        s3, _ = self._storage(monkeypatch)
        url = f"https://{_tigris.PUBLIC_HOST}/wr2-pdf/cover.png"
        resp = await get_client_avatar(
            client_id=1, db_pool=self._pool(url), current_user={"email": "z@balizero.com"}
        )
        assert resp.status_code == 302
        s3.get_object.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_avatar_is_404(self):
        from backend.app.routers.crm_clients import get_client_avatar

        with pytest.raises(HTTPException) as exc:
            await get_client_avatar(
                client_id=1, db_pool=self._pool(None), current_user={"email": "z@balizero.com"}
            )
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_malformed_data_uri_is_422(self):
        from backend.app.routers.crm_clients import get_client_avatar

        with pytest.raises(HTTPException) as exc:
            await get_client_avatar(
                client_id=1,
                db_pool=self._pool("data:image/png;base64,!!!not-base64!!!"),
                current_user={"email": "z@balizero.com"},
            )
        assert exc.value.status_code == 422
