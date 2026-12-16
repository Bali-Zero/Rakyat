import io
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from backend.services.oracle import document_retrieval as retrieval_module
from backend.services.oracle.document_retrieval import DocumentRetrievalService


class FakeExecute:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def execute(self) -> dict[str, Any]:
        return self.payload


class FakeFilesResource:
    def __init__(self, files_payload: list[dict[str, str]]) -> None:
        self.files_payload = files_payload
        self.queries: list[str] = []
        self.media_file_id: str | None = None

    def list(self, **kwargs: Any) -> FakeExecute:
        self.queries.append(kwargs["q"])
        return FakeExecute({"files": self.files_payload})

    def get_media(self, fileId: str) -> object:
        self.media_file_id = fileId
        return object()


class FakeDriveService:
    def __init__(self, files_payload: list[dict[str, str]]) -> None:
        self.files_resource = FakeFilesResource(files_payload)

    def files(self) -> FakeFilesResource:
        return self.files_resource


class FakeDownloader:
    def __init__(self, file_stream: Any, request: object) -> None:
        self.file_stream = file_stream

    def next_chunk(self) -> tuple[None, bool]:
        self.file_stream.write(b"%PDF fake")
        return None, True


def test_download_pdf_from_drive_returns_none_without_drive_service(
    monkeypatch,
) -> None:
    monkeypatch.setattr(retrieval_module, "google_services", SimpleNamespace(drive_service=None))

    assert DocumentRetrievalService().download_pdf_from_drive("missing.pdf") is None


def test_download_pdf_from_drive_searches_and_writes_temp_pdf(
    monkeypatch,
) -> None:
    temp_path = Path("/tmp/codex-oracle-document-test.pdf")
    if temp_path.exists():
        temp_path.unlink()
    drive = FakeDriveService(
        [{"id": "drive-file-1", "name": temp_path.name, "size": "8", "createdTime": "now"}],
    )
    monkeypatch.setattr(retrieval_module, "google_services", SimpleNamespace(drive_service=drive))
    monkeypatch.setattr(retrieval_module, "MediaIoBaseDownload", FakeDownloader)

    result = DocumentRetrievalService().download_pdf_from_drive(
        "folder/codex_oracle_document_test.pdf"
    )

    try:
        assert result == str(temp_path)
        assert temp_path.read_bytes() == b"%PDF fake"
        assert drive.files_resource.media_file_id == "drive-file-1"
        assert "codex_oracle_document_test" in drive.files_resource.queries[0]
    finally:
        if temp_path.exists():
            temp_path.unlink()


_PREFIX = "name contains '"
_SUFFIX = "' and mimeType = 'application/pdf' and trashed = false"


def _has_an_unescaped_quote(literal: str) -> bool:
    i = 0
    while i < len(literal):
        if literal[i] == "\\":
            i += 2
            continue
        if literal[i] == "'":
            return True
        i += 1
    return False


@pytest.mark.parametrize(
    "filename",
    [
        "folder/x' or name contains 'secret.pdf",
        "x\\' or name contains 'secret.pdf",
        "O'Reilly_Tax-Guide.pdf",
    ],
)
def test_a_quote_in_the_file_name_cannot_end_the_search_string(monkeypatch, filename) -> None:
    drive = FakeDriveService([])
    monkeypatch.setattr(retrieval_module, "google_services", SimpleNamespace(drive_service=drive))

    assert DocumentRetrievalService().download_pdf_from_drive(filename) is None

    assert len(drive.files_resource.queries) == 4
    for query in drive.files_resource.queries:
        assert query.startswith(_PREFIX) and query.endswith(_SUFFIX), query
        assert not _has_an_unescaped_quote(query[len(_PREFIX) : -len(_SUFFIX)]), query


def test_an_escaped_name_still_names_what_it_searches_for(monkeypatch) -> None:
    """Escaping changes nothing but the backslash and the quote: a name whose
    quote was dropped or doubled is not the name that was asked for."""
    drive = FakeDriveService([])
    monkeypatch.setattr(retrieval_module, "google_services", SimpleNamespace(drive_service=drive))

    assert (
        DocumentRetrievalService().download_pdf_from_drive("folder/O'Re\\illy_Tax-Guide.pdf")
        is None
    )

    assert drive.files_resource.queries == [
        _PREFIX + "O\\'Re\\\\illy_Tax-Guide" + _SUFFIX,
        _PREFIX + "O\\'Re\\\\illy Tax-Guide" + _SUFFIX,
        _PREFIX + "O\\'Re\\\\illy_Tax Guide" + _SUFFIX,
        _PREFIX + "O\\'Re\\\\illyTax-Guide" + _SUFFIX,
    ]


def test_download_pdf_from_drive_returns_none_when_no_match(monkeypatch) -> None:
    drive = FakeDriveService([])
    monkeypatch.setattr(retrieval_module, "google_services", SimpleNamespace(drive_service=drive))

    assert DocumentRetrievalService().download_pdf_from_drive("unknown.pdf") is None
    assert len(drive.files_resource.queries) == 4


@pytest.mark.parametrize(
    ("drive_name", "written"),
    [
        ("plain.pdf", "/tmp/plain.pdf"),
        ("../../etc/cron.d/x.pdf", "/tmp/x.pdf"),
        ("sub/dir/name.pdf", "/tmp/name.pdf"),
        ("/abs/path.pdf", "/tmp/path.pdf"),
        ("..", "/tmp/document.pdf"),
        (".", "/tmp/document.pdf"),
        ("dir/", "/tmp/document.pdf"),
    ],
)
def test_the_drive_file_name_cannot_write_outside_tmp(monkeypatch, drive_name, written) -> None:
    """The temp path is /tmp plus the Drive file's own name: a name that
    spells a path or a parent directory is not followed."""
    drive = FakeDriveService(
        [{"id": "drive-file-1", "name": drive_name, "size": "8", "createdTime": "now"}],
    )
    monkeypatch.setattr(retrieval_module, "google_services", SimpleNamespace(drive_service=drive))
    monkeypatch.setattr(retrieval_module, "MediaIoBaseDownload", FakeDownloader)
    opened: list[str] = []

    def _open(path: str, mode: str = "r", *args: Any, **kwargs: Any) -> io.BytesIO:
        opened.append(path)
        return io.BytesIO()

    monkeypatch.setattr(retrieval_module, "open", _open, raising=False)

    assert DocumentRetrievalService().download_pdf_from_drive("report.pdf") == written
    assert opened == [written]
