"""
Tests for GitHubPublisher.

Covers:
- Path traversal validation (_validate_path)
- is_configured property
- _get_headers (no token leak)
- check_file_exists (mocked httpx)
- upload_file happy-path and error handling
- create_commit_with_files path validation
- close() lifecycle
"""

import base64
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.integrations.github_publisher import (
    GitHubPublisher,
    GitHubPublisherError,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_publisher(
    token: str = "ghp_fake",
    owner: str = "org",
    repo: str = "repo",
) -> GitHubPublisher:
    with patch("backend.services.integrations.github_publisher.settings") as mock_settings:
        mock_settings.github_token = token
        mock_settings.github_owner = owner
        mock_settings.github_repo = repo
        pub = GitHubPublisher()
    return pub


# ---------------------------------------------------------------------------
# _validate_path
# ---------------------------------------------------------------------------


class TestValidatePath:
    def test_normal_path_unchanged(self):
        assert (
            GitHubPublisher._validate_path("content/articles/foo.mdx") == "content/articles/foo.mdx"
        )

    def test_leading_slash_stripped(self):
        assert GitHubPublisher._validate_path("/content/foo.mdx") == "content/foo.mdx"

    def test_dot_dot_segment_rejected(self):
        with pytest.raises(ValueError, match="traversal"):
            GitHubPublisher._validate_path("../../etc/passwd")

    def test_dot_dot_in_middle_rejected(self):
        with pytest.raises(ValueError, match="traversal"):
            GitHubPublisher._validate_path("content/../../../etc/passwd")

    def test_dot_dot_at_end_rejected(self):
        with pytest.raises(ValueError, match="traversal"):
            GitHubPublisher._validate_path("content/..")

    def test_null_byte_rejected(self):
        with pytest.raises(ValueError, match="control characters"):
            GitHubPublisher._validate_path("content/foo\x00bar.mdx")

    def test_empty_path_rejected(self):
        with pytest.raises(ValueError, match="empty"):
            GitHubPublisher._validate_path("")

    def test_slash_only_rejected(self):
        # After stripping leading slash → empty string → rejected
        with pytest.raises(ValueError, match="empty"):
            GitHubPublisher._validate_path("/")

    def test_nested_valid_path(self):
        result = GitHubPublisher._validate_path("a/b/c/d.txt")
        assert result == "a/b/c/d.txt"


# ---------------------------------------------------------------------------
# is_configured
# ---------------------------------------------------------------------------


class TestIsConfigured:
    def test_configured_when_all_set(self):
        pub = _make_publisher()
        assert pub.is_configured is True

    def test_not_configured_when_token_missing(self):
        pub = _make_publisher(token="")
        assert pub.is_configured is False

    def test_not_configured_when_owner_missing(self):
        pub = _make_publisher(owner="")
        assert pub.is_configured is False

    def test_not_configured_when_repo_missing(self):
        pub = _make_publisher(repo="")
        assert pub.is_configured is False


# ---------------------------------------------------------------------------
# _get_headers
# ---------------------------------------------------------------------------


class TestGetHeaders:
    def test_contains_bearer_token(self):
        pub = _make_publisher(token="ghp_secret123")
        headers = pub._get_headers()
        assert headers["Authorization"] == "Bearer ghp_secret123"
        assert "application/vnd.github" in headers["Accept"]

    def test_token_not_logged(self):
        """Ensures the token value is encapsulated and not exposed via repr."""
        pub = _make_publisher(token="ghp_supersecret")
        pub._get_headers()  # side-effect call; we only check str(pub) below
        # The header dict is fine to use internally but we verify no accidental exposure.
        assert "ghp_supersecret" not in str(pub)


# ---------------------------------------------------------------------------
# _get_client
# ---------------------------------------------------------------------------


class TestGetClient:
    @pytest.mark.asyncio
    async def test_client_follows_redirects(self):
        """A renamed/transferred repo answers 301 on its old owner/repo path;
        without follow_redirects every publish fails as a bare
        "GitHub publish failed" (2026-08-28, 2026-09-04)."""
        pub = GitHubPublisher(token="t", owner="o", repo="r")
        try:
            assert pub._get_client().follow_redirects is True
        finally:
            await pub.close()


# ---------------------------------------------------------------------------
# close()
# ---------------------------------------------------------------------------


class TestClose:
    @pytest.mark.asyncio
    async def test_close_calls_aclose(self):
        pub = _make_publisher()
        mock_client = AsyncMock()
        mock_client.is_closed = False
        pub._client = mock_client
        await pub.close()
        mock_client.aclose.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_close_skips_already_closed(self):
        pub = _make_publisher()
        mock_client = AsyncMock()
        mock_client.is_closed = True
        pub._client = mock_client
        await pub.close()
        mock_client.aclose.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_close_safe_when_no_client(self):
        pub = _make_publisher()
        pub._client = None
        await pub.close()
        assert pub._client is None


# ---------------------------------------------------------------------------
# check_file_exists
# ---------------------------------------------------------------------------


class TestCheckFileExists:
    @pytest.mark.asyncio
    async def test_returns_true_when_200(self):
        pub = _make_publisher()
        mock_resp = MagicMock()
        mock_resp.status_code = 200

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_resp)
        mock_client.is_closed = False
        pub._client = mock_client

        result = await pub.check_file_exists("content/foo.mdx")
        assert result is True

    @pytest.mark.asyncio
    async def test_returns_false_when_404(self):
        pub = _make_publisher()
        mock_resp = MagicMock()
        mock_resp.status_code = 404

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_resp)
        mock_client.is_closed = False
        pub._client = mock_client

        result = await pub.check_file_exists("content/missing.mdx")
        assert result is False

    @pytest.mark.asyncio
    async def test_raises_on_traversal_path(self):
        pub = _make_publisher()
        with pytest.raises(ValueError, match="traversal"):
            await pub.check_file_exists("../../etc/passwd")

    @pytest.mark.asyncio
    async def test_raises_when_not_configured(self):
        pub = _make_publisher(token="")
        with pytest.raises(GitHubPublisherError, match="not configured"):
            await pub.check_file_exists("content/foo.mdx")


class TestGetFileContent:
    @pytest.mark.asyncio
    async def test_decodes_utf8_base64_content(self):
        pub = _make_publisher()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "content": base64.b64encode(b'{"hero_main":"story"}\n').decode()
        }
        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_resp)
        mock_client.is_closed = False
        pub._client = mock_client

        content = await pub.get_file_content(
            "apps/mouth/src/content/homepage-layout.json"
        )

        assert content == '{"hero_main":"story"}\n'

    @pytest.mark.asyncio
    async def test_non_200_is_an_error(self):
        pub = _make_publisher()
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_resp.text = "not found"
        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_resp)
        mock_client.is_closed = False
        pub._client = mock_client

        with pytest.raises(GitHubPublisherError, match="Failed to read"):
            await pub.get_file_content("missing.json")


# ---------------------------------------------------------------------------
# upload_file
# ---------------------------------------------------------------------------


class TestUploadFile:
    def _make_upload_response(self, status_code: int = 201) -> MagicMock:
        mock_resp = MagicMock()
        mock_resp.status_code = status_code
        mock_resp.json.return_value = {
            "content": {"sha": "abc" * 13 + "x"},
            "commit": {
                "sha": "def" * 13 + "y",
                "html_url": "https://github.com/org/repo/commit/def",
            },
        }
        return mock_resp

    @pytest.mark.asyncio
    async def test_upload_new_file_success(self):
        pub = _make_publisher()

        # get_file_sha → file doesn't exist yet
        pub.get_file_sha = AsyncMock(return_value=None)

        mock_resp = self._make_upload_response(201)
        mock_client = AsyncMock()
        mock_client.put = AsyncMock(return_value=mock_resp)
        mock_client.is_closed = False
        pub._client = mock_client

        result = await pub.upload_file("content/new.mdx", "# Hello", "Add article")
        assert result["success"] is True
        assert result["path"] == "content/new.mdx"

    @pytest.mark.asyncio
    async def test_upload_existing_file_includes_sha(self):
        pub = _make_publisher()
        pub.get_file_sha = AsyncMock(return_value="existing-sha-12345")

        mock_resp = self._make_upload_response(200)
        captured_payload: dict = {}

        async def fake_put(url, **kwargs):
            captured_payload.update(kwargs.get("json", {}))
            return mock_resp

        mock_client = AsyncMock()
        mock_client.put = fake_put
        mock_client.is_closed = False
        pub._client = mock_client

        result = await pub.upload_file("content/existing.mdx", b"bytes content", "Update")
        assert result["success"] is True
        assert captured_payload.get("sha") == "existing-sha-12345"

    @pytest.mark.asyncio
    async def test_upload_raises_on_traversal_path(self):
        pub = _make_publisher()
        with pytest.raises(ValueError, match="traversal"):
            await pub.upload_file("../../secret", "content", "msg")

    @pytest.mark.asyncio
    async def test_upload_raises_on_api_error(self):
        pub = _make_publisher()
        pub.get_file_sha = AsyncMock(return_value=None)

        mock_resp = MagicMock()
        mock_resp.status_code = 422
        mock_resp.text = "Unprocessable Entity"
        mock_resp.json.return_value = {"message": "Unprocessable Entity"}
        mock_client = AsyncMock()
        mock_client.put = AsyncMock(return_value=mock_resp)
        mock_client.is_closed = False
        pub._client = mock_client

        with pytest.raises(GitHubPublisherError):
            await pub.upload_file("content/bad.mdx", "content", "msg")

    @pytest.mark.asyncio
    async def test_upload_string_content_encoded(self):
        pub = _make_publisher()
        pub.get_file_sha = AsyncMock(return_value=None)

        mock_resp = self._make_upload_response(201)
        captured_payload: dict = {}

        async def fake_put(url, **kwargs):
            captured_payload.update(kwargs.get("json", {}))
            return mock_resp

        mock_client = AsyncMock()
        mock_client.put = fake_put
        mock_client.is_closed = False
        pub._client = mock_client

        await pub.upload_file("content/str.mdx", "# Hello", "msg")
        # Content must be base64-encoded UTF-8
        decoded = base64.b64decode(captured_payload["content"]).decode("utf-8")
        assert decoded == "# Hello"


# ---------------------------------------------------------------------------
# create_commit_with_files — path validation
# ---------------------------------------------------------------------------


class TestCreateCommitWithFiles:
    @pytest.mark.asyncio
    async def test_rejects_traversal_in_files_list(self):
        pub = _make_publisher()
        files = [
            {"path": "content/ok.mdx", "content": "fine"},
            {"path": "../../etc/passwd", "content": "bad"},
        ]
        with pytest.raises(ValueError, match="traversal"):
            await pub.create_commit_with_files(files, "msg")

    @pytest.mark.asyncio
    async def test_raises_when_not_configured(self):
        pub = _make_publisher(token="")
        with pytest.raises(GitHubPublisherError, match="not configured"):
            await pub.create_commit_with_files([{"path": "a.mdx", "content": "x"}], "msg")

    @pytest.mark.asyncio
    async def test_idempotent_publication_resumes_existing_pr_without_new_commit(self):
        pub = _make_publisher()
        existing = {
            "success": True,
            "commit_sha": "existing-sha",
            "pull_request_number": 91,
            "idempotent": True,
        }
        pub._resume_publication_pull_request = AsyncMock(return_value=existing)

        result = await pub.create_commit_with_files(
            [{"path": "content/story.mdx", "content": "story"}],
            "feat(article): story",
            pull_request=True,
            idempotency_key="news_20260827_story",
        )

        assert result == existing
        pub._resume_publication_pull_request.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_long_distinct_idempotency_keys_use_distinct_branch_hashes(self):
        pub = _make_publisher()
        pub._resume_publication_pull_request = AsyncMock(
            return_value={"success": True, "idempotent": True}
        )
        common = "x" * 110

        await pub.create_commit_with_files(
            [{"path": "content/story.mdx", "content": "story"}],
            "feat(article): story",
            pull_request=True,
            idempotency_key=common + "a",
        )
        await pub.create_commit_with_files(
            [{"path": "content/story.mdx", "content": "story"}],
            "feat(article): story",
            pull_request=True,
            idempotency_key=common + "b",
        )

        branches = {
            call.kwargs["head_branch"]
            for call in pub._resume_publication_pull_request.await_args_list
        }
        assert len(branches) == 2

    @pytest.mark.asyncio
    async def test_absence_check_uses_same_parent_sha_and_blocks_collision(self):
        pub = _make_publisher()

        def response(status: int, payload: dict, text: str = "") -> MagicMock:
            item = MagicMock()
            item.status_code = status
            item.json.return_value = payload
            item.text = text
            return item

        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.get = AsyncMock(
            side_effect=[
                response(200, {"object": {"sha": "base-after-concurrent-merge"}}),
                response(200, {"tree": {"sha": "tree-after-concurrent-merge"}}),
                response(200, {"sha": "article-that-now-exists"}),
            ]
        )
        mock_client.post = AsyncMock()
        pub._client = mock_client

        with pytest.raises(GitHubPublisherError, match="already exists"):
            await pub.create_commit_with_files(
                [{"path": "content/story.mdx", "content": "replacement"}],
                "feat(article): story",
                must_not_exist_paths=["content/story.mdx"],
            )

        collision_call = mock_client.get.await_args_list[2]
        assert collision_call.kwargs["params"] == {
            "ref": "base-after-concurrent-merge"
        }
        mock_client.post.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_json_update_reads_document_from_exact_parent_sha(self):
        pub = _make_publisher()

        def response(status: int, payload: dict, text: str = "") -> MagicMock:
            item = MagicMock()
            item.status_code = status
            item.json.return_value = payload
            item.text = text
            return item

        layout = base64.b64encode(b'{"hero_2":"newer-concurrent-story"}\n').decode()
        mock_client = AsyncMock()
        mock_client.is_closed = False
        mock_client.get = AsyncMock(
            side_effect=[
                response(200, {"object": {"sha": "new-main-parent"}}),
                response(200, {"tree": {"sha": "new-main-tree"}}),
                response(200, {"content": layout}),
            ]
        )
        mock_client.post = AsyncMock(
            return_value=response(500, {}, "stop after same-parent proof")
        )
        pub._client = mock_client

        with pytest.raises(GitHubPublisherError, match="Failed to create blob"):
            await pub.create_commit_with_files(
                [],
                "feat(article): story",
                json_object_updates={
                    "apps/mouth/src/content/homepage-layout.json": {
                        "hero_3": "story"
                    }
                },
            )

        layout_read = mock_client.get.await_args_list[2]
        assert layout_read.kwargs["params"] == {"ref": "new-main-parent"}
        blob_payload = mock_client.post.await_args_list[-1].kwargs["json"]
        resolved = json.loads(base64.b64decode(blob_payload["content"]).decode())
        assert resolved == {
            "hero_2": "newer-concurrent-story",
            "hero_3": "story",
        }


_SUITE_AT = "2026-10-17T10:00:05Z"


def _resp(status: int = 200, payload: dict | None = None, text: str = "") -> MagicMock:
    item = MagicMock()
    item.status_code = status
    item.json.return_value = payload if payload is not None else {}
    item.text = text
    return item


# ---------------------------------------------------------------------------
# Publishing opens the PR and nothing else (LocalCI retired, RULED 2026-11-02:
# the Rakyat editorial merger merges bot PRs without looking at any label)
# ---------------------------------------------------------------------------


class _RecordingGitHub:
    """Answers every call a publish makes, including the retired label ones, and records them."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.is_closed = False

    async def get(self, url: str, **kwargs):
        self.calls.append(("GET", url))
        if "/check-suites" in url:
            return _resp(200, {"total_count": 1, "check_suites": [{"created_at": _SUITE_AT}]})
        if "/git/refs/heads/" in url:
            return _resp(200, {"object": {"sha": "b" * 40}})
        if "/git/commits/" in url:
            return _resp(200, {"tree": {"sha": "t" * 40}})
        if "/collaborators/" in url:
            return _resp(200, {"role_name": "admin"})
        raise AssertionError(f"unexpected GET {url}")

    async def post(self, url: str, **kwargs):
        self.calls.append(("POST", url))
        if url.endswith("/git/blobs") or url.endswith("/git/trees"):
            return _resp(201, {"sha": "x" * 40})
        if url.endswith("/git/commits"):
            return _resp(201, {"sha": "c" * 40})
        if "/issues/" in url and url.endswith("/labels"):
            return _resp(200, {})
        raise AssertionError(f"unexpected POST {url}")

    def urls(self, method: str) -> list[str]:
        return [u for m, u in self.calls if m == method]


def _publisher_on(fake: _RecordingGitHub) -> GitHubPublisher:
    pub = _make_publisher()
    pub._client = fake
    pub._create_branch_ref = AsyncMock()
    pub._create_pull_request = AsyncMock(
        return_value={"number": 77, "node_id": "PR_x", "html_url": "u"}
    )
    return pub


async def _publish(pub: GitHubPublisher) -> dict:
    return await pub.create_commit_with_files(
        [{"path": "content/story.mdx", "content": "story"}],
        "feat(article): story",
        pull_request=True,
    )


async def _resume(pub: GitHubPublisher) -> dict | None:
    fingerprint = "f" * 64
    pub._find_pull_request = AsyncMock(return_value=None)
    pub._get_branch_commit_sha = AsyncMock(return_value="d" * 40)
    pub._get_commit_message = AsyncMock(
        return_value=f"feat\n\n{pub._fingerprint_marker(fingerprint)}"
    )
    return await pub._resume_publication_pull_request(
        head_branch="auto-publish/k",
        base_branch="main",
        message="feat: x",
        files_count=1,
        publication_fingerprint=fingerprint,
    )


@pytest.fixture
def _sleep_probe():
    with patch("asyncio.sleep", AsyncMock()) as sleep:
        yield sleep


@pytest.mark.usefixtures("_sleep_probe")
class TestPublishingAppliesNoMergeLabel:
    @pytest.mark.asyncio
    async def test_create_path_posts_no_label_and_polls_no_check_suites(self, _sleep_probe):
        fake = _RecordingGitHub()
        result = await _publish(_publisher_on(fake))

        assert not [u for u in fake.urls("POST") if u.endswith("/labels")]
        assert not [u for u in fake.urls("GET") if "/check-suites" in u]
        _sleep_probe.assert_not_awaited()
        assert result["success"] is True
        assert result["pull_request_number"] == 77
        assert "merge_label_applied" not in result

    @pytest.mark.asyncio
    async def test_resume_path_posts_no_label_and_polls_no_check_suites(self, _sleep_probe):
        fake = _RecordingGitHub()
        result = await _resume(_publisher_on(fake))

        assert not [u for u in fake.urls("POST") if u.endswith("/labels")]
        assert not [u for u in fake.urls("GET") if "/check-suites" in u]
        _sleep_probe.assert_not_awaited()
        assert result is not None
        assert result["idempotent"] is True
        assert "merge_label_applied" not in result

    @pytest.mark.asyncio
    async def test_publishing_never_requests_github_auto_merge(self):
        """Rakyat main has no required check: auto-merge landed #45 before its checks finished."""
        fake = _RecordingGitHub()
        pub = _publisher_on(fake)
        result = await _publish(pub)

        assert not [u for u in fake.urls("POST") if u.endswith("/graphql")]
        assert result["success"] is True
        assert result["auto_merge_enabled"] is False
        assert "Auto-merge" not in pub._create_pull_request.await_args.kwargs["body"]

    @pytest.mark.asyncio
    async def test_resuming_a_publication_never_requests_github_auto_merge(self):
        fake = _RecordingGitHub()
        pub = _publisher_on(fake)
        result = await _resume(pub)

        assert not [u for u in fake.urls("POST") if u.endswith("/graphql")]
        assert result is not None
        assert result["auto_merge_enabled"] is False
        assert "Auto-merge" not in pub._create_pull_request.await_args.kwargs["body"]

    @pytest.mark.asyncio
    async def test_a_failed_pull_request_is_still_raised(self):
        fake = _RecordingGitHub()
        pub = _publisher_on(fake)
        pub._create_pull_request = AsyncMock(side_effect=GitHubPublisherError("PR refused"))

        with pytest.raises(GitHubPublisherError, match="PR refused"):
            await _publish(pub)
        assert not [u for u in fake.urls("POST") if u.endswith("/labels")]


def test_default_settings_target_bali_zero_rakyat(monkeypatch):
    """Settings defaults must point GitHubPublisher at Bali-Zero/Rakyat, never retired Teman2."""
    from backend.app.core.config import Settings

    monkeypatch.delenv("GITHUB_OWNER", raising=False)
    monkeypatch.delenv("GITHUB_REPO", raising=False)
    cfg = Settings(_env_file=None)
    assert cfg.github_owner == "Bali-Zero"
    assert cfg.github_repo == "Rakyat"


# ---------------------------------------------------------------------------
# A path or a branch name that goes into a URL
# ---------------------------------------------------------------------------

_PATHS_A_URL_KEEPS = [
    "apps/mouth/src/content/articles/business/a-story.mdx",
    "apps/mouth/src/content/homepage-layout.json",
    "apps/mouth/public/static/news/My Cover (1).jpg",
    "apps/mouth/public/static/news/caffè.jpg",
    "a",
]
_PATHS_A_URL_REWRITES = [
    "content/a?ref=other",
    "content/a#b",
    "content/%2e%2e/secrets",
    "content/a%2Fb",
    "content\\a",
    "content//a",
    "content/./a",
    "./a",
    ".",
    "content/.",
    "content/a/",
    "content/a\x7f",
]
_BRANCHES = ["main", "auto-publish/0123456789ab", "auto-publish/news_zz.story-0a1b2c", "a"]
_NOT_BRANCHES = [
    "",
    "main?x=1",
    "main#x",
    "main%2F..",
    "a b",
    "a\\b",
    "a//b",
    "/a",
    "a/",
    "a/../b",
    "..",
    ".a",
    "a/.b",
    "main\n",
]
_ONE_FILE = [{"path": "a.mdx", "content": "x"}]


def _publisher_with_a_recording_client() -> GitHubPublisher:
    pub = _make_publisher()
    pub._client = AsyncMock()
    pub._client.is_closed = False
    return pub


class TestAPathOrABranchInAUrl:
    @pytest.mark.parametrize("path", _PATHS_A_URL_KEEPS)
    def test_a_path_a_url_keeps_is_returned_as_it_is(self, path):
        assert GitHubPublisher._contents_path(path) == path

    def test_the_leading_slash_is_still_dropped(self):
        assert GitHubPublisher._contents_path("/content/a.mdx") == "content/a.mdx"

    @pytest.mark.parametrize("path", _PATHS_A_URL_REWRITES)
    def test_a_path_a_url_rewrites_is_refused(self, path):
        with pytest.raises(ValueError, match="not one URL path"):
            GitHubPublisher._contents_path(path)

    def test_the_older_refusals_keep_their_words(self):
        with pytest.raises(ValueError, match="traversal"):
            GitHubPublisher._contents_path("content/../a")
        with pytest.raises(ValueError, match="control characters"):
            GitHubPublisher._contents_path("content/a\nb")
        with pytest.raises(ValueError, match="must not be empty"):
            GitHubPublisher._contents_path("/")

    @pytest.mark.parametrize("path", ["static/news/cover #2.jpg", "static/news/50%.jpg", "a?b.jpg"])
    def test_a_path_of_the_tree_keeps_its_own_rule(self, path):
        # A tree path travels in a JSON body, never in a URL.
        assert GitHubPublisher._validate_path(path) == path

    @pytest.mark.asyncio
    @pytest.mark.parametrize("path", _PATHS_A_URL_REWRITES)
    async def test_no_request_is_made_for_a_path_a_url_rewrites(self, path):
        pub = _publisher_with_a_recording_client()
        for call in (
            lambda: pub.check_file_exists(path),
            lambda: pub.get_file_content(path),
            lambda: pub.get_file_sha(path),
            lambda: pub.upload_file(path, "x", "msg"),
            lambda: pub.create_commit_with_files(_ONE_FILE, "msg", must_not_exist_paths=[path]),
            lambda: pub.create_commit_with_files(
                _ONE_FILE, "msg", json_object_updates={path: {"k": "v"}}
            ),
        ):
            with pytest.raises(ValueError, match="not one URL path"):
                await call()
        assert pub._client.mock_calls == []

    @pytest.mark.asyncio
    async def test_a_path_with_a_space_is_still_asked_for(self):
        pub = _publisher_with_a_recording_client()
        pub._client.get.return_value = MagicMock(status_code=200)
        assert await pub.check_file_exists("static/news/My Cover.jpg") is True
        url = pub._client.get.await_args.args[0]
        assert url.endswith("/contents/static/news/My Cover.jpg")

    @pytest.mark.parametrize("branch", _BRANCHES)
    def test_a_branch_name_is_returned_as_it_is(self, branch):
        assert GitHubPublisher._branch_name(branch) == branch

    @pytest.mark.parametrize("branch", _NOT_BRANCHES)
    def test_what_is_not_a_branch_name_is_refused(self, branch):
        with pytest.raises(ValueError, match="Invalid branch name"):
            GitHubPublisher._branch_name(branch)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("branch", _NOT_BRANCHES)
    async def test_no_request_is_made_for_what_is_not_a_branch_name(self, branch):
        pub = _publisher_with_a_recording_client()
        with pytest.raises(ValueError, match="Invalid branch name"):
            await pub._get_branch_commit_sha(branch)
        with pytest.raises(ValueError, match="Invalid branch name"):
            await pub.create_commit_with_files(_ONE_FILE, "msg", branch=branch)
        assert pub._client.mock_calls == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "key", ["news_zz_story", "a/../../b", "x?y#z%2F", " spaced key ", ".hidden", "k" * 128]
    )
    async def test_the_branch_made_from_a_key_is_a_branch_name(self, key):
        pub = _make_publisher()
        pub._resume_publication_pull_request = AsyncMock(return_value={"success": True})
        await pub.create_commit_with_files(
            _ONE_FILE, "msg", pull_request=True, idempotency_key=key
        )
        head = pub._resume_publication_pull_request.await_args.kwargs["head_branch"]
        assert GitHubPublisher._branch_name(head) == head

    def test_every_checked_value_is_the_one_the_address_is_built_from(self):
        """A check whose result is dropped, or kept under another name, still
        refuses, but the URL is then built from the caller's string."""
        import inspect
        import re

        from backend.services.integrations import github_publisher

        src = inspect.getsource(github_publisher)
        assert len(re.findall(r"\bpath = self\._contents_path\(path\)", src)) == 4
        assert len(re.findall(r"\bbranch = self\._branch_name\(branch\)", src)) == 2
        assert src.count("_contents_path(") == 7  # six calls and the definition
        assert src.count("_branch_name(") == 3  # two calls and the definition
        # The files of the tree are the only paths left on the older rule.
        assert src.count("self._validate_path(") == 1
