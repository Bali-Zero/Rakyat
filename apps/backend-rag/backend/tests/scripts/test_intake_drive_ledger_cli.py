import json
import logging
import stat
from pathlib import Path

import pytest

from backend.services.intake import drive_ledger
from backend.services.integrations import service_account_drive_service
from scripts import intake_drive_ledger as cli


class Pool:
    def __init__(self):
        self.value = '{"token":"start","held":1}'
        self.updates = 0
        self.race = False

    def acquire(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def close(self):
        pass

    async def fetchval(self, sql, *args):
        if sql.startswith("SELECT"):
            return self.value
        self.updates += 1
        value, key, token, previous = args
        assert key == drive_ledger._CURSOR_KEY
        if (
            self.race
            or drive_ledger._parse_cursor(self.value)[0] != token
            or self.value != previous
        ):
            return None
        self.value = value
        return value


class Drive:
    service = None

    def __init__(self):
        self.service = self

    def changes(self):
        return self

    def list(self, **kwargs):
        return self

    def execute(self):
        return {"newStartPageToken": "end", "changes": [{"fileId": "synthetic"}]}


@pytest.fixture
def wired(monkeypatch, tmp_path):
    pool = Pool()

    async def create_pool(**kwargs):
        return pool

    monkeypatch.setattr(cli.asyncpg, "create_pool", create_pool)
    monkeypatch.setattr(service_account_drive_service, "ServiceAccountDriveService", Drive)
    monkeypatch.setenv("INTAKE_DRIVE_SCOPE_FOLDER_ID", "scope")
    monkeypatch.setenv("HOME", str(tmp_path))
    # The real installer changes global logging handlers; restore them after each test.
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield pool
    root.handlers[:] = handlers
    root.setLevel(level)


def test_default_output_dry_runs_and_apply(wired, tmp_path, capsys):
    path = tmp_path / ".nuzantara/intake-ledgers/drive.jsonl"
    assert cli.main(["record"]) == 0
    assert path.exists() and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    original = wired.value
    receipt = Path(str(path) + ".skip.json")
    assert cli.main(["verify", str(path)]) == 0
    assert cli.main(["skip", str(path)]) == 0
    assert wired.value == original and wired.updates == 0 and not receipt.exists()
    assert cli.main(["skip", str(path), "--apply"]) == 0
    assert json.loads(wired.value)["token"] == "end" and receipt.exists()
    assert cli.main(["restore", str(path)]) == 0
    assert json.loads(wired.value)["token"] == "end" and wired.updates == 1
    assert cli.main(["restore", str(path), "--apply"]) == 0
    assert wired.value == original
    assert capsys.readouterr().out


def test_cli_refusals_and_error(wired, tmp_path, monkeypatch, capsys):
    path = tmp_path / "private" / "ledger.jsonl"
    monkeypatch.delenv("INTAKE_DRIVE_SCOPE_FOLDER_ID")
    assert cli.main(["record", "--out", str(path)]) == 2
    assert not path.exists()
    monkeypatch.setenv("INTAKE_DRIVE_SCOPE_FOLDER_ID", "scope")
    assert cli.main(["record", "--out", str(path)]) == 0
    incomplete = tmp_path / "incomplete"
    incomplete.write_bytes(path.read_bytes().splitlines(keepends=True)[0])
    assert cli.main(["verify", str(incomplete)]) == 2
    wired.race = True
    assert cli.main(["skip", str(path), "--apply"]) == 2
    assert not Path(str(path) + ".skip.json").exists()

    async def fail(**kwargs):
        raise RuntimeError("secret filename")

    monkeypatch.setattr(cli.asyncpg, "create_pool", fail)
    assert cli.main(["record", "--out", str(tmp_path / "other")]) == 3
    assert "secret filename" not in capsys.readouterr().err


def test_cli_suppresses_third_party_log(wired, tmp_path, monkeypatch, capsys):
    async def noisy(**kwargs):
        logging.getLogger("thirdparty.synthetic").warning("secret filename")
        return wired

    monkeypatch.setattr(cli.asyncpg, "create_pool", noisy)
    assert cli.main(["record", "--out", str(tmp_path / "private" / "ledger")]) == 0
    captured = capsys.readouterr()
    assert "withheld" in captured.err
    assert "secret filename" not in captured.out + captured.err


def test_cli_record_refuses_existing_file(wired, tmp_path):
    path = tmp_path / "private" / "ledger.jsonl"
    assert cli.main(["record", "--out", str(path)]) == 0
    original = path.read_bytes()
    assert cli.main(["record", "--out", str(path)]) != 0
    assert path.read_bytes() == original
