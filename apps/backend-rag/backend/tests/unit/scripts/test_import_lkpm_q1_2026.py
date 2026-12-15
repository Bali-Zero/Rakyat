"""Synthetic-only tests for the private runtime rows loader of import_lkpm_q1_2026."""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from scripts import import_lkpm_q1_2026 as lkpm_import

SCRIPT_PATH = Path(lkpm_import.__file__).resolve()


def _payload(rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if rows is None:
        rows = [
            {"pdf_row": 2, "pdf_name": "PT Synthetic Beta", "company_id": None},
            {"pdf_row": 1, "pdf_name": "PT Synthetic Alpha", "company_id": 910001},
            {"pdf_row": 3, "pdf_name": "PT Synthetic Gamma", "company_id": 910003},
        ]
    return {"source": "the Q1 2026 LKPM client PDF (synthetic)", "rows": rows}


def _write_json(path: Path, payload: Any) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_load_pma_rows_reads_valid_synthetic_file_in_file_order(tmp_path: Path) -> None:
    path = _write_json(tmp_path / "rows.json", _payload())

    assert lkpm_import._load_pma_rows(path) == [
        (2, "PT Synthetic Beta", None),
        (1, "PT Synthetic Alpha", 910001),
        (3, "PT Synthetic Gamma", 910003),
    ]


def test_load_pma_rows_refuses_missing_file(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"

    with pytest.raises(SystemExit, match="not found"):
        lkpm_import._load_pma_rows(missing)


def test_load_pma_rows_refuses_invalid_json(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text("{not valid json", encoding="utf-8")

    with pytest.raises(SystemExit, match="Malformed"):
        lkpm_import._load_pma_rows(path)


@pytest.mark.parametrize(
    "payload",
    [
        [],
        "rows",
        {},
        {"rows": []},
        {"source": "synthetic"},
        {"source": "synthetic", "rows": [], "extra": 1},
        {"source": 123, "rows": []},
        {"source": "synthetic", "rows": {}},
        {"source": "synthetic", "rows": ["not-a-dict"]},
        {"source": "synthetic", "rows": [{"pdf_row": 1, "pdf_name": "PT Synthetic Alpha"}]},
        {
            "source": "synthetic",
            "rows": [
                {
                    "pdf_row": 1,
                    "pdf_name": "PT Synthetic Alpha",
                    "company_id": 910001,
                    "extra": True,
                }
            ],
        },
        {
            "source": "synthetic",
            "rows": [{"pdf_row": "1", "pdf_name": "PT Synthetic Alpha", "company_id": 910001}],
        },
        {
            "source": "synthetic",
            "rows": [{"pdf_row": True, "pdf_name": "PT Synthetic Alpha", "company_id": 910001}],
        },
        {
            "source": "synthetic",
            "rows": [{"pdf_row": 1, "pdf_name": "", "company_id": 910001}],
        },
        {
            "source": "synthetic",
            "rows": [{"pdf_row": 1, "pdf_name": 42, "company_id": 910001}],
        },
    ],
)
def test_load_pma_rows_refuses_malformed_shape(tmp_path: Path, payload: Any) -> None:
    path = _write_json(tmp_path / "rows.json", payload)

    with pytest.raises(SystemExit, match="Malformed"):
        lkpm_import._load_pma_rows(path)


def test_load_pma_rows_refuses_duplicate_pdf_row(tmp_path: Path) -> None:
    path = _write_json(
        tmp_path / "rows.json",
        _payload(
            [
                {"pdf_row": 1, "pdf_name": "PT Synthetic Alpha", "company_id": 910001},
                {"pdf_row": 1, "pdf_name": "PT Synthetic Beta", "company_id": None},
            ]
        ),
    )

    with pytest.raises(SystemExit, match="duplicate pdf_row"):
        lkpm_import._load_pma_rows(path)


@pytest.mark.parametrize("bad_company_id", ["910001", 910001.0, True, False, [], {}])
def test_load_pma_rows_refuses_non_int_company_id(tmp_path: Path, bad_company_id: Any) -> None:
    path = _write_json(
        tmp_path / "rows.json",
        _payload([{"pdf_row": 1, "pdf_name": "PT Synthetic Alpha", "company_id": bad_company_id}]),
    )

    with pytest.raises(SystemExit, match="company_id"):
        lkpm_import._load_pma_rows(path)


_FAKE_ASYNCPG = """
class Connection:
    pass


class _Transaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class _FakeConn:
    def transaction(self):
        return _Transaction()

    async def fetchval(self, *args):
        return 1

    async def fetchrow(self, *args):
        return None

    async def execute(self, *args):
        return "OK"

    async def close(self):
        pass


async def connect(*args, **kwargs):
    return _FakeConn()
"""


def _make_isolated_cli(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    scripts_dir = tmp_path / "scripts"
    stub_dir = tmp_path / "stub"
    scripts_dir.mkdir()
    stub_dir.mkdir()
    script_copy = scripts_dir / SCRIPT_PATH.name
    shutil.copyfile(SCRIPT_PATH, script_copy)
    _write_json(scripts_dir / ".lkpm_credentials.json", {})
    (stub_dir / "asyncpg.py").write_text(_FAKE_ASYNCPG, encoding="utf-8")
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(stub_dir),
        "DATABASE_URL": "postgresql://synthetic@127.0.0.1:1/synthetic",
    }
    return script_copy, env


def _run_cli(script: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def test_cli_rows_file_beats_env_var_beats_sibling_default(tmp_path: Path) -> None:
    script, env = _make_isolated_cli(tmp_path)
    sibling = script.with_name(".lkpm_q1_2026_rows.json")
    _write_json(
        sibling,
        _payload([{"pdf_row": 1, "pdf_name": "PT Synthetic Sibling", "company_id": 910010}]),
    )
    env_file = _write_json(
        tmp_path / "env.json",
        _payload(
            [
                {"pdf_row": 1, "pdf_name": "PT Synthetic Env One", "company_id": 910011},
                {"pdf_row": 2, "pdf_name": "PT Synthetic Env Two", "company_id": None},
            ]
        ),
    )
    cli_file = _write_json(
        tmp_path / "cli.json",
        _payload(
            [
                {"pdf_row": 1, "pdf_name": "PT Synthetic Cli One", "company_id": 910012},
                {"pdf_row": 2, "pdf_name": "PT Synthetic Cli Two", "company_id": 910013},
                {"pdf_row": 3, "pdf_name": "PT Synthetic Cli Three", "company_id": None},
            ]
        ),
    )

    sibling_run = _run_cli(script, env, "--dry-run")
    assert sibling_run.returncode == 0, sibling_run.stderr
    assert "Total PDF rows: 1" in sibling_run.stderr
    assert "PT Synthetic Sibling" in sibling_run.stderr

    env_run = _run_cli(script, {**env, "LKPM_Q1_2026_ROWS_FILE": str(env_file)}, "--dry-run")
    assert env_run.returncode == 0, env_run.stderr
    assert "Total PDF rows: 2" in env_run.stderr
    assert "PT Synthetic Env One" in env_run.stderr
    assert "PT Synthetic Sibling" not in env_run.stderr

    cli_run = _run_cli(
        script,
        {**env, "LKPM_Q1_2026_ROWS_FILE": str(env_file)},
        "--dry-run",
        "--rows-file",
        str(cli_file),
    )
    assert cli_run.returncode == 0, cli_run.stderr
    assert "Total PDF rows: 3" in cli_run.stderr
    assert "PT Synthetic Cli One" in cli_run.stderr
    assert "PT Synthetic Env One" not in cli_run.stderr


def test_cli_fails_closed_when_rows_file_is_missing(tmp_path: Path) -> None:
    script, env = _make_isolated_cli(tmp_path)

    result = _run_cli(script, env, "--dry-run", "--rows-file", str(tmp_path / "absent.json"))

    assert result.returncode != 0
    assert "not found" in result.stderr
    assert "Total PDF rows:" not in result.stderr


def test_script_source_has_no_inline_row_table_or_person_names() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    # Split needles so this guard file itself stays clean under `git grep -i`.
    legacy_table = "LOR" + "I_59"
    forbidden_tables = {legacy_table, "PMA_ROWS"}

    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            assert node.target.id not in forbidden_tables, (
                f"inline row table {node.target.id} is forbidden"
            )
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assert target.id not in forbidden_tables, (
                        f"inline row table {target.id} is forbidden"
                    )
        if isinstance(node, (ast.List, ast.Tuple)):
            for elt in node.elts:
                if (
                    isinstance(elt, ast.Tuple)
                    and len(elt.elts) == 3
                    and isinstance(elt.elts[0], ast.Constant)
                    and type(elt.elts[0].value) is int
                    and isinstance(elt.elts[1], ast.Constant)
                    and isinstance(elt.elts[1].value, str)
                ):
                    raise AssertionError("script source must not contain a row tuple literal table")

    lowered = source.lower()
    for banned in ("lor" + "i", "bo" + "se", "anto" + "nello"):
        assert banned not in lowered
