"""The correction of the 18 months in the archive: what it changes, what it leaves, and the way back."""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from backend.core.collection_registry import LOGICAL_TO_PHYSICAL_COLLECTIONS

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
    """Qdrant in memory: scroll by pages of two, set and delete of payload keys, 404 for what is not there."""

    def __init__(self) -> None:
        d12, e33g = D12.removeprefix("training_"), E33G.removeprefix("training_")
        self.points: dict[str, dict[str, dict[str, Any]]] = {
            fix.EXAMPLES: {
                "1": {"text": _text(D12), "source": f"/x/{d12}.md", "filename": f"{d12}.md"},
                "2": {"text": _text(E33G), "metadata": {"file_path": f"/x/{e33g}.md"}},
                "3": {"text": "- Paspor valid min 18 bulan", "file_name": "someone_else.md"},
                "4": {"text": fix.ID_6, "file_name": f"{e33g}.md"},
                "6": {"text": f"{fix.LINES[E33G][0][0]}\n{fix.EN_6}", "file_name": f"{e33g}.md"},
                "5": {"text": "valid min 18 bulan\nlain", "file_name": f"{e33g}.md"},
            },
            fix.LAW: {
                "a": {"text": ARTICLE, "document_id": "PP_31_2013"},
                "b": {"text": ARTICLE + "\nPasal 104\nlain", "retrieval_scope": "current"},
                "c": {"text": ARTICLE, "retrieval_scope": "historical_only"},
                "d": {"text": "Pasal 90\npaling singkat 6 (enam) bulan"},
                "e": {"text": ARTICLE, "retrieval_scope": "current"},
            },
            fix.LAW_COPIES[0]: {"f": {"text": ARTICLE}},
        }
        self.writes = 0
        self.fail_at: int | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        _, _, collection, _, action = request.url.path.split("/", 4)
        if collection not in self.points:
            return httpx.Response(404, json={})
        body, points = json.loads(request.content), self.points[collection]
        if action == "scroll":
            ids = sorted(points)
            start = ids.index(body["offset"]) if "offset" in body else 0
            page = [{"id": i, "payload": copy.deepcopy(points[i])} for i in ids[start : start + 2]]
            after = ids[start + 2] if start + 2 < len(ids) else None
            return httpx.Response(200, json={"result": {"points": page, "next_page_offset": after}})
        assert request.url.params["wait"] == "true"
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
            {"id": f"row{i}", "document_id": d, "full_text": _text(d)}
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

    def text(self, document: str) -> str:
        return next(row["full_text"] for row in self.rows if row["document_id"] == document)

    def edit(self, document: str, old: str, new: str) -> None:
        for row in self.rows:
            if row["document_id"] == document:
                assert old in row["full_text"]
                row["full_text"] = row["full_text"].replace(old, new)


World = tuple[_Search, _Table]


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    import asyncpg

    search, table = _Search(), _Table()
    real = httpx.Client
    monkeypatch.setattr(
        fix.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(search), **kw)
    )

    async def connect(_url: str, *, statement_cache_size: int) -> _Table:
        assert statement_cache_size == 0, "a pooler keeps the named statements of the last run"
        return table

    monkeypatch.setattr(asyncpg, "connect", connect)
    for name in ("QDRANT_URL", "QDRANT_API_KEY", "DATABASE_URL"):
        monkeypatch.setenv(name, f"http://secret-{name.lower()}")
    return search, table


def _state(world: World) -> tuple[Any, Any]:
    return copy.deepcopy(world[0].points), copy.deepcopy(world[1].rows)


def test_the_collections_are_the_ones_the_assistant_reads() -> None:
    physical = LOGICAL_TO_PHYSICAL_COLLECTIONS
    assert fix.LAW == physical["legal_unified_hybrid"] == physical["legal_architect"]
    assert fix.EXAMPLES == physical["training_conversations_hybrid"]
    assert fix.LAW_COPIES[0] == physical["immigration_circulars"]


def test_every_new_line_stands_for_one_old_line_of_its_document() -> None:
    assert len(fix.LINES) == 15 and sum(map(len, fix.LINES.values())) == 30
    for document, lines in fix.LINES.items():
        assert len({line for pair in lines for line in pair}) == 2 * len(lines), document
        text, done, absent = fix.swap(document, _text(document), False, "x", fix.Report())
        assert len(done) == len(lines) and not absent and not fix.STILL_ASKS.search(text)
        assert "- KITAS berlaku 18 bulan" in text
        assert fix.swap(document, text, True, "x", fix.Report())[0] == _text(document)


def test_only_a_whole_line_that_stands_once_is_changed() -> None:
    old, new = fix.LINES[E33G][0]
    report = fix.Report()
    for text in (f"{old} dan foto\nCatatan: {old}", f"{old}\n{old}", f"{old}\n{new}"):
        assert fix.swap(E33G, text, False, text, report)[0] == text
    assert report.left == {f"{old}\n{old}", f"{old}\n{new}"}


def test_the_dry_run_shows_every_line_and_writes_nothing(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _state(world)
    assert fix.main([]) == 0
    out = capsys.readouterr().out
    assert fix.main(["--undo"]) == 0
    assert _state(world) == before and world[0].writes == world[1].writes == 0
    assert "dry run, nothing is written" in out
    for document, lines in fix.LINES.items():
        for old, new in lines:
            assert f"parent_documents {document}\n    today: {old}\n    right: {new}\n" in out
    old, new = fix.LINES[D12][0]
    assert f"{fix.EXAMPLES} 1 ({D12})\n    today: {old}\n    right: {new}\n" in out
    # 6 lines in the search, 3 passages of law, 30 lines in the table
    assert "TO CHANGE: 39 lines and passages of law" in out
    assert "legal_unified_2026: not there, skipped" in out
    assert "in no passage, old or right: training_kbli_villa_conversation_20251210" in out


def test_it_corrects_marks_names_what_is_left_and_goes_back(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    search, table = world
    before = _state(world)
    points = before[0]
    assert fix.main(["--apply"]) == 0
    out = capsys.readouterr().out
    examples, law = search.points[fix.EXAMPLES], search.points[fix.LAW]
    assert "12 months" in examples["1"]["text"] and "6 months" in examples["2"]["text"]
    mark = {"retrieval_scope": "historical_only", fix.NOTE_KEY: fix.NOTE}
    assert law["a"] == points[fix.LAW]["a"] | mark
    assert law["e"] == points[fix.LAW]["e"] | mark | {fix.BEFORE_KEY: "current"}
    assert search.points[fix.LAW_COPIES[0]]["f"] == {"text": ARTICLE} | mark
    # not ours, right already, cut by the edge; another article in force, history already, the law in force
    assert {k: examples[k] for k in "345"} == {k: points[fix.EXAMPLES][k] for k in "345"}
    assert {k: law[k] for k in "bcd"} == {k: points[fix.LAW][k] for k in "bcd"}
    assert f"LEFT {fix.EXAMPLES} 3 (not one of the 15 conversations): it asks" in out
    assert f"LEFT {fix.EXAMPLES} 5 ({E33G}): it still asks 'valid min 18 bulan'" in out
    assert f"LEFT {fix.LAW} b (None): it also holds articles 104" in out
    assert "CHANGED: 39 lines" in out and "LEFT: 3 texts" in out
    assert all(not fix.STILL_ASKS.search(row["full_text"]) for row in table.rows)

    writes = search.writes, table.writes
    assert fix.main(["--apply"]) == 0
    assert (search.writes, table.writes) == writes, "a second run finds nothing to do"
    out = capsys.readouterr().out
    assert "CHANGED: 0 lines" in out and "LEFT: 3 texts" in out

    assert fix.main(["--undo", "--apply"]) == 0
    assert _state(world) == before, "a line that was right before the first run stays right"
    assert "LEFT: 0 texts" in capsys.readouterr().out


def test_the_way_back_keeps_what_was_changed_by_hand_and_names_it(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    search, table = world
    before = _state(world)
    assert fix.main(["--apply"]) == 0
    by_hand = "- Passport: ask the office"
    point = search.points[fix.EXAMPLES]["2"]
    point["text"] = point["text"].replace(fix.EN_6, by_hand) + "\nA new line"
    table.edit(E33G, fix.EN_6, by_hand)
    table.edit(E33G, "Intro", "New intro")
    # the same words written by hand a second time: nobody can say which one is ours
    twice = "training_visa_003_e28a_investor_kitas"
    table.edit(twice, "End", fix.ID_6)
    search.points[fix.LAW]["e"]["retrieval_scope"] = "something else"
    law_by_hand = copy.deepcopy(search.points[fix.LAW]["e"])
    capsys.readouterr()

    assert fix.main(["--undo", "--apply"]) == 0
    out = capsys.readouterr().out
    (id_old, _), (en_old, _) = fix.LINES[E33G]
    expected = _text(E33G).replace(en_old, by_hand)
    assert point["text"] == expected + "\nA new line" and fix.LINES_KEY not in point
    assert table.text(E33G) == expected.replace("Intro", "New intro") and id_old in expected
    assert table.text(twice) == _text(twice).replace(fix.LINES[twice][0][0], fix.ID_6).replace(
        "End", fix.ID_6
    )
    assert search.points[fix.LAW]["e"] == law_by_hand
    for named in (
        f"LEFT {fix.EXAMPLES} 2 ({E33G}): changed by hand, it stays: {fix.EN_6!r}",
        f"LEFT parent_documents {E33G}: changed by hand, it stays: {fix.EN_6!r}",
        f"LEFT parent_documents {twice}: more than once",
        f"LEFT {fix.LAW} e (None): its scope was changed by hand",
        "LEFT: 4 texts",
    ):
        assert named in out
    # everything else is as it was
    touched = {E33G, twice}
    assert [r for r in table.rows if r["document_id"] not in touched] == [
        r for r in before[1] if r["document_id"] not in touched
    ]
    assert {k: v for k, v in search.points[fix.EXAMPLES].items() if k != "2"} == {
        k: v for k, v in before[0][fix.EXAMPLES].items() if k != "2"
    }


def test_a_line_of_ours_that_could_not_go_back_keeps_its_number(world: World) -> None:
    search, _ = world
    assert fix.main(["--apply"]) == 0
    point = search.points[fix.EXAMPLES]["2"]
    point["text"] += f"\n{fix.ID_6}"
    assert fix.main(["--undo", "--apply"]) == 0
    assert point[fix.LINES_KEY] == [0] and fix.LINES[E33G][1][0] in point["text"]
    point["text"] = point["text"].removesuffix(f"\n{fix.ID_6}")
    assert fix.main(["--undo", "--apply"]) == 0
    assert point["text"] == _text(E33G) and fix.LINES_KEY not in point


def test_a_second_correction_of_a_passage_adds_its_numbers(world: World) -> None:
    search, _ = world
    point = search.points[fix.EXAMPLES]["2"]
    (old, new), (en_old, en_new) = fix.LINES[E33G]
    point["text"] = f"{old}\n{old}\n{en_old}"
    assert fix.main(["--apply"]) == 0 and point[fix.LINES_KEY] == [1]
    point["text"] = f"{old}\n{en_new}"
    assert fix.main(["--apply"]) == 0
    assert point["text"] == f"{new}\n{en_new}" and point[fix.LINES_KEY] == [0, 1]


def test_an_old_article_that_is_not_recognised_is_said(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    law = world[0].points[fix.LAW]
    law.clear()
    law["g"] = {"text": ARTICLE, "metadata": {"document_id": "PP_31_2013"}}
    assert fix.main(["--apply"]) == 0
    assert fix.main([]) == 0
    out = capsys.readouterr().out
    assert f"{fix.LAW} g (PP_31_2013)" in out
    assert "no passage holds" not in out, "a passage already marked is recognised too"
    law["g"] = {"text": ARTICLE.replace("pekerjaan", "p ekerjaan")}
    assert fix.main([]) == 0
    assert f"LEFT {fix.LAW}: no passage holds the words of the old article" in capsys.readouterr().out


def test_a_conversation_that_is_not_in_the_table_is_said(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world[1].rows = [row for row in world[1].rows if row["document_id"] != D12]
    assert fix.main([]) == 0
    assert f"LEFT parent_documents {D12}: not in the table" in capsys.readouterr().out


@pytest.mark.parametrize("way", [["--apply"], ["--undo", "--apply"]])
def test_a_stop_at_any_write_is_taken_up_again(
    way: list[str], monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    search, table = request.getfixturevalue("world")
    start = _state((search, table))
    assert fix.main(["--apply"]) == 0
    done = _state((search, table))
    begin, end = (start, done) if way == ["--apply"] else (done, start)
    search.points, table.rows = copy.deepcopy(begin[0]), copy.deepcopy(begin[1])
    search.writes = 0
    assert fix.main(way) == 0
    total = search.writes
    assert total >= 5
    for stop in range(1, total + 1):
        search.points, table.rows = copy.deepcopy(begin[0]), copy.deepcopy(begin[1])
        search.writes, table.writes, search.fail_at = 0, 0, stop
        assert fix.main(way) == 1 and table.writes == 0
        search.fail_at = None
        assert fix.main(way) == 0 and _state((search, table)) == end, stop


def test_a_search_error_names_its_kind_and_no_address(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world[0].fail_at = 2
    assert fix.main(["--apply"]) == 1
    caught = capsys.readouterr()
    assert "STOPPED: HTTPStatusError 500" in caught.err and "Run it again" in caught.err
    assert "secret" not in caught.out + caught.err


@pytest.mark.parametrize("name", ["EXAMPLES", "LAW"])
def test_a_collection_that_is_not_there_stops_before_the_first_write(
    world: World, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    del world[0].points[getattr(fix, name)]
    before = _state(world)
    assert fix.main(["--apply"]) == 1
    assert _state(world) == before and world[0].writes == 0
    err = capsys.readouterr().err
    assert f"the collection {getattr(fix, name)} is not there" in err
    assert "Nothing was written." in err and "Run it again" not in err


def test_a_missing_setting_is_named(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("QDRANT_API_KEY")
    assert fix.main(["--apply"]) == 2
    assert "Not set: QDRANT_API_KEY." in capsys.readouterr().err and world[0].writes == 0


def test_a_row_that_changed_meanwhile_leaves_the_whole_table_as_it_was(world: World) -> None:
    _, table = world
    rows, table.race = copy.deepcopy(table.rows), True
    assert fix.main(["--apply"]) == 1
    assert table.rows == rows
