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
        assert "WHERE key = $2 AND value::jsonb->>'token' = $3" in sql
        assert "value::text = $4" in sql
        value, key, token, previous = args
        assert key == ledger._CURSOR_KEY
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
                {
                    "fileId": "id1",
                    "file": {"trashed": True, "mimeType": "application/vnd.google-apps.document"},
                },
            ],
        }


@pytest.fixture
def path(tmp_path):
    return tmp_path / "private" / "ledger.jsonl"


@pytest.mark.asyncio
async def test_record_verify_and_modes(path, caplog):
    pool, drive = Pool(), Drive()
    with caplog.at_level(logging.INFO, logger=ledger.logger.name):
        await ledger.record(pool, drive, "scope", path)
    data = ledger.verify(path)
    assert data["counts"] == {
        "changes": 3,
        "unique_file_ids": 2,
        "removed_trashed": 2,
        "google_native": 1,
        "others": 0,
    }
    assert [call["pageToken"] for call in drive.calls] == ["start", "next"]
    assert all("name" not in call["fields"] for call in drive.calls)
    assert all(call["supportsAllDrives"] is True for call in drive.calls)
    assert all(call["includeItemsFromAllDrives"] is True for call in drive.calls)
    assert all(call["pageSize"] == 1000 for call in drive.calls)
    assert "ledger recorded" in caplog.text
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


@pytest.mark.asyncio
async def test_retry_same_page_then_verify(path, monkeypatch):
    drive = Drive()
    execute = drive.execute
    failures = 0

    def transient():
        nonlocal failures
        if drive.calls[-1]["pageToken"] == "next" and failures == 0:
            failures += 1
            raise RuntimeError("synthetic")
        return execute()

    async def no_wait(_):
        pass

    drive.execute = transient
    monkeypatch.setattr(ledger.asyncio, "sleep", no_wait)
    await ledger.record(Pool(), drive, "scope", path)
    assert [c["pageToken"] for c in drive.calls] == ["start", "next", "next"]
    assert ledger.verify(path)["counts"]["changes"] == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "damage", ["middle", "truncated", "trailing", "footer", "header", "duplicate"]
)
async def test_verify_refuses_corruption(path, damage):
    import hashlib

    drive = Drive()
    if damage == "middle":
        execute = drive.execute

        def three_pages():
            if drive.calls[-1]["pageToken"] == "next":
                return {"nextPageToken": "third", "changes": []}
            if drive.calls[-1]["pageToken"] == "third":
                return {"newStartPageToken": "end", "changes": []}
            return execute()

        drive.execute = three_pages
    await ledger.record(Pool(), drive, "scope", path)
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    if damage == "middle":
        rows = [row for row in rows if not (row["kind"] == "page" and row["page"] == 1)]
    elif damage == "header":
        rows[0]["t0"] = "different"
    elif damage == "duplicate":
        rows.insert(3, rows[2].copy())
    elif damage == "footer":
        other = path.parent / "other.jsonl"
        other_pool = Pool()
        other_pool.value = '{"token":"different"}'
        await ledger.record(other_pool, Drive(), "scope", other)
        rows[-1] = json.loads(other.read_bytes().splitlines()[-1])
    if damage in {"middle", "header"}:
        rows[-1]["body_sha256"] = hashlib.sha256(
            b"".join(ledger._line(row) for row in rows[:-1])
        ).hexdigest()
    content = b"".join(ledger._line(row) for row in rows)
    if damage == "truncated":
        content = content[:-1]
    if damage == "trailing":
        content += ledger._line({"kind": "change"})
    path.write_bytes(content)
    with pytest.raises(ValueError):
        ledger.verify(path)


@pytest.mark.asyncio
async def test_directory_mode_and_empty_next_token(path):
    path.parent.mkdir(mode=0o755)
    path.parent.chmod(0o755)
    with pytest.raises(ValueError, match="0700"):
        await ledger.record(Pool(), Drive(), "scope", path)
    path.parent.chmod(0o700)
    drive = Drive()
    drive.execute = lambda: {"nextPageToken": "", "newStartPageToken": "end"}
    await ledger.record(Pool(), drive, "scope", path)
    assert ledger.verify(path)["footer"]["t1"] == "end"
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    rows[1]["next_token"] = ""
    import hashlib

    body = b"".join(ledger._line(row) for row in rows[:-1])
    rows[-1]["body_sha256"] = hashlib.sha256(body).hexdigest()
    path.write_bytes(body + ledger._line(rows[-1]))
    ledger.verify(path)


@pytest.mark.asyncio
async def test_changed_held_and_restore_race(path):
    pool = Pool()
    await ledger.record(pool, Drive(), "scope", path)
    pool.value = '{"token":"start","held":9}'
    previous = pool.value
    await ledger.skip(pool, path, apply=True)
    receipt = Path(str(path) + ".skip.json")
    assert json.loads(receipt.read_text())["previous"] == previous
    pool.race = True
    with pytest.raises(ValueError, match="cursor moved"):
        await ledger.restore(pool, path, apply=True)
    assert json.loads(pool.value)["token"] == "elsewhere"


@pytest.mark.asyncio
@pytest.mark.parametrize("receipt", [[], {}, {"previous": "{}"}])
async def test_restore_invalid_receipt(path, receipt):
    pool = Pool()
    await ledger.record(pool, Drive(), "scope", path)
    Path(str(path) + ".skip.json").write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="invalid receipt"):
        await ledger.restore(pool, path, apply=True)
    assert ledger._parse_cursor(pool.value)[0] == "start"


@pytest.mark.asyncio
async def test_receipt_fsync_failure_cleans_up(path, monkeypatch):
    pool = Pool()
    await ledger.record(pool, Drive(), "scope", path)
    original = pool.value

    def fail(_):
        raise OSError("synthetic")

    monkeypatch.setattr(ledger.os, "fsync", fail)
    with pytest.raises(OSError):
        await ledger.skip(pool, path, apply=True)
    assert pool.value == original
    assert not Path(str(path) + ".skip.json").exists()


@pytest.mark.asyncio
async def test_fake_pool_rejects_non_cas_and_wrong_key():
    pool = Pool()
    with pytest.raises(AssertionError):
        await pool.fetchval(
            "UPDATE system_settings SET value = $1", "x", ledger._CURSOR_KEY, "start", pool.value
        )
    with pytest.raises(AssertionError):
        await pool.fetchval(
            "UPDATE system_settings SET value = $1 WHERE key = $2 AND value::jsonb->>'token' = $3 AND value::text = $4",
            "x",
            "wrong",
            "start",
            pool.value,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["t1", "pages", "changes"])
async def test_verify_rejects_footer_field_tampering(path, field):
    pool = Pool()
    await ledger.record(pool, Drive(), "scope", path)
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    rows[-1][field] = "forged" if field == "t1" else rows[-1][field] + 1
    path.write_bytes(b"".join(ledger._line(row) for row in rows))
    with pytest.raises(ValueError, match="incomplete ledger"):
        ledger.verify(path)
    with pytest.raises(ValueError):
        await ledger.skip(pool, path, apply=True)
    assert ledger._parse_cursor(pool.value)[0] == "start"
    assert not Path(str(path) + ".skip.json").exists()


@pytest.mark.asyncio
async def test_verify_rejects_footer_after_nonterminal_page(path):
    import hashlib

    await ledger.record(Pool(), Drive(), "scope", path)
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    body = b"".join(ledger._line(row) for row in rows[:4])
    footer = rows[-1] | {"t1": None, "pages": 1, "changes": 2}
    footer["body_sha256"] = hashlib.sha256(body).hexdigest()
    path.write_bytes(body + ledger._line(footer))
    with pytest.raises(ValueError, match="incomplete ledger"):
        ledger.verify(path)


@pytest.mark.asyncio
@pytest.mark.parametrize("field,value", [("page", 1), ("page_token", "wrong")])
async def test_verify_rejects_change_assigned_to_wrong_page(path, field, value):
    import hashlib

    await ledger.record(Pool(), Drive(), "scope", path)
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    rows[2][field] = value
    body = b"".join(ledger._line(row) for row in rows[:-1])
    rows[-1]["body_sha256"] = hashlib.sha256(body).hexdigest()
    path.write_bytes(body + ledger._line(rows[-1]))
    with pytest.raises(ValueError, match="invalid change page"):
        ledger.verify(path)


@pytest.mark.asyncio
async def test_verify_rejects_valid_line_after_footer(path):
    await ledger.record(Pool(), Drive(), "scope", path)
    footer = path.read_bytes().splitlines(keepends=True)[-1]
    with path.open("ab") as out:
        out.write(footer)
    with pytest.raises(ValueError, match="invalid ledger framing"):
        ledger.verify(path)


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["ledger", "receipt"])
async def test_record_and_receipt_never_overwrite(path, target):
    pool = Pool()
    await ledger.record(pool, Drive(), "scope", path)
    original = path.read_bytes()
    if target == "ledger":
        with pytest.raises(FileExistsError):
            await ledger.record(pool, Drive(), "scope", path)
        assert path.read_bytes() == original
        return
    await ledger.skip(pool, path, apply=True)
    receipt = Path(str(path) + ".skip.json")
    receipt_bytes = receipt.read_bytes()
    pool.value = '{"token":"start"}'
    with pytest.raises(FileExistsError):
        await ledger.skip(pool, path, apply=True)
    assert receipt.read_bytes() == receipt_bytes
    assert pool.value == '{"token":"start"}'


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["body_sha256", "t0", "t1"])
async def test_restore_rejects_receipt_from_another_ledger(path, field):
    pool = Pool()
    await ledger.record(pool, Drive(), "scope", path)
    other = path.parent / "other.jsonl"
    other_pool = Pool()
    if field == "t0":
        other_pool.value = '{"token":"different"}'
    other_drive = Drive()
    if field == "t1":
        execute = other_drive.execute

        def different_end():
            page = execute()
            if "newStartPageToken" in page:
                page["newStartPageToken"] = "different"
            return page

        other_drive.execute = different_end
    await ledger.record(other_pool, other_drive, "other-scope", other)
    await ledger.skip(other_pool, other, apply=True)
    Path(str(path) + ".skip.json").write_bytes(Path(str(other) + ".skip.json").read_bytes())
    pool.value = '{"token":"end"}'
    before = pool.value
    with pytest.raises(ValueError, match="invalid receipt"):
        await ledger.restore(pool, path, apply=True)
    assert pool.value == before


@pytest.mark.asyncio
@pytest.mark.parametrize("apply", [False, True])
async def test_skip_rejects_cursor_already_moved(path, apply, monkeypatch):
    pool = Pool()
    await ledger.record(pool, Drive(), "scope", path)
    pool.value = '{"token":"elsewhere"}'
    creates = []
    create = ledger._create

    def track_create(target):
        creates.append(target)
        return create(target)

    monkeypatch.setattr(ledger, "_create", track_create)
    with pytest.raises(ValueError, match="cursor moved"):
        await ledger.skip(pool, path, apply=apply)
    assert pool.value == '{"token":"elsewhere"}'
    assert not Path(str(path) + ".skip.json").exists()
    assert not creates


@pytest.mark.asyncio
async def test_record_uses_terminal_start_token_even_if_middle_page_has_one(path):
    drive = Drive()
    execute = drive.execute

    def three_pages():
        token = drive.calls[-1]["pageToken"]
        if token == "next":
            return {"nextPageToken": "third", "newStartPageToken": "premature"}
        if token == "third":
            return {"newStartPageToken": "terminal"}
        return execute()

    drive.execute = three_pages
    result = await ledger.record(Pool(), drive, "scope", path)
    assert [call["pageToken"] for call in drive.calls] == ["start", "next", "third"]
    assert result["t1"] == ledger.verify(path)["footer"]["t1"] == "terminal"
