"""The correction of the 18 months in the archive: what it changes, what it leaves, and the way back."""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

_PATH = Path(__file__).resolve().parents[3] / "scripts" / "ops" / "fix_old_passport_lines.py"
_SPEC = importlib.util.spec_from_file_location("fix_old_passport_lines", _PATH)
assert _SPEC and _SPEC.loader
fix = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fix)

D12 = "training_visa_005_d12_business_investigation"
E33G = "training_visa_001_e33g_digital_nomad_basic"
ARTICLE = (
    "Pasal 103\n(2) a. Paspor Kebangsaan yang sah dan masih berlaku:\n2. paling singkat 18 (delapan belas) bulan bagi "
    "yang akan melakukan pekerjaan"
)


def _text(document: str) -> str:
    return (
        "Intro\n"
        + "\n".join(f"  {old}" for old, _ in fix.LINES[document])
        + "\n- KITAS berlaku 18 bulan\nEnd"
    )


class _Search:
    """Qdrant in memory: scroll by pages of two, set and delete of payload keys."""

    def __init__(self) -> None:
        self.points: dict[str, dict[str, dict[str, Any]]] = {
            fix.EXAMPLES: {
                "1": {"text": _text(D12), "file_name": f"{D12.removeprefix('training_')}.md"},
                "2": {
                    "text": _text(E33G),
                    "metadata": {"file_path": f"/x/{E33G.removeprefix('training_')}.md"},
                },
                "3": {"text": "- Paspor valid min 18 bulan", "file_name": "someone_else.md"},
                "4": {
                    "text": "- Paspor kebangsaan berlaku minimal 6 bulan",
                    "file_name": "someone_else.md",
                },
            },
            fix.LAW: {
                "a": {"text": ARTICLE, "document_id": "PP_31_2013"},
                "b": {"text": ARTICLE + "\nPasal 104\nlain", "document_id": "PP_31_2013"},
                "c": {"text": ARTICLE, "retrieval_scope": "historical_only"},
                "d": {"text": "Pasal 90\npaling singkat 6 (enam) bulan"},
            },
        }
        self.writes = 0
        self.fail_at: int | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        _, _, collection, _, action = request.url.path.split("/", 4)
        body, points = json.loads(request.content), self.points[collection]
        if action == "scroll":
            ids = sorted(points)
            start = ids.index(body["offset"]) if "offset" in body else 0
            page = [{"id": i, "payload": copy.deepcopy(points[i])} for i in ids[start : start + 2]]
            after = ids[start + 2] if start + 2 < len(ids) else None
            return httpx.Response(200, json={"result": {"points": page, "next_page_offset": after}})
        self.writes += 1
        if self.writes == self.fail_at:
            return httpx.Response(500, json={})
        for point_id in body["points"]:
            if action == "payload/delete":
                for key in body["keys"]:
                    points[point_id].pop(key, None)
            else:
                assert action == "payload"
                points[point_id].update(body["payload"])
        return httpx.Response(200, json={"result": {}})


class _Table:
    def __init__(self) -> None:
        self.rows = [
            {"id": d[:9] + str(i), "document_id": d, "full_text": _text(d)}
            for i, d in enumerate(fix.LINES)
        ]
        self.writes = 0
        self.race = False

    def transaction(self) -> _Table:
        return self

    async def __aenter__(self) -> None:
        self.before = copy.deepcopy(self.rows)

    async def __aexit__(self, kind: object, *_: object) -> None:
        if kind:
            self.rows = self.before

    async def fetch(self, _sql: str, documents: list[str]) -> list[dict[str, Any]]:
        return [dict(row) for row in self.rows if row["document_id"] in documents]

    async def execute(self, sql: str, new: str, count: int, row_id: str, old: str) -> str:
        assert "full_text = $4" in sql and count == len(new)
        self.writes += 1
        for row in self.rows:
            if (
                row["id"] == row_id
                and row["full_text"] == old
                and not (self.race and self.writes == 3)
            ):
                row["full_text"] = new
                return "UPDATE 1"
        return "UPDATE 0"

    async def close(self) -> None:
        return None


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> tuple[_Search, _Table]:
    import asyncpg

    search, table = _Search(), _Table()
    real = httpx.Client
    monkeypatch.setattr(
        fix.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(search), **kw)
    )

    async def connect(_url: str) -> _Table:
        return table

    monkeypatch.setattr(asyncpg, "connect", connect)
    for name in ("QDRANT_URL", "QDRANT_API_KEY", "DATABASE_URL"):
        monkeypatch.setenv(name, f"http://secret-{name.lower()}")
    return search, table


def test_every_new_line_stands_for_one_old_line_of_its_document() -> None:
    assert len(fix.LINES) == 15 and sum(map(len, fix.LINES.values())) == 30
    for document, lines in fix.LINES.items():
        assert len({old for old, _ in lines}) == len({new for _, new in lines}) == len(lines), (
            document
        )
        text, changed = fix.swap(document, _text(document), undo=False)
        assert changed == len(lines) and not fix.STILL_ASKS.search(text)
        assert "- KITAS berlaku 18 bulan" in text
        assert fix.swap(document, text, undo=True) == (_text(document), len(lines))


def test_only_a_whole_line_is_changed() -> None:
    old = fix.LINES[E33G][0][0]
    text = f"{old} dan foto\nCatatan: {old}"
    assert fix.swap(E33G, text, undo=False) == (text, 0)


def test_the_dry_run_writes_nothing(
    world: tuple[_Search, _Table], capsys: pytest.CaptureFixture[str]
) -> None:
    search, table = world
    points, rows = copy.deepcopy(search.points), copy.deepcopy(table.rows)
    assert fix.main([]) == 0 and fix.main(["--undo"]) == 0
    assert (search.points, table.rows, search.writes, table.writes) == (points, rows, 0, 0)
    out = capsys.readouterr().out
    assert "dry run, nothing is written" in out and "parent_documents: 30 lines to change" in out


def test_it_corrects_marks_and_goes_back(
    world: tuple[_Search, _Table], capsys: pytest.CaptureFixture[str]
) -> None:
    search, table = world
    points, rows = copy.deepcopy(search.points), copy.deepcopy(table.rows)
    assert fix.main(["--apply"]) == 0
    out = capsys.readouterr().out
    examples, law = search.points[fix.EXAMPLES], search.points[fix.LAW]
    assert "12 months" in examples["1"]["text"] and "6 months" in examples["2"]["text"]
    assert law["a"] == points[fix.LAW]["a"] | fix.MARK
    # not ours, a passage with another article in force, one that was already history, one of the law in force
    assert (
        examples["3"] == points[fix.EXAMPLES]["3"] and "3: still asks for the old validity" in out
    )
    assert {k: law[k] for k in "bcd"} == {k: points[fix.LAW][k] for k in "bcd"}
    assert "b: not marked, it also holds articles 104" in out
    assert all(not fix.STILL_ASKS.search(row["full_text"]) for row in table.rows)

    writes = search.writes, table.writes
    assert fix.main(["--apply"]) == 0
    assert (search.writes, table.writes) == writes, "a second run finds nothing to do"

    assert fix.main(["--undo", "--apply"]) == 0
    assert (search.points, table.rows) == (points, rows)


def test_a_search_error_stops_before_the_table(
    world: tuple[_Search, _Table], capsys: pytest.CaptureFixture[str]
) -> None:
    search, table = world
    search.fail_at = 2
    assert fix.main(["--apply"]) == 1
    assert table.writes == 0
    caught = capsys.readouterr()
    assert "STOPPED: HTTPStatusError 500" in caught.err and "secret" not in caught.out + caught.err
    assert fix.main(["--apply"]) == 0, "it goes on from where it stopped"


def test_a_row_that_changed_meanwhile_leaves_the_whole_table_as_it_was(
    world: tuple[_Search, _Table],
) -> None:
    _, table = world
    rows, table.race = copy.deepcopy(table.rows), True
    assert fix.main(["--apply"]) == 1
    assert table.rows == rows
