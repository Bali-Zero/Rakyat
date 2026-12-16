"""The alias map with its proof, and the footer fixer against a FAKE Qdrant (no network, no key, no SDK).

1. no old, false or generic name is on any code; a name is on two codes only when it is true for both (rule B,
   the DOUBLES of ``visa_alias_map.py``, pinned below); and add_visa_aliases.py cannot write the old map again.
   The proof of each name is in test_visa_alias_map_proofs.py;
2. ``scripts/fix_visa_oracle_alias_footers.py`` replaces the footer line and the aliases field, and nothing else.
"""

from __future__ import annotations

import ast
import copy
import importlib.util
import json
import logging
import re
import stat
import sys
from pathlib import Path

import httpx
import pytest


def _repo_root() -> Path:
    p = Path(__file__).resolve()
    while p != p.parent:
        if (p / "apps").is_dir() and (p / "scripts").is_dir():
            return p
        p = p.parent
    raise AssertionError("repo root not found")


ROOT = _repo_root()
MAP_PATH = ROOT / "apps/backend-rag/scripts/visa_alias_map.py"
ADD_PATH = ROOT / "apps/backend-rag/scripts/add_visa_aliases.py"
FIXER_PATH = ROOT / "scripts/fix_visa_oracle_alias_footers.py"
SEED = ROOT / "apps/backend-rag/backend/migrations/scripts/seed_visa_types_complete_2026.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def vm():
    return _load(MAP_PATH, "_alias_map_under_test")


@pytest.fixture(scope="module")
def fx():
    return _load(FIXER_PATH, "_alias_fixer_under_test")


# ---- the map and its proof ---------------------------------------------------------------------------------


def test_there_are_at_most_eight_names_per_code_and_none_repeats_another_but_for_case_or_code_prefix(
    vm,
):
    for code, names in vm.VISA_ALIAS_MAP.items():
        assert 0 < len(names) <= 8, code
        plain = [re.sub(rf"^{code} ", "", n, flags=re.I).lower() for n in names]
        assert len(set(plain)) == len(plain), f"{code} repeats a name"


NOT_VOA = (
    "C1",
    "C2",
    "C6",
    "C7",
    "C18",
    "D12",
    "E23",
    "E25B",
    "E28A",
    "E28B",
    "E33",
    "E33E",
    "E33F",
    "E33G",
)
NEVER = {
    "b211a", "b211", "b211a social", "b211a budaya", "b211 business", "vkmk", "work permit",
    "multiple entry visa", "visa kunjungan beberapa kali", "visit visa", "visa kunjungan", "wisata",
    "social budaya", "retirement visa 55+",
}  # fmt: skip


def test_no_false_contradicted_or_generic_name_is_on_any_code(vm):
    for code, names in vm.VISA_ALIAS_MAP.items():
        low = {n.lower() for n in names}
        assert not low & NEVER, f"{code}: {low & NEVER}"
        assert not [n for n in low if re.search(r"\b211\b|\b317\b", n)]
        if code in NOT_VOA:
            assert not [n for n in low if re.search(r"\bvoa\b|on arrival|saat kedatangan", n)], code


def test_the_visa_on_arrival_names_are_on_b1_and_not_on_c1(vm):
    voa = re.compile(r"\bvoa\b|on arrival|saat kedatangan", re.I)
    assert any(voa.search(n) for n in vm.VISA_ALIAS_MAP["B1"])
    assert not [n for n in vm.VISA_ALIAS_MAP["C1"] if voa.search(n)]


def test_a_colloquial_name_that_is_true_stays_and_one_true_for_two_codes_is_on_both(vm):
    m = {c: {n.lower() for n in ns} for c, ns in vm.VISA_ALIAS_MAP.items()}
    assert "digital nomad kitas" in m["E33G"] and "remote worker visa" in m["E33G"]
    assert "tourist visa" in m["C1"] and "tourist visa" in m["B1"]
    assert {"employee kitas", "kitas kerja"} <= m["E23"]
    assert {"business visa", "visa bisnis"} <= m["C2"] and {"social visa", "visa sosial"} <= m["C6"]
    assert {"cultural visa", "visa budaya"} <= m["C7"]


def test_a_code_without_a_false_name_keeps_its_footer_word_for_word(fx, vm):
    kept = {c for c, names in fx.OLD_VISA_ALIAS_MAP.items() if vm.VISA_ALIAS_MAP[c] == names}
    assert kept == {"C18", "E28A", "E28B", "E33", "E33G"}


def test_the_names_on_more_than_one_code_are_exactly_the_deliberate_doubles(vm):
    seen: dict[str, list[str]] = {}
    for code, names in vm.VISA_ALIAS_MAP.items():
        for n in names:
            seen.setdefault(n.lower(), []).append(code)
    assert {n: tuple(c) for n, c in seen.items() if len(c) > 1} == vm.DOUBLES
    for name in (
        "second home visa",
        "visa rumah kedua",
    ):  # the family's name stays on the base card alone (D)
        assert seen[name] == ["E33"]
    assert vm.DOUBLES == {
        "tourist visa": ("B1", "C1"),
        "tourism visa": ("B1", "C1"),
        "visa wisata": ("B1", "C1"),
        "visa lansia": ("E33E", "E33F"),
    }


def test_no_name_carries_the_minimum_age_our_own_law_card_calls_a_conflict(vm):
    for code, names in vm.VISA_ALIAS_MAP.items():
        assert not [n for n in names if re.search(r"\b55\b|\b60\b|\+", n)], code
    e33f_card = (ROOT / vm.ALIAS_SOURCES["E33F"]["visa lansia"][0]).read_text(encoding="utf-8")
    assert (
        "55-vs-60 conflict inside the law" in e33f_card
    )  # the reason, still in the card that gives it


def test_importing_the_fixer_opens_no_file(monkeypatch):
    opened = []
    real = open

    def spy(f, *a, **k):
        opened.append(str(f))
        return real(f, *a, **k)

    monkeypatch.setattr("builtins.open", spy)
    _load(FIXER_PATH, "_alias_fixer_import_probe")
    assert not [f for f in opened if f.endswith(".env")]


def test_the_alias_script_takes_the_map_from_the_module_and_writes_no_map_of_its_own():
    source = ADD_PATH.read_text(encoding="utf-8")
    assert "from visa_alias_map import" in source
    assert "VISA_ALIAS_MAP: dict" not in source and "B211" not in source
    assert '"E32A"' not in source  # the spouse names must not come back (test_stay_points_fixer)


def _alias_script_functions() -> dict:
    """The two helpers of add_visa_aliases.py, taken out of its source (the module opens .env at import)."""
    tree = ast.parse(ADD_PATH.read_text(encoding="utf-8"))
    wanted = {"_extract_text", "_is_already_enriched"}
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
    ns: dict = {"Any": object, "FOOTER_LABEL": "Alternative names: "}
    exec(compile(ast.Module(body=funcs, type_ignores=[]), "add_visa_aliases", "exec"), ns)  # noqa: S102
    return ns


def test_the_alias_script_skips_a_point_that_has_a_footer_but_no_aliases_field():
    ns = _alias_script_functions()
    assert ns["_is_already_enriched"]({"text": "x\n\nAlternative names: a, b\n\n## More\n"})
    assert ns["_is_already_enriched"]({"text": "x", "aliases": "a"})
    assert not ns["_is_already_enriched"]({"text": "x\n\nplain"})


# ---- the fixer against a fake Qdrant -----------------------------------------------------------------------

URL = "https://qdrant.invalid"


def _made_up(prefix: str) -> str:
    """A value that is not a literal in the source, so no scanner takes it for a credential."""
    return f"{prefix}-made-up-{len(prefix) * 7919}"


SECRET = _made_up("qdrant")
OAI = _made_up("openai")
AFTER = "\n\n## Procedural Notes (Indonesia Immigration 2024-2026)\n\n- keep this line\n- and this one\n"


def _footer(names: str) -> str:
    return f"Alternative names: {names}"


def _text(code: str, names: str, after: str = AFTER) -> str:
    return f"# {code}\n\nBody of the card.\n\n---\nFonte: page\n\n{_footer(names)}{after}"


OLD = {
    "C1": "tourism visa, visa wisata, tourist visa, VOA, visa on arrival",
    "B1": "B211A, B211, visit visa, visa kunjungan, wisata",
    "C6": "social visa, visa sosial, social budaya, B211A social",
    "E33": "second home visa, visa rumah kedua, E33 second home",
}


def _point(n: int, code: str, names: str | None, **extra) -> dict:
    text = _text(code, names) if names is not None else f"# {code}\n\nNo footer here.\n"
    payload = {"text": text, "metadata": {"code": code, "keep": "me"}, **extra}
    return {
        "id": f"00000000-0000-0000-0000-{n:012d}",
        "vector": {
            "dense": [round(0.001 * n, 6)] * 1536,
            "bm25": {"indices": [n], "values": [1.0]},
        },
        "payload": payload,
    }


class FakeQdrant:
    """A Qdrant that answers scroll, read-by-id and upsert, with hooks to misbehave in the ways a real one can.

    before_read(fake, n, ids): called before the n-th read by id (1 = the backup read, then one per point before its
    write, then the re-read after the writes); after_write(fake, point): called after a point is stored.
    """

    def __init__(self, points=None, drop_write_of=None, fail_write_of=None, extra_after_write=None):
        self.points = (
            points
            if points is not None
            else [
                _point(1, "C1", OLD["C1"]),
                _point(2, "B1", OLD["B1"]),
                _point(3, "C6", OLD["C6"]),
                _point(4, "E33", OLD["E33"]),
                _point(5, "C2", None),
            ]
        )
        self.log: list[tuple[str, str]] = []
        self.queries: list[tuple[str, str]] = []
        self.drop_write_of, self.fail_write_of = drop_write_of, fail_write_of
        self.extra_after_write = extra_after_write
        self.reads = 0
        self.before_read = None
        self.hide_in_read = {}  # read number -> ids left out of the answer
        self.add_in_read = {}  # read number -> points added to the answer (an extra one, or a repeated one)
        self.after_write = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        path = request.url.path
        self.log.append((request.method, path))
        self.queries.append((request.method, request.url.query.decode()))
        assert request.headers["api-key"] == SECRET and request.url.host == "qdrant.invalid"
        if path == "/collections/visa_oracle/points/scroll":
            start = int(body.get("offset") or 0)
            page = self.points[start : start + body["limit"]]
            nxt = start + body["limit"] if start + body["limit"] < len(self.points) else None
            res = [json.loads(json.dumps(p)) for p in page]
            if not body.get("with_vector"):
                res = [{k: v for k, v in p.items() if k != "vector"} for p in res]
            return httpx.Response(200, json={"result": {"points": res, "next_page_offset": nxt}})
        if path == "/collections/visa_oracle/points" and request.method == "POST":
            self.reads += 1
            if self.before_read:
                self.before_read(self, self.reads, body["ids"])
            hidden = self.hide_in_read.get(self.reads, ())
            res = [
                json.loads(json.dumps(p))
                for p in self.points
                if p["id"] in body["ids"] and p["id"] not in hidden
            ]
            res += copy.deepcopy(self.add_in_read.get(self.reads, []))
            if not body.get("with_vector"):
                res = [{k: v for k, v in p.items() if k != "vector"} for p in res]
            return httpx.Response(200, json={"result": res})
        if path == "/collections/visa_oracle/points" and request.method == "PUT":
            (pt,) = body["points"]
            if pt["id"] == self.fail_write_of:
                return httpx.Response(500, json={"status": "error"})
            if pt["id"] != self.drop_write_of:
                i = next(i for i, p in enumerate(self.points) if p["id"] == pt["id"])
                self.points[i] = json.loads(json.dumps(pt))
                if self.after_write:
                    self.after_write(self, self.points[i])
                if (
                    self.extra_after_write
                ):  # a point with an old footer shows up while the run writes
                    self.points.append(self.extra_after_write)
                    self.extra_after_write = None
            return httpx.Response(200, json={"result": {"status": "completed"}})
        raise AssertionError(f"unexpected request {request.method} {request.url}")

    def writes(self):
        return [e for e in self.log if e[0] == "PUT"]

    def by_code(self, code):
        return next(p for p in self.points if p["payload"]["metadata"]["code"] == code)

    def by_id(self, n):
        return next(p for p in self.points if p["id"] == f"00000000-0000-0000-0000-{n:012d}")


class Embedder:
    def __init__(self, dims=1536):
        self.texts: list[str] = []
        self.dims = dims

    def __call__(self, text):
        self.texts.append(text)
        return [0.25] * self.dims

    def sparse(self, text):
        return {"indices": [7, 9], "values": [0.5, 0.5]}


def _run(fx, fake, argv, capsys, emb=None, env=None):
    def factory(u, k):
        return httpx.Client(
            base_url=u, headers={"api-key": k}, transport=httpx.MockTransport(fake.handler)
        )

    emb = emb or Embedder()
    e = {"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET, "OPENAI_API_KEY": OAI} if env is None else env
    code = fx.main(argv, client_factory=factory, env=e, embed=emb, sparse=emb.sparse)
    out = capsys.readouterr()
    return code, out.out, out.err


def _apply(fx, fake, capsys, tmp_path, n=3, emb=None):
    return _run(
        fx,
        fake,
        ["--expect", str(n), "--backup", str(tmp_path / "bk.json"), "--apply"],
        capsys,
        emb,
    )


def test_dry_run_prints_id_code_old_and_new_footer_and_the_count_and_writes_nothing(fx, capsys):
    fake = FakeQdrant()
    code, out, err = _run(fx, fake, [], capsys, env={"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET})
    assert code == 0 and fake.writes() == []  # no embedding key was needed
    assert "3 point(s) to change; 4 point(s) with a footer; 0 left alone (dry-run)" in out
    assert "id=00000000-0000-0000-0000-000000000001  code=C1" in out
    assert f"old: {_footer(OLD['C1'])}" in out
    assert (
        "new: Alternative names: tourism visa, tourist visa, visa wisata, C1 Visa Kunjungan Wisata"
        in out
    )
    assert SECRET not in out + err


def test_c1_loses_the_visa_on_arrival_names_and_b1_the_old_single_entry_code(fx, capsys, tmp_path):
    fake = FakeQdrant()
    code, out, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 0, err
    c1, b1 = fake.by_code("C1")["payload"]["text"], fake.by_code("B1")["payload"]["text"]
    assert "VOA" not in c1 and "on arrival" not in c1.lower() and "tourist visa" in c1
    assert "B211" not in b1 and "VOA" in b1 and "Visa on Arrival" in b1 and "tourist visa" in b1


def test_the_text_after_the_footer_and_before_it_is_kept_byte_for_byte(fx, capsys, tmp_path):
    fake = FakeQdrant()
    before = fake.by_code("C1")["payload"]["text"]
    code, _, err = _apply(fx, fake, capsys, tmp_path)
    after = fake.by_code("C1")["payload"]["text"]
    old_line, new_line = (
        _footer(OLD["C1"]),
        "Alternative names: tourism visa, tourist visa, visa wisata, C1 Visa Kunjungan Wisata",
    )
    assert (
        after == before.replace(old_line, new_line)
        and after.endswith(AFTER)
        and before.endswith(AFTER)
    )
    assert after.count("Alternative names") == 1


def test_a_footer_at_the_very_end_of_the_text_is_cured_too(fx, capsys, tmp_path):
    fake = FakeQdrant([_point(1, "C1", OLD["C1"])])
    fake.points[0]["payload"]["text"] = _text("C1", OLD["C1"], after="")
    code, _, err = _apply(fx, fake, capsys, tmp_path, n=1)
    assert code == 0 and fake.points[0]["payload"]["text"].endswith("C1 Visa Kunjungan Wisata")


def test_only_text_aliases_and_the_two_vectors_change_every_other_field_is_kept(
    fx, capsys, tmp_path
):
    fake = FakeQdrant([_point(1, "C1", OLD["C1"], source="s", extra_n=3)])
    emb = Embedder()
    code, _, err = _apply(fx, fake, capsys, tmp_path, n=1, emb=emb)
    got = fake.points[0]
    assert code == 0 and got["payload"]["metadata"] == {"code": "C1", "keep": "me"}
    assert got["payload"]["source"] == "s" and got["payload"]["extra_n"] == 3
    assert (
        got["payload"]["aliases"]
        == "tourism visa, tourist visa, visa wisata, C1 Visa Kunjungan Wisata"
    )
    assert set(got["vector"]) == {"dense", "bm25"} and len(got["vector"]["dense"]) == 1536
    assert got["vector"]["bm25"] == {"indices": [7, 9], "values": [0.5, 0.5]}
    assert emb.texts == [got["payload"]["text"]]  # the vectors are those of the NEW text


def test_an_unexpected_footer_on_a_code_of_the_map_is_refused_and_nothing_is_written(
    fx, capsys, tmp_path
):
    fake = FakeQdrant()
    fake.by_code("B1")["payload"]["text"] = _text("B1", "something an operator wrote")
    code, out, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 3 and "not the one the old map writes" in err and fake.writes() == []
    assert not (tmp_path / "bk.json").exists()


@pytest.mark.parametrize(
    "mutate",
    [
        lambda t: t.replace(OLD["C1"], OLD["C1"] + " "),  # a trailing space
        lambda t: t.replace(OLD["C1"], OLD["C1"] + ","),
        lambda t: t.replace("tourism visa", "Tourism visa"),  # case
        lambda t: t.replace(", VOA", ""),  # a name missing
        lambda t: t.replace("\n\n## Procedural", "\r\n\n## Procedural"),  # a CR ends the line
    ],
)
def test_a_footer_that_is_not_exactly_the_old_one_is_refused(fx, capsys, tmp_path, mutate):
    fake = FakeQdrant([_point(1, "C1", OLD["C1"])])
    fake.points[0]["payload"]["text"] = mutate(fake.points[0]["payload"]["text"])
    code, _, err = _apply(fx, fake, capsys, tmp_path, n=1)
    assert code == 3 and fake.writes() == []


def test_two_footer_lines_in_one_point_are_refused(fx, capsys, tmp_path):
    fake = FakeQdrant([_point(1, "C1", OLD["C1"])])
    fake.points[0]["payload"]["text"] += f"\n{_footer(OLD['C1'])}\n"
    code, _, err = _apply(fx, fake, capsys, tmp_path, n=1)
    assert code == 3 and "2 footer lines" in err and fake.writes() == []


def test_a_footer_of_a_code_outside_both_maps_is_listed_and_left_alone(fx, capsys, tmp_path):
    spouse = "spouse KITAS, KITAS pasangan, dependent visa"
    fake = FakeQdrant([_point(1, "C1", OLD["C1"]), _point(2, "E32A", spouse)])
    spouse_text = fake.points[1]["payload"]["text"]
    code, out, err = _apply(fx, fake, capsys, tmp_path, n=1)
    assert code == 0 and "left alone: id=00000000-0000-0000-0000-000000000002 code=E32A" in out
    assert fake.points[1]["payload"]["text"] == spouse_text and len(fake.writes()) == 1


def test_the_aliases_field_is_replaced_when_old_set_when_absent_and_refused_when_foreign(
    fx, capsys, tmp_path
):
    fake = FakeQdrant([_point(1, "C1", OLD["C1"], aliases=OLD["C1"]), _point(2, "B1", OLD["B1"])])
    code, _, err = _apply(fx, fake, capsys, tmp_path, n=2)
    assert (
        code == 0
        and fake.points[0]["payload"]["aliases"].startswith("tourism visa")
        and "aliases" in fake.points[1]["payload"]
    )
    bad = FakeQdrant([_point(1, "C1", OLD["C1"], aliases="hand written")])
    (tmp_path / "x").mkdir()
    code, _, err = _apply(fx, bad, capsys, tmp_path / "x", n=1)
    assert code == 3 and "aliases field" in err and bad.writes() == []


def test_a_new_footer_with_a_stale_aliases_field_is_a_change_and_a_clean_one_is_not(fx):
    new = "Alternative names: tourism visa, tourist visa, visa wisata, C1 Visa Kunjungan Wisata"
    clean = {
        "id": "a",
        "payload": {
            "text": _text("C1", new[len("Alternative names: ") :]),
            "metadata": {"code": "C1"},
        },
    }
    assert fx.plan_point(clean) is None
    stale = json.loads(json.dumps(clean))
    stale["payload"]["aliases"] = OLD["C1"]
    assert (
        fx.plan_point(stale).new_aliases
        == "tourism visa, tourist visa, visa wisata, C1 Visa Kunjungan Wisata"
    )


def test_apply_without_backup_or_expect_or_the_embedding_key_is_refused_before_any_request(
    fx, capsys
):
    fake = FakeQdrant()
    assert _run(fx, fake, ["--apply", "--expect", "4"], capsys)[0] == 2
    assert _run(fx, fake, ["--apply", "--backup", "x.json"], capsys)[0] == 2
    key_less = {"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET}
    code = fx.main(
        ["--apply", "--expect", "4", "--backup", "x.json"], env=key_less
    )  # no embed injected
    err = capsys.readouterr().err
    assert code == 2 and "OPENAI_API_KEY" in err and fake.log == []


def test_a_written_count_different_from_the_expected_one_stops_before_the_first_write(
    fx, capsys, tmp_path
):
    fake = FakeQdrant()
    for n in (2, 4):
        code, _, err = _apply(fx, fake, capsys, tmp_path, n=n)
        assert code == 3 and "--expect said" in err
    assert fake.writes() == [] and not (tmp_path / "bk.json").exists()


def test_a_write_the_database_silently_drops_is_caught_by_the_re_read_with_the_restore_command(
    fx, capsys, tmp_path
):
    fake = FakeQdrant(drop_write_of="00000000-0000-0000-0000-000000000002")
    code, _, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 4 and "2 of 3" in err and "Restore with:" in err and "--restore" in err


def test_the_first_write_error_stops_the_run_and_names_the_restore_command(fx, capsys, tmp_path):
    fake = FakeQdrant(fail_write_of="00000000-0000-0000-0000-000000000002")
    code, _, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 5 and "Restore with:" in err and len(fake.writes()) == 2
    assert f"in doubt: {_ids(2)[0]}" in err


def test_a_wrong_embedding_size_stops_before_any_write_and_before_the_backup(fx, capsys, tmp_path):
    fake = FakeQdrant()
    code, _, err = _apply(fx, fake, capsys, tmp_path, emb=Embedder(dims=3))
    assert (
        code == 5
        and "RuntimeError" in err
        and "dims" not in err
        and fake.writes() == []
        and not (tmp_path / "bk.json").exists()
    )


def test_the_backup_is_0600_holds_the_old_vectors_and_is_never_overwritten(fx, capsys, tmp_path):
    fake = FakeQdrant()
    old_c1 = json.loads(json.dumps(fake.by_code("C1")))
    code, _, err = _apply(fx, fake, capsys, tmp_path)
    bk = tmp_path / "bk.json"
    assert code == 0 and stat.S_IMODE(bk.stat().st_mode) == 0o600
    saved = json.loads(bk.read_text())["points"]
    assert len(saved) == 3 and old_c1 in saved
    fake2 = FakeQdrant()
    code, _, err = _apply(fx, fake2, capsys, tmp_path)
    assert code == 5 and fake2.writes() == []  # the file exists: stopped before the first write


def test_a_second_run_finds_nothing_to_do(fx, capsys, tmp_path):
    fake = FakeQdrant()
    assert _apply(fx, fake, capsys, tmp_path)[0] == 0
    code, out, _ = _run(fx, fake, [], capsys, env={"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET})
    assert code == 0 and "0 point(s) to change" in out
    n = len(fake.writes())
    code, out, _ = _run(
        fx, fake, ["--expect", "0", "--backup", str(tmp_path / "b2.json"), "--apply"], capsys
    )
    assert code == 0 and len(fake.writes()) == n


def test_the_scroll_follows_the_pages(fx, capsys):
    pts = [_point(i, "C1", OLD["C1"]) for i in range(1, 251)]
    code, out, _ = _run(fx, FakeQdrant(pts), [], capsys)
    assert code == 0 and "250 point(s) to change" in out


def test_restore_puts_payload_and_vectors_back_exactly(fx, capsys, tmp_path):
    fake = FakeQdrant()
    before = json.loads(json.dumps(fake.points))
    assert _apply(fx, fake, capsys, tmp_path)[0] == 0
    assert fake.points != before
    bk = str(tmp_path / "bk.json")
    code, out, _ = _run(fx, fake, ["--restore", bk], capsys)
    assert code == 0 and "dry-run" in out and fake.points != before
    code, out, _ = _run(fx, fake, ["--restore", bk, "--apply", "--expect", "3"], capsys)
    assert code == 0 and "matches the backup exactly" in out and fake.points == before


def test_no_file_of_this_change_names_a_machine_path():
    here = Path(__file__).resolve().parent
    files = [FIXER_PATH, MAP_PATH, ADD_PATH, ROOT / "scripts/visa_oracle_keys.py", *here.glob("test_*alias*.py"),
             here / "test_visa_oracle_keys.py"]  # fmt: skip
    machine = ("/" + "Users" + "/", "/" + "home" + "/", "/" + "private" + "/", "/" + "tmp" + "/")
    assert len(files) >= 7
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert not [m for m in machine if m in text], f.name


def test_a_point_that_needs_a_cure_after_the_writes_fails_the_verify_even_when_the_count_matches(
    fx, capsys, tmp_path
):
    fake = FakeQdrant(extra_after_write=_point(9, "C1", OLD["C1"]))
    code, _, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 4 and "1 change(s) still pending" in err and "Restore with:" in err


def test_a_restore_the_database_does_not_keep_fails_the_read_back(fx, capsys, tmp_path):
    fake = FakeQdrant()
    assert _apply(fx, fake, capsys, tmp_path)[0] == 0
    fake.drop_write_of = fake.points[0]["id"]
    code, _, err = _run(
        fx, fake, ["--restore", str(tmp_path / "bk.json"), "--apply", "--expect", "3"], capsys
    )
    assert code == 4 and "RESTORE VERIFY FAILED" in err


def test_a_line_that_only_mentions_the_label_in_the_middle_is_not_a_footer(fx):
    text = (
        "# C1\n\nSee the Alternative names: line of the other card.\nAlternative names:no space\n"
    )
    assert fx.footer_spans(text) == []
    assert fx.plan_point({"id": "a", "payload": {"text": text, "metadata": {"code": "C1"}}}) is None


def test_a_code_the_old_map_names_and_the_new_one_does_not_is_refused(fx, monkeypatch):
    monkeypatch.setattr(
        fx.MAP, "VISA_ALIAS_MAP", {k: v for k, v in fx.MAP.VISA_ALIAS_MAP.items() if k != "C1"}
    )
    point = _point(1, "C1", OLD["C1"])
    with pytest.raises(fx.RefusedError, match="new map does not"):
        fx.plan_point(point)


# ---- round 2: vectors, the backup, the race, and the whole-point comparison ------------------------------------


def _ids(*ns: int) -> list[str]:
    return [f"00000000-0000-0000-0000-{n:012d}" for n in ns]


def _with_image(n: int = 1) -> dict:
    p = _point(n, "C1", OLD["C1"])
    p["vector"]["image"] = [0.5, 0.25]
    return p


def test_a_point_with_a_vector_besides_dense_and_bm25_is_refused_before_any_write_and_named(
    fx, capsys, tmp_path
):
    fake = FakeQdrant([_with_image(1), _point(2, "B1", OLD["B1"])])
    code, out, err = _apply(fx, fake, capsys, tmp_path, n=2)
    assert code == 3 and _ids(1)[0] in err and "image" in err
    assert fake.writes() == [] and not (tmp_path / "bk.json").exists()
    code, out, err = _run(fx, fake, [], capsys)  # the dry run says it too
    assert code == 3 and "image" in err


def test_an_unnamed_vector_is_refused_too(fx, capsys, tmp_path):
    p = _point(1, "C1", OLD["C1"])
    p["vector"] = [0.1, 0.2]
    code, _, err = _apply(fx, FakeQdrant([p]), capsys, tmp_path, n=1)
    assert code == 3 and "unnamed vector" in err


def test_the_point_that_is_built_keeps_every_vector_it_had(fx):
    old = _with_image(1)
    change = fx.Change("a", "C1", "x", "y", "new text", "n", old["payload"], old["vector"])
    built = fx.build_point(change, Embedder(), Embedder().sparse)
    assert built["vector"]["image"] == [0.5, 0.25] and set(built["vector"]) == {
        "dense",
        "bm25",
        "image",
    }


def test_a_backup_that_misses_a_planned_point_stops_the_run_before_the_first_write(
    fx, capsys, tmp_path
):
    fake = FakeQdrant()
    fake.hide_in_read = {1: {_ids(2)[0]}}
    code, _, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 3 and f"{_ids(2)[0]}: missing" in err
    assert fake.writes() == [] and not (tmp_path / "bk.json").exists()


@pytest.mark.parametrize(
    ("change", "part"),
    [
        (lambda p: p["payload"].update(text=p["payload"]["text"] + " edited"), "payload"),
        (lambda p: p["payload"]["metadata"].update(keep="other"), "payload"),
        (lambda p: p["vector"]["dense"].__setitem__(0, 9.0), "vector dense"),
        (lambda p: p["vector"]["bm25"].update(values=[9.0]), "vector bm25"),
    ],
)
def test_a_point_that_changed_between_the_plan_and_the_backup_stops_the_run_before_any_write(
    fx, capsys, tmp_path, change, part
):
    fake = FakeQdrant()
    fake.before_read = lambda f, n, ids: change(f.by_id(2)) if n == 1 else None
    code, _, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 3 and f"{_ids(2)[0]}: {part}" in err
    assert fake.writes() == [] and not (tmp_path / "bk.json").exists()


@pytest.mark.parametrize(
    ("extra", "said"),
    [(lambda f: _point(9, "C1", None), "not asked for"), (lambda f: f.by_id(1), "returned twice")],
)
def test_a_backup_read_that_returns_an_extra_or_a_repeated_point_stops_the_run_before_any_write(
    fx, capsys, tmp_path, extra, said
):
    fake = FakeQdrant()
    fake.add_in_read = {1: [extra(fake)]}
    code, _, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 3 and said in err and fake.writes() == [] and not (tmp_path / "bk.json").exists()


def test_a_point_that_changes_right_before_its_write_stops_the_run_and_says_what_was_written(
    fx, capsys, tmp_path
):
    fake = FakeQdrant()
    # read 1 is the backup, read 2 precedes the first write, read 3 the second
    fake.before_read = lambda f, n, ids: (
        f.by_id(2)["payload"].update(late="edit") if n == 3 else None
    )
    code, _, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 5 and f"before writing {_ids(2)[0]}" in err and "payload" in err
    assert f"already written: ['{_ids(1)[0]}']" in err and "Restore with:" in err
    assert len(fake.writes()) == 1 and fake.by_id(2)["payload"]["late"] == "edit"


def _lose_aliases(f, p):
    p["payload"].pop("aliases")


def _lose_bm25(f, p):
    p["vector"].pop("bm25")


def _lose_a_third_vector_that_was_never_there(f, p):
    p["vector"]["dense"] = [0.99] * 1536


def _drop_a_payload_field(f, p):
    p["payload"]["metadata"].pop("keep")


@pytest.mark.parametrize(
    "damage",
    [_lose_aliases, _lose_bm25, _lose_a_third_vector_that_was_never_there, _drop_a_payload_field],
)
def test_a_point_that_lost_a_part_after_the_write_fails_the_verify_with_no_verified_line(
    fx, capsys, tmp_path, damage
):
    fake = FakeQdrant()
    fake.after_write = lambda f, p: damage(f, p) if p["id"] == _ids(2)[0] else None
    code, out, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 4 and "VERIFY FAILED" in err and "Restore with:" in err and "verified" not in out
    assert _ids(2)[0] in err


def test_a_float_difference_below_the_tolerance_passes_and_one_above_it_fails(fx, capsys, tmp_path):
    def nudge(by):
        def hook(f, p):
            p["vector"]["dense"][0] += by
            p["vector"]["bm25"][
                "indices"
            ].reverse()  # Qdrant keeps sparse vectors sorted: order is not a change
            p["vector"]["bm25"]["values"].reverse()

        return hook

    fake = FakeQdrant()
    fake.after_write = nudge(fx.FLOAT_TOL / 100)
    assert _apply(fx, fake, capsys, tmp_path)[0] == 0
    fake = FakeQdrant()
    fake.after_write = nudge(fx.FLOAT_TOL * 100)
    (tmp_path / "second").mkdir()
    code, out, err = _apply(fx, fake, capsys, tmp_path / "second")
    assert code == 4 and "vector dense" in err and "verified" not in out


@pytest.mark.parametrize(
    "damage", [_lose_bm25, _lose_a_third_vector_that_was_never_there, _drop_a_payload_field]
)
def test_a_restore_that_leaves_a_wrong_vector_or_field_fails_with_no_matches_line(
    fx, capsys, tmp_path, damage
):
    fake = FakeQdrant()
    assert _apply(fx, fake, capsys, tmp_path)[0] == 0
    fake.after_write = lambda f, p: damage(f, p) if p["id"] == _ids(1)[0] else None
    code, out, err = _run(
        fx, fake, ["--restore", str(tmp_path / "bk.json"), "--apply", "--expect", "3"], capsys
    )
    assert code == 4 and "RESTORE VERIFY FAILED" in err and "matches" not in out
    assert _ids(1)[0] in err


def test_a_clean_apply_compares_everything_and_says_verified(fx, capsys, tmp_path):
    fake = FakeQdrant()
    before = copy.deepcopy(fake.points)
    code, out, _ = _apply(fx, fake, capsys, tmp_path)
    assert code == 0 and "verified: 3 point(s) written, payload and vectors re-read whole" in out
    assert fake.points != before


# ---- no value of a key leaves the tool ---------------------------------------------------------------------------


def _failing_client(status=500):
    def handler(request):
        return httpx.Response(status, json={"status": "error"}, request=request)

    return lambda u, k: httpx.Client(
        base_url=u, headers={"api-key": k}, transport=httpx.MockTransport(handler)
    )


@pytest.mark.parametrize("flag", ["--backup", "--restore"])
def test_a_path_that_holds_a_key_is_refused_before_anything_is_read(fx, capsys, tmp_path, flag):
    """The path is printed and becomes a file name: a key pasted into it would leave the tool both ways."""
    path = tmp_path / f"backup-{SECRET}.json"
    env = {"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET, "OPENAI_API_KEY": _made_up("openai")}

    def no_client(u, k):
        raise AssertionError("no client may be opened")

    code = fx.main([flag, str(path), "--apply", "--expect", "1"], client_factory=no_client, env=env)
    got = capsys.readouterr()
    assert code == 2 and "the path of the backup holds the value of a key" in got.err
    assert SECRET not in got.out + got.err
    assert list(tmp_path.iterdir()) == []


def test_an_http_error_is_printed_without_the_url_or_any_key(fx, capsys):
    env = {"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET}
    code = fx.main([], client_factory=_failing_client(), env=env)
    out, err = capsys.readouterr()
    assert code == 5 and "HTTPStatusError 500" in err
    assert URL not in out + err and SECRET not in out + err


def test_an_error_from_the_embedding_step_that_quotes_the_key_is_redacted(fx, capsys, tmp_path):
    def embed(text):
        raise RuntimeError(f"401 for key {OAI} at {URL}")

    fake = FakeQdrant()
    code, out, err = _run(
        fx,
        fake,
        ["--expect", "3", "--backup", str(tmp_path / "bk.json"), "--apply"],
        capsys,
        emb=_Raises(embed),
    )
    assert code == 5 and "RuntimeError" in err and OAI not in out + err and URL not in out + err
    assert fake.writes() == [] and not (tmp_path / "bk.json").exists()


class _Raises(Embedder):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def __call__(self, text):
        return self.fn(text)


def test_the_keys_come_from_the_shared_loader_and_a_dry_run_asks_for_the_two_qdrant_keys_only(
    fx, capsys, monkeypatch, tmp_path
):
    asked = []
    real = fx.keys.load_keys

    def spy(names, **kw):
        asked.append(list(names))
        return real(names, **kw)

    monkeypatch.setattr(fx.keys, "load_keys", spy)
    envfile = tmp_path / ".env"
    envfile.write_text(f"QDRANT_URL={URL}\nQDRANT_API_KEY={SECRET}\nOPENAI_API_KEY={OAI}\n")
    handler = FakeQdrant().handler

    def factory(u, k):
        return httpx.Client(
            base_url=u, headers={"api-key": k}, transport=httpx.MockTransport(handler)
        )

    assert fx.main([], client_factory=factory, env={}, env_path=envfile) == 0
    assert asked == [["QDRANT_URL", "QDRANT_API_KEY"]]
    assert not hasattr(fx, "_load_env")
    assert SECRET not in "".join(capsys.readouterr())


def test_a_missing_key_is_named_and_nothing_else_is_said(fx, capsys, tmp_path):
    envfile = tmp_path / ".env"
    other = _made_up("a-database-value")
    envfile.write_text(f"QDRANT_URL={URL}\nDATABASE_URL={other}\n")
    assert fx.main([], env={}, env_path=envfile) == 2
    err = capsys.readouterr().err
    assert "QDRANT_API_KEY" in err and other not in err and URL not in err


def test_after_a_whole_run_no_value_is_in_the_output_the_backup_or_the_restore_command(
    fx, capsys, tmp_path
):
    fake = FakeQdrant(fail_write_of=_ids(2)[0])
    code, out, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 5
    seen = out + err + (tmp_path / "bk.json").read_text()
    assert not [v for v in (SECRET, OAI, URL) if v in seen]


# ---- round 3: nothing typed or loaded is echoed; no key in a file; whole-vector rules; restore format ---------------

FIXED_ARGS_LINE = "REFUSED: arguments not valid, see --help\n"


@pytest.mark.parametrize(
    "argv",
    [
        ["--expect", SECRET],
        [f"--expect={OAI}"],
        ["--bogus", OAI],
        [f"--bogus={SECRET}"],
        ["--app", SECRET],  # an abbreviation of --apply is not accepted
        ["--exp", "3"],
        ["--backup"],
        [SECRET],
        ["--apply=" + OAI],
    ],
)
def test_an_argument_error_says_one_fixed_line_whatever_was_typed(fx, capsys, argv):
    with pytest.raises(SystemExit) as stop:
        fx.main(argv, env={"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET, "OPENAI_API_KEY": OAI})
    got = capsys.readouterr()
    assert stop.value.code == 2 and got.err == FIXED_ARGS_LINE and got.out == ""


def test_the_help_still_works_and_keeps_its_own_exit_code(fx, capsys):
    with pytest.raises(SystemExit) as stop:
        fx.main(["--help"], env={})
    assert stop.value.code == 0 and "--restore" in capsys.readouterr().out


def test_the_restore_command_and_every_line_name_no_path(fx, capsys, tmp_path):
    fake = FakeQdrant(fail_write_of=_ids(2)[0])
    code, out, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 5 and "--restore <the backup file> --expect 3 --apply" in err
    assert "bk.json" not in out + err and str(tmp_path) not in out + err


@pytest.mark.parametrize("flag", ["--restore", "--backup"])
def test_a_path_with_a_key_that_is_not_loaded_is_never_echoed_in_a_file_error(
    fx, capsys, tmp_path, flag
):
    argv = [flag, str(tmp_path / OAI / "none.json")] + (
        ["--apply", "--expect", "1"] if flag == "--restore" else []
    )
    code, out, err = _run(
        fx, FakeQdrant(), argv, capsys, env={"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET}
    )
    assert OAI not in out + err and str(tmp_path) not in out + err
    assert code in (0, 5) and ("FileNotFoundError" in err if flag == "--restore" else True)


def test_a_file_error_names_only_its_type(fx, capsys, tmp_path):
    (tmp_path / "dir.json").mkdir()
    code, out, err = _run(fx, FakeQdrant(), ["--restore", str(tmp_path / "dir.json")], capsys)
    assert code == 5 and err == "RESTORE STOPPED: IsADirectoryError\n"


class _Boom(Embedder):
    def __init__(self, exc):
        super().__init__()
        self.exc = exc

    def sparse(self, text):
        raise self.exc


@pytest.mark.parametrize(
    "exc", [ZeroDivisionError(OAI), KeyError(SECRET), httpx.ConnectError(f"{URL} {SECRET}")]
)
def test_an_exception_inside_the_vector_builders_names_only_its_type(fx, capsys, tmp_path, exc):
    emb = _Boom(exc)
    code, out, err = _apply(fx, FakeQdrant(), capsys, tmp_path, emb=emb)
    assert code == 5 and type(exc).__name__ in err
    assert not [v for v in (OAI, SECRET, URL) if v in out + err]


def test_an_http_status_error_says_its_number_and_nothing_of_its_text(fx, capsys):
    env = {"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET}
    assert fx.main([], client_factory=_failing_client(403), env=env) == 5
    assert capsys.readouterr().err == "STOPPED: HTTPStatusError 403\n"


class _Weird(BaseException):  # not an Exception: only a catch of BaseException stops it
    pass


def test_nothing_escapes_main_as_a_traceback_and_an_interrupt_keeps_its_code(fx, capsys):
    env = {"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET}

    def interrupted(u, k):
        raise KeyboardInterrupt

    def exploding(u, k):
        raise _Weird(SECRET)

    assert fx.main([], client_factory=interrupted, env=env) == 130
    assert fx.main([], client_factory=exploding, env=env) == 5
    got = capsys.readouterr()
    assert SECRET not in got.out + got.err and "Traceback" not in got.err


def test_what_the_points_hold_is_redacted_on_stdout_and_stderr_too(fx, capsys):
    foreign = _point(2, "X" + SECRET, "n")  # a code outside both maps: listed on stdout
    bad = _point(1, "C1", "whatever " + OAI)  # a footer the tool refuses: quoted on stderr
    code, out, err = _run(fx, FakeQdrant([foreign]), [], capsys)
    assert code == 0 and "left alone" in out and SECRET not in out and "code=(not shown)" in out
    code, out, err = _run(
        fx, FakeQdrant([bad]), ["--apply", "--expect", "0", "--backup", "x"], capsys
    )
    assert code == 3 and OAI not in out + err and "its text is not shown" in err


@pytest.mark.parametrize("where", ["code", "footer", "id", "two footers", "aliases"])
def test_a_dry_run_shows_no_served_value_that_is_not_an_id_or_a_visa_code(fx, capsys, where):
    """A dry run does not load the OpenAI key, so the redaction cannot know it: what is served is not printed."""
    point = _point(1, "C1", OLD["C1"])
    if where == "code":
        point = _point(1, OAI, "n")
    elif where == "footer":
        point["payload"]["text"] = _text("C1", OAI)
    elif where == "id":
        point["id"] = OAI
    elif where == "two footers":
        point = _point(1, OAI, "n")
        point["payload"]["text"] += f"\n{_footer('n')}\n"
    else:
        point["payload"]["aliases"] = OAI
    only_qdrant = {"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET}
    code, out, err = _run(fx, FakeQdrant([point]), [], capsys, env=only_qdrant)
    assert code in (0, 3) and OAI not in out + err


def test_a_backup_whose_id_has_not_the_form_of_an_id_is_refused_unread(fx, capsys, tmp_path):
    saved = _point(1, "C1", OLD["C1"])
    path = tmp_path / "bk.json"
    point = {"id": OAI, "payload": saved["payload"], "vector": saved["vector"]}
    path.write_text(fx.backup_text([point]), encoding="utf-8")
    fake = FakeQdrant([saved])
    code, out, err = _run(fx, fake, ["--restore", str(path)], capsys)
    assert code == 3 and OAI not in out + err and "not one this tool wrote" in err
    assert fake.writes() == []


@pytest.mark.parametrize("held", [OAI, SECRET, URL, "ключ-" + OAI])
def test_a_point_that_holds_a_loaded_key_refuses_the_run_and_no_file_is_made(
    fx, capsys, tmp_path, held
):
    fake = FakeQdrant()
    fake.by_code("B1")["payload"]["metadata"]["note"] = f'see "{held}" here'
    env = {
        "QDRANT_URL": URL,
        "QDRANT_API_KEY": SECRET,
        "OPENAI_API_KEY": OAI if held != "ключ-" + OAI else "ключ-" + OAI,
    }
    code, out, err = _run(
        fx,
        fake,
        ["--expect", "3", "--backup", str(tmp_path / "bk.json"), "--apply"],
        capsys,
        env=env,
    )
    assert code == 3 and "no backup written" in err and fake.writes() == []
    assert not (tmp_path / "bk.json").exists() and not [
        v for v in (OAI, SECRET, URL) if v in out + err
    ]


# rule D: vectors are equal only when they are the same size, the same indices, and values within the tolerance


def _sparse(indices, values):
    return {"dense": [0.1, 0.2], "bm25": {"indices": indices, "values": values}}


@pytest.mark.parametrize(
    ("got", "part"),
    [
        (_sparse([7, 9], [0.5, 0.5, 0.1]), "vector bm25"),  # one extra value
        (_sparse([7, 9, 11], [0.5, 0.5]), "vector bm25"),  # one extra index
        (_sparse([7, 9, 11], [0.5, 0.5, 0.1]), "vector bm25"),  # one more of both
        (_sparse([7, 10], [0.5, 0.5]), "vector bm25"),  # one index changed, alone
        (_sparse([7, 9], [0.5, 0.6]), "vector bm25"),  # one value changed, alone
        (_sparse([7, 7], [0.5, 0.5]), "vector bm25"),  # an index twice
        (_sparse([7.0, 9], [0.5, 0.5]), "vector bm25"),  # an index that is not a whole number
        (
            {"dense": [0.1], "bm25": {"indices": [7, 9], "values": [0.5, 0.5]}},
            "vector dense",
        ),  # shorter dense
        (
            {"dense": [0.1, 0.2, 0.3], "bm25": {"indices": [7, 9], "values": [0.5, 0.5]}},
            "vector dense",
        ),
    ],
)
def test_a_vector_that_differs_in_size_index_or_value_is_a_difference(fx, got, part):
    want = {"id": "a", "payload": {}, "vector": _sparse([7, 9], [0.5, 0.5])}
    assert fx.point_diff(want, {"id": "a", "payload": {}, "vector": got}) == [part]


def test_the_same_vectors_in_another_order_or_within_the_tolerance_are_equal(fx):
    want = {"id": "a", "payload": {}, "vector": _sparse([7, 9], [0.5, 0.5])}
    got = {"id": "a", "payload": {}, "vector": _sparse([9, 7], [0.5, 0.5 + fx.FLOAT_TOL / 10])}
    assert fx.point_diff(want, got) == []


def test_a_malformed_vector_equals_nothing_not_even_itself(fx):
    bad = {"id": "a", "payload": {}, "vector": _sparse([7, 7], [0.5, 0.5])}
    assert fx.point_diff(bad, copy.deepcopy(bad)) == ["vector bm25"]


def test_no_zip_of_the_tool_is_loose():
    src = FIXER_PATH.read_text(encoding="utf-8")
    assert "strict=False" not in src and src.count("zip(") == src.count("strict=True")


def test_an_extra_sparse_value_after_the_write_fails_the_verify(fx, capsys, tmp_path):
    fake = FakeQdrant()
    fake.after_write = lambda f, p: (
        p["vector"]["bm25"]["values"].append(0.1) if p["id"] == _ids(2)[0] else None
    )
    code, out, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 4 and "verified" not in out and f"{_ids(2)[0]}: vector bm25" in err


# rule E: only a backup this tool wrote is restored, and it is judged before any request


def _backup_of(fx, fake, capsys, tmp_path):
    assert _apply(fx, fake, capsys, tmp_path)[0] == 0
    return json.loads((tmp_path / "bk.json").read_text())


def _edited(doc, how):
    doc = copy.deepcopy(doc)
    how(doc)
    return doc


BAD_BACKUPS = {
    "another collection": lambda d: d.update(collection="visa_other"),
    "no collection": lambda d: d.pop("collection"),
    "an extra top key": lambda d: d.update(extra=1),
    "points not a list": lambda d: d.update(points={"a": 1}),
    "no points": lambda d: d.update(points=[]),
    "a point without a vector": lambda d: d["points"][0].pop("vector"),
    "a point with an extra field": lambda d: d["points"][0].update(extra=1),
    "a vector named image": lambda d: d["points"][0]["vector"].update(image=[1.0]),
    "an unnamed vector": lambda d: d["points"][0].update(vector=[0.1]),
    "a payload that is a list": lambda d: d["points"][0].update(payload=[]),
    "an id twice": lambda d: d["points"][1].update(id=d["points"][0]["id"]),
    "an id that is a number": lambda d: d["points"][0].update(id=7),
    "a text that is a number": lambda d: d["points"][0]["payload"].update(text=7),
    "no text": lambda d: d["points"][0]["payload"].pop("text"),
    "a dense of 3 numbers": lambda d: d["points"][0]["vector"].update(dense=[0.1, 0.2, 0.3]),
    "a dense with a string": lambda d: d["points"][0]["vector"]["dense"].__setitem__(0, "x"),
    "a dense with a true": lambda d: d["points"][0]["vector"]["dense"].__setitem__(0, True),
    "a sparse with a value that is text": lambda d: d["points"][0]["vector"]["bm25"].update(
        indices=[1], values=["x"]
    ),
    "no dense": lambda d: d["points"][0]["vector"].pop("dense"),
    "a sparse with an extra key": lambda d: d["points"][0]["vector"]["bm25"].update(extra=[1]),
    "a sparse with one value less": lambda d: d["points"][0]["vector"]["bm25"].update(values=[]),
    "a sparse with an index twice": lambda d: d["points"][0]["vector"]["bm25"].update(
        indices=[1, 1], values=[0.5, 0.5]
    ),
    "an id in capital letters": lambda d: d["points"][0].update(
        id=d["points"][0]["id"].replace("0", "A")
    ),
}


@pytest.mark.parametrize("resealed", [False, True])
@pytest.mark.parametrize("what", sorted(BAD_BACKUPS))
def test_a_backup_of_another_shape_is_refused_before_any_read_or_write(
    fx, capsys, tmp_path, what, resealed
):
    # resealed: the sha256 is the right one for the edited points, so only the check of the shape can refuse
    doc = _edited(_backup_of(fx, FakeQdrant(), capsys, tmp_path), BAD_BACKUPS[what])
    if resealed:
        doc["sha256"] = fx.seal(doc["points"])
    bad = tmp_path / "edited.json"
    bad.write_text(json.dumps(doc))
    fake = FakeQdrant()
    code, out, err = _run(fx, fake, ["--restore", str(bad), "--apply", "--expect", "3"], capsys)
    assert code == 3 and "the backup is not one this tool wrote" in err
    assert fake.log == [] and out == ""


@pytest.mark.parametrize("raw", [b"not json", b"[]", b'"x"', b"\xff\xfe", b"{"])
def test_a_file_that_is_not_a_json_backup_is_refused_before_any_request(fx, capsys, tmp_path, raw):
    bad = tmp_path / "junk.json"
    bad.write_bytes(raw)
    fake = FakeQdrant()
    code, out, err = _run(fx, fake, ["--restore", str(bad), "--apply", "--expect", "3"], capsys)
    assert code == 3 and fake.log == []


def _resealed(fx, doc):
    """A hand edit that also recomputes the seal: what is left to refuse it is the shape of the points."""
    doc = copy.deepcopy(doc)
    if isinstance(doc.get("points"), list):
        doc["sha256"] = fx.seal(doc["points"])
    return doc


@pytest.mark.parametrize("what", sorted(BAD_BACKUPS))
def test_a_backup_of_another_shape_is_refused_even_when_its_seal_is_recomputed(
    fx, capsys, tmp_path, what
):
    doc = _backup_of(fx, FakeQdrant(), capsys, tmp_path)
    bad = tmp_path / "resealed.json"
    bad.write_text(json.dumps(_resealed(fx, _edited(doc, BAD_BACKUPS[what]))))
    fake = FakeQdrant()
    code, out, err = _run(fx, fake, ["--restore", str(bad), "--apply", "--expect", "3"], capsys)
    assert code == 3 and fake.log == [], what


SEAL_EDITS = {
    "the text": lambda d: d["points"][0]["payload"].update(
        text=d["points"][0]["payload"]["text"] + " "
    ),
    "an extra payload key": lambda d: d["points"][0]["payload"].update(extra=1),
    "a payload key that held a number": lambda d: d["points"][0]["payload"]["metadata"].update(
        keep=1
    ),
    "one dense value": lambda d: d["points"][0]["vector"]["dense"].__setitem__(5, 0.5),
    "the sparse values": lambda d: d["points"][0]["vector"]["bm25"].update(values=[0.9]),
    "an empty payload": lambda d: d["points"][0].update(payload={}),
    "an empty vector": lambda d: d["points"][0].update(vector={}),
    "an id changed to another card": lambda d: d["points"][0].update(id=d["points"][1]["id"]),
    "a point dropped": lambda d: d["points"].pop(),
    "two points swapped": lambda d: d["points"].reverse(),
    "the seal itself": lambda d: d.update(sha256="0" * 64),
    "no seal": lambda d: d.pop("sha256"),
}


@pytest.mark.parametrize("what", sorted(SEAL_EDITS))
def test_every_edit_of_a_backup_by_hand_is_refused_with_no_request(fx, capsys, tmp_path, what):
    doc = _backup_of(fx, FakeQdrant(), capsys, tmp_path)
    bad = tmp_path / "hand.json"
    bad.write_text(json.dumps(_edited(doc, SEAL_EDITS[what])))
    fake = FakeQdrant()
    for extra in ([], ["--apply", "--expect", "3"]):
        code, out, err = _run(fx, fake, ["--restore", str(bad), *extra], capsys)
        assert code == 3 and fake.log == [] and "edited" in err, what


def test_a_backup_nobody_touched_is_restored_and_its_dry_run_lists_the_points_and_the_count(
    fx, capsys, tmp_path
):
    fake = FakeQdrant()
    before = copy.deepcopy(fake.points)
    assert _apply(fx, fake, capsys, tmp_path)[0] == 0
    code, out, err = _run(fx, fake, ["--restore", str(tmp_path / "bk.json")], capsys)
    assert code == 0 and _ids(1)[0] in out and "3 point(s) would be restored" in out
    assert fake.points != before and len(fake.writes()) == 3  # a dry run wrote nothing more
    code, out, err = _run(
        fx, fake, ["--restore", str(tmp_path / "bk.json"), "--apply", "--expect", "3"], capsys
    )
    assert code == 0 and fake.points == before


def test_restore_with_apply_wants_an_expect_equal_to_the_points_of_the_backup(fx, capsys, tmp_path):
    fake = FakeQdrant()
    assert _apply(fx, fake, capsys, tmp_path)[0] == 0
    log, bk = len(fake.log), str(tmp_path / "bk.json")
    code, out, err = _run(fx, fake, ["--restore", bk, "--apply"], capsys)
    assert code == 2 and "--expect" in err and len(fake.log) == log
    for n in ("0", "2", "4"):
        code, out, err = _run(fx, fake, ["--restore", bk, "--apply", "--expect", n], capsys)
        assert code == 3 and "the backup holds 3 point(s)" in err and len(fake.log) == log
    assert _run(fx, fake, ["--restore", bk, "--apply", "--expect", "3"], capsys)[0] == 0


def test_the_undo_command_the_tool_prints_runs_as_it_is_and_undoes_the_write(fx, capsys, tmp_path):
    fake = FakeQdrant(fail_write_of=_ids(3)[0])
    before = json.loads(json.dumps(fake.points))
    code, _, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 5 and len(fake.writes()) == 3 and fake.points != before
    fake.fail_write_of = None
    printed = err.split("Restore with: ")[1].splitlines()[0]
    assert printed.startswith("python3 scripts/fix_visa_oracle_alias_footers.py ")
    argv = printed.replace("<the backup file>", str(tmp_path / "bk.json")).split()[2:]
    assert _run(fx, fake, argv, capsys)[0] == 0 and fake.points == before


def test_the_undo_example_of_the_docstring_carries_the_count(fx):
    undo = next(b for b in fx.__doc__.split("    python3 scripts/")[1:] if "--restore" in b)
    assert "--expect N --apply" in undo


def test_a_read_error_before_a_write_puts_no_point_in_doubt(fx, capsys, tmp_path):
    fake = FakeQdrant()

    def broken(f, n, ids):
        if n == 3:  # read 1 is the backup, read 2 precedes the first write, read 3 the second
            raise RuntimeError("no answer")

    fake.before_read = broken
    code, _, err = _apply(fx, fake, capsys, tmp_path)
    assert code == 5 and len(fake.writes()) == 1
    assert f"already written: ['{_ids(1)[0]}']; in doubt: none" in err


@pytest.mark.parametrize("restore", [False, True])
def test_a_check_that_cannot_be_read_names_the_points_written(fx, capsys, tmp_path, restore):
    fake = FakeQdrant()
    ids = _ids(1, 2, 3)
    reads = {"n": 0}
    if restore:
        assert _apply(fx, fake, capsys, tmp_path)[0] == 0

    def broken(f, n, asked):
        reads["n"] += 1
        # apply: the backup, one before each of the three writes, then the check; restore: the ids held, then the check
        if reads["n"] == (2 if restore else 5):
            raise RuntimeError("no answer")

    fake.before_read = broken
    if restore:
        argv = ["--restore", str(tmp_path / "bk.json"), "--apply", "--expect", "3"]
        code, out, err = _run(fx, fake, argv, capsys)
    else:
        code, out, err = _apply(fx, fake, capsys, tmp_path)
    said = "restored, not checked" if restore else "written, not checked"
    assert code == 4 and said in err and all(i in err for i in ids)
    assert "verified" not in out and "matches" not in out


def test_apply_without_expect_or_without_backup_is_refused_but_a_restore_needs_no_backup(
    fx, capsys
):
    assert _run(fx, FakeQdrant(), ["--apply", "--backup", "x"], capsys)[0] == 2
    assert _run(fx, FakeQdrant(), ["--apply", "--expect", "3"], capsys)[0] == 2


def test_a_restore_that_stops_midway_names_the_points_restored_and_the_one_in_doubt(
    fx, capsys, tmp_path
):
    fake = FakeQdrant()
    assert _apply(fx, fake, capsys, tmp_path)[0] == 0
    fake.fail_write_of = _ids(2)[0]
    code, out, err = _run(
        fx, fake, ["--restore", str(tmp_path / "bk.json"), "--apply", "--expect", "3"], capsys
    )
    assert (
        code == 5
        and f"already restored: ['{_ids(1)[0]}']" in err
        and f"in doubt: {_ids(2)[0]}" in err
    )


def test_an_apply_that_stops_midway_names_the_points_written_and_the_one_in_doubt(
    fx, capsys, tmp_path
):
    fake = FakeQdrant(fail_write_of=_ids(2)[0])
    code, out, err = _apply(fx, fake, capsys, tmp_path)
    assert (
        code == 5
        and f"already written: ['{_ids(1)[0]}']" in err
        and f"in doubt: {_ids(2)[0]}" in err
    )


def test_a_resealed_backup_that_names_a_point_the_collection_does_not_hold_restores_nothing(
    fx, capsys, tmp_path
):
    fake = FakeQdrant()
    doc = _backup_of(fx, fake, capsys, tmp_path)
    doc["points"][1]["id"] = "00000000-0000-0000-0000-0000000000ff"
    edited = tmp_path / "hand.json"
    edited.write_text(json.dumps(_resealed(fx, doc)))
    writes = len(fake.writes())
    for extra in ([], ["--apply", "--expect", "3"]):
        code, out, err = _run(fx, fake, ["--restore", str(edited), *extra], capsys)
        assert code == 3 and "0000000000ff" in err and len(fake.writes()) == writes


# ---- round 3b: the scroll, the canonical payload, the tolerance, the upsert, and the survivors ------------------------


def _scroller(pages):
    """A client whose scroll answers the given (points, next_offset) pages in turn, then repeats the last."""
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        points, nxt = pages[min(len(calls), len(pages)) - 1]
        return httpx.Response(200, json={"result": {"points": points, "next_page_offset": nxt}})

    return httpx.Client(base_url=URL, transport=httpx.MockTransport(handler)), calls


def test_a_scroll_that_comes_back_to_an_offset_it_has_seen_is_refused(fx):
    client, calls = _scroller(
        [
            ([_point(1, "C2", None)], "a"),
            ([_point(2, "C2", None)], "b"),
            ([_point(3, "C2", None)], "a"),
        ]
    )
    with pytest.raises(fx.RefusedError, match="offset it had seen"):
        fx.scroll_all(client)
    assert len(calls) == 3


def test_a_scroll_with_more_pages_than_the_limit_is_refused(fx, monkeypatch):
    monkeypatch.setattr(fx, "MAX_PAGES", 5)
    pages = [([_point(i, "C2", None)], f"o{i}") for i in range(1, 50)]
    client, calls = _scroller(pages)
    with pytest.raises(fx.RefusedError, match="more than 5 pages"):
        fx.scroll_all(client)
    assert len(calls) == 5


def test_a_point_id_returned_twice_by_the_scroll_is_refused_and_not_counted_twice(fx, capsys):
    client, _ = _scroller(
        [([_point(1, "C1", OLD["C1"])], "a"), ([_point(1, "C1", OLD["C1"])], None)]
    )
    with pytest.raises(fx.RefusedError, match="point twice"):
        fx.scroll_all(client)
    fake = FakeQdrant([_point(1, "C1", OLD["C1"])])
    real = fake.handler

    def twice(request):
        r = real(request)
        if request.url.path.endswith("/scroll"):
            body = r.json()
            body["result"]["points"] *= 2
            return httpx.Response(200, json=body)
        return r

    fake.handler = twice
    code, out, err = _run(fx, fake, [], capsys)
    assert code == 3 and "REFUSED: the scroll returned a point twice" in err


def test_the_payloads_are_equal_only_as_canonical_json(fx):
    def diff(a, b):
        return fx.point_diff({"payload": a, "vector": {}}, {"payload": b, "vector": {}})

    assert diff({"n": 1}, {"n": 1.0}) == ["payload"] and diff({"n": 1}, {"n": True}) == ["payload"]
    assert diff({"n": 0}, {"n": False}) == ["payload"] and diff({"n": 1.0}, {"n": True}) == [
        "payload"
    ]
    assert diff({"a": 1, "b": [1, 2]}, {"b": [1, 2], "a": 1}) == []  # key order is not a difference
    assert diff({"a": [1, 2]}, {"a": [2, 1]}) == ["payload"] and diff({"a": "é"}, {"a": "e"}) == [
        "payload"
    ]


@pytest.mark.parametrize(
    "vec", [{"indices": [1], "values": [0.5], "x": 1}, {"indices": [1]}, {"values": [0.5]}, {}]
)
def test_a_sparse_vector_has_exactly_the_keys_indices_and_values(fx, vec):
    ok = {"dense": [0.1], "bm25": {"indices": [1], "values": [0.5]}}
    other = {"dense": [0.1], "bm25": vec}
    assert fx.point_diff({"payload": {}, "vector": ok}, {"payload": {}, "vector": other}) == [
        "vector bm25"
    ]
    assert fx.point_diff({"payload": {}, "vector": other}, {"payload": {}, "vector": other}) == [
        "vector bm25"
    ]


def test_the_tolerance_is_pinned_from_both_sides(fx):
    assert fx.FLOAT_TOL == 1e-4

    def diff(delta):
        want = {"payload": {}, "vector": {"dense": [0.5, 0.25]}}
        got = {"payload": {}, "vector": {"dense": [0.5 + delta, 0.25]}}
        return fx.point_diff(want, got)

    assert diff(0.9e-4) == [] and diff(-0.9e-4) == []
    assert diff(1.1e-4) == ["vector dense"] and diff(-1.1e-4) == ["vector dense"]


def test_every_write_waits_for_the_database(fx, capsys, tmp_path):
    fake = FakeQdrant()
    assert _apply(fx, fake, capsys, tmp_path)[0] == 0
    puts = [q for m, q in fake.queries if m == "PUT"]
    assert len(puts) == 3 and all(q == "wait=true" for q in puts)


def test_the_httpx_logger_is_kept_quiet_so_that_no_url_is_logged(fx, capsys):
    logging.getLogger("httpx").setLevel(logging.DEBUG)
    _run(fx, FakeQdrant(), [], capsys)
    assert logging.getLogger("httpx").level == logging.WARNING


def test_the_code_is_read_from_a_flat_payload_too_and_a_capital_letter_id_is_refused(fx):
    flat = {"id": _ids(1)[0], "payload": {"text": _text("C1", OLD["C1"]), "code": "C1"}}
    assert fx.plan_point(flat).code == "C1"
    assert fx._code_of({"code": "B1"}) == "B1" and fx._code_of({"metadata": {"code": "C2"}}) == "C2"
    upper = _point(1, "C1", OLD["C1"])
    upper["id"] = upper["id"].replace("0", "A")
    with pytest.raises(fx.RefusedError, match="has not the form"):
        fx.plan([upper])
    assert fx.shown("0000000a-0000-0000-0000-00000000000f", fx.ID_FORM) != "(not shown)"
    assert fx.shown("0000000A-0000-0000-0000-00000000000F", fx.ID_FORM) == "(not shown)"


def test_a_difference_message_prints_an_id_only_in_the_form_of_an_id(fx):
    got = [
        {"id": "Not-An-Id " + SECRET, "payload": {}, "vector": {}},
        {"id": _ids(1)[0], "payload": {"x": 1}, "vector": {}},
    ]
    bad = fx.compare([{"id": _ids(1)[0], "payload": {}, "vector": {}}], got)
    assert f"{_ids(1)[0]}: payload" in bad and "(not shown): not asked for" in bad
    assert not [m for m in bad if SECRET in m]
    bad = fx.compare([{"id": "Odd id", "payload": {}, "vector": {}}], [])
    assert bad == ["(not shown): missing"]


def test_a_backup_with_an_empty_list_of_points_is_refused_even_with_its_seal(fx, capsys, tmp_path):
    doc = _backup_of(fx, FakeQdrant(), capsys, tmp_path)
    doc["points"] = []
    doc["sha256"] = fx.seal([])
    bad = tmp_path / "empty.json"
    bad.write_text(json.dumps(doc))
    fake = FakeQdrant()
    code, out, err = _run(fx, fake, ["--restore", str(bad), "--apply", "--expect", "0"], capsys)
    assert code == 3 and fake.log == []
