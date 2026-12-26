"""The two scripts that reorganise the client and the company folders only show: nothing they do writes in Drive.

Doubles only. The false Drive answers to readings; any other request fails the test, and so does any real connection.
"""

from __future__ import annotations

import asyncio
import importlib.util
import inspect
import json
import re
import socket
from pathlib import Path
from types import ModuleType

import httpx
import pytest

_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
_FOLDER = "application/vnd.google-apps.folder"
_NAMES = ["individual_crm_reorg", "09_company_reorg"]
#: a request that is not a reading of Drive's files; the POST of the token is the one exception
_WRITES = re.compile(r"\.files\(\)\s*\.(?!get\b|list\b)\w+|addParents|removeParents|(?:client|httpx|requests)\s*\.(?:patch|put|delete|request|send|stream)\b")


def _no_network(*_args, **_kwargs):
    raise AssertionError("a real connection")


def _load(name: str, monkeypatch) -> ModuleType:
    monkeypatch.setattr(socket.socket, "connect", _no_network)
    monkeypatch.setattr(socket.socket, "connect_ex", _no_network)
    for key in ("CLIENT_ID_RCLONE", "CLIENT_SECRET_RCLONE", "REFRESH_TOKEN"):
        monkeypatch.setenv(f"GOOGLE_OAUTH_{key}", "placeholder")
    spec = importlib.util.spec_from_file_location(f"reorg_{name}", _SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _file(name: str, kind: str = "application/pdf", stamp: str = "2026-01-01") -> dict:
    return {"id": f"id-{name}", "name": name, "mimeType": kind, "modifiedTime": stamp}


@pytest.mark.parametrize("name", _NAMES)
@pytest.mark.parametrize("argv", [["--apply"], ["--app"], ["--dry-run", "--apply"], ["--apply", "--limit", "1"]])
def test_apply_is_refused(monkeypatch, name: str, argv: list[str]) -> None:
    module = _load(name, monkeypatch)
    with pytest.raises(SystemExit) as refused:
        module.parse_args(argv)
    assert refused.value.code == module.APPLY_OFF and "REFUSED" in module.APPLY_OFF


@pytest.mark.parametrize("name", _NAMES)
def test_without_flags_and_with_the_old_flag_it_runs(monkeypatch, name: str) -> None:
    module = _load(name, monkeypatch)
    assert module.parse_args(["--limit", "3"]).limit == module.parse_args(["--dry-run", "--limit", "3"]).limit == 3


@pytest.mark.parametrize("name", _NAMES)
def test_the_start_goes_through_the_refusal_and_has_no_other_mode(monkeypatch, name: str) -> None:
    source = (_SCRIPTS / f"{name}.py").read_text(encoding="utf-8")
    start = source.split('if __name__ == "__main__":\n')[1]
    assert start.count("parse_args()") == 1 and start.count("main(") == 1 and len(start.splitlines()) <= 2
    module = _load(name, monkeypatch)
    assert set(inspect.signature(module.main).parameters) <= {"limit", "start_idx"}


@pytest.mark.parametrize("name", _NAMES)
def test_the_file_holds_no_call_that_writes_in_drive(name: str) -> None:
    source = (_SCRIPTS / f"{name}.py").read_text(encoding="utf-8")
    assert _WRITES.search("service.files()\n    .create(body={})") and _WRITES.search("await client.patch(url)")
    assert _WRITES.search('client.request("PATCH", url)') and not _WRITES.search("service.files().list(q=q)")
    assert not _WRITES.search(source)
    posts = re.findall(r"\.post\(\s*([^,\s]+)", source)
    assert posts in ([], ['"https://oauth2.googleapis.com/token"'])


def test_the_client_folders_are_only_read(monkeypatch) -> None:
    module = _load("individual_crm_reorg", monkeypatch)
    tree = {
        module.INDIVIDUAL_CRM_ID: [_file("client", _FOLDER)],
        "id-client": [_file("old passport.pdf"), _file("new passport.pdf", stamp="2026-02-01"), _file("notes.pdf")],
    }
    methods: list[str] = []

    def _answer(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        query = request.url.params["q"]
        parent = re.search(r"'([^']+)' in parents", query).group(1)
        children = tree.get(parent, [])
        if f"mimeType = '{_FOLDER}'" in query:
            children = [c for c in children if c["mimeType"] == _FOLDER]
        elif f"mimeType != '{_FOLDER}'" in query:
            children = [c for c in children if c["mimeType"] != _FOLDER]
        return httpx.Response(200, content=json.dumps({"files": children}))

    async def _token(_client) -> str:
        return "placeholder"

    real = httpx.AsyncClient
    monkeypatch.setattr(module, "get_token", _token)
    monkeypatch.setattr(module.httpx, "AsyncClient", lambda **_k: real(transport=httpx.MockTransport(_answer)))
    lines: list[str] = []
    monkeypatch.setattr(module.logger, "info", lambda text, *a: lines.append(str(text)))
    asyncio.run(module.main(limit=10))
    assert set(methods) == {"GET"}
    said = "\n".join(lines)
    assert "Processed  : 1" in said and "Files to move: 2" in said and "Doubles to file: 1" in said


def test_the_company_folders_are_only_read(monkeypatch, tmp_path) -> None:
    module = _load("09_company_reorg", monkeypatch)
    tree = {
        module.COMPANY_CRM_ID: [_file("company", _FOLDER)],
        "id-company": [_file("akta.pdf"), _file("notaris", _FOLDER)],
        "id-notaris": [_file("deed.pdf"), _file("deed 2.pdf")],
    }
    monkeypatch.setattr(module, "build_drive_service", object)  # it has no method at all
    monkeypatch.setattr(module, "list_folder", lambda _service, folder_id: tree.get(folder_id, []))
    monkeypatch.setattr(module, "STATE_DIR", str(tmp_path))
    monkeypatch.setattr(module, "STATE_FILE", str(tmp_path / "state.json"))
    monkeypatch.setattr(module.time, "sleep", lambda _s: None)
    lines: list[str] = []
    monkeypatch.setattr(module.logger, "info", lambda text, *a: lines.append(str(text)))
    module.main(limit=10, start_idx=0)
    said = "\n".join(lines)
    assert "Folders to create   : 5" in said and "Files to move       : 3" in said
    assert "Folders to merge    : 1" in said and "Errors              : 0" in said
