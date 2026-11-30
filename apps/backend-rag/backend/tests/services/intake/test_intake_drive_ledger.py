import json
import logging
import stat
from pathlib import Path

import pytest

from backend.services.intake import drive_ledger as ledger


class Pool:
    def __init__(self):
        self.value = '{"token":"start","held":3,"extra":"preserved"}'
        self.race = False

    def acquire(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def fetchval(self, sql, *args):
        if sql.startswith("SELECT"):
            return self.value
        if self.race:
            self.value = '{"token":"elsewhere"}'
        value, _, token, previous = args
        if ledger._parse_cursor(self.value)[0] != token or self.value != previous:
            return None
        self.value = value
        return value


class Drive:
    def __init__(self, fail=False):
        self.service = self
        self.calls = []
        self.fail = fail

    def changes(self):
        return self

    def list(self, **kwargs):
        self.calls.append(kwargs)
        return self

    def execute(self):
        if self.calls[-1]["pageToken"] == "next":
            if self.fail:
                raise RuntimeError("secret filename")
            return {"newStartPageToken": "end", "changes": [{"fileId": "id2", "removed": True}]}
        return {
            "nextPageToken": "next",
            "changes": [
                {
                    "fileId": "id1",
                    "file": {
                        "name": "secret filename",
                        "mimeType": "application/vnd.google-apps.document",
                    },
                },
                {"fileId": "id1", "file": {"trashed": True}},
            ],
        }


@pytest.fixture
def path(tmp_path):
    return tmp_path / "private" / "ledger.jsonl"


@pytest.mark.asyncio
async def test_record_verify_and_modes(path, caplog):
    pool, drive = Pool(), Drive()
    await ledger.record(pool, drive, "scope", path)
    data = ledger.verify(path)
    assert data["counts"] == {
        "changes": 3,
        "unique_file_ids": 2,
        "removed_trashed": 2,
        "google_native": 1,
        "others": 2,
    }
    assert [call["pageToken"] for call in drive.calls] == ["start", "next"]
    assert all("name" not in call["fields"] for call in drive.calls)
    assert "secret filename" not in path.read_text() + caplog.text
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    path.write_text(path.read_text().replace('"id1"', '"id3"', 1))
    with pytest.raises(ValueError):
        ledger.verify(path)
    with pytest.raises(ValueError):
        await ledger.skip(pool, path, apply=True)


@pytest.mark.asyncio
async def test_failed_page_incomplete(path, monkeypatch, caplog):
    async def no_wait(_):
        pass

    monkeypatch.setattr(ledger.asyncio, "sleep", no_wait)
    pool, drive = Pool(), Drive(fail=True)
    with caplog.at_level(logging.WARNING), pytest.raises(RuntimeError):
        await ledger.record(pool, drive, "scope", path)
    assert [call["pageToken"] for call in drive.calls] == ["start"] + ["next"] * 4
    assert "secret filename" not in caplog.text
    with pytest.raises(ValueError):
        ledger.verify(path)
    with pytest.raises(ValueError):
        await ledger.skip(pool, path, apply=True)
    assert ledger._parse_cursor(pool.value)[0] == "start"


@pytest.mark.asyncio
async def test_skip_restore_cas_and_dry_run(path):
    pool = Pool()
    original = pool.value
    await ledger.record(pool, Drive(), "scope", path)
    receipt = Path(str(path) + ".skip.json")
    await ledger.skip(pool, path)
    assert pool.value == original and not receipt.exists()
    pool.race = True
    with pytest.raises(ValueError):
        await ledger.skip(pool, path, apply=True)
    assert not receipt.exists()
    pool.race = False
    pool.value = original
    await ledger.skip(pool, path, apply=True)
    assert json.loads(pool.value) == {"token": "end"}
    assert json.loads(receipt.read_text())["previous"] == original
    assert stat.S_IMODE(receipt.stat().st_mode) == 0o600
    await ledger.restore(pool, path)
    assert json.loads(pool.value)["token"] == "end"
    pool.value = '{"token":"later"}'
    with pytest.raises(ValueError):
        await ledger.restore(pool, path, apply=True)
    await ledger.restore(pool, path, apply=True, force=True)
    assert pool.value == original


@pytest.mark.asyncio
async def test_empty_pages_chain_and_restore(path):
    pool, drive = Pool(), Drive()
    execute = drive.execute

    def empty_page():
        page = execute()
        if "nextPageToken" in page:
            page["changes"] = []
        return page

    drive.execute = empty_page
    await ledger.record(pool, drive, "scope", path)
    assert ledger.verify(path)["counts"]["changes"] == 1
    original = pool.value
    await ledger.skip(pool, path, apply=True)
    await ledger.restore(pool, path, apply=True)
    assert pool.value == original
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[2]["page_token"] = "wrong"
    import hashlib

    body = b"".join(ledger._line(row) for row in rows[:-1])
    rows[-1]["body_sha256"] = hashlib.sha256(body).hexdigest()
    path.write_bytes(body + ledger._line(rows[-1]))
    with pytest.raises(ValueError):
        ledger.verify(path)
