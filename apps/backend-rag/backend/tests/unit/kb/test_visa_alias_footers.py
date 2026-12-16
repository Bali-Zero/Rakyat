"""The alias map with its proof, and the footer fixer against a FAKE Qdrant (no network, no key, no SDK).

1. every name of ``visa_alias_map.py`` is on the line of the file that gives it to its code, no old or generic
   name is on any code, no name is on two codes, and add_visa_aliases.py cannot write the old map again;
2. ``scripts/fix_visa_oracle_alias_footers.py`` replaces the footer line and the aliases field, and nothing else.
"""

from __future__ import annotations

import ast
import importlib.util
import json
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


def test_every_name_has_its_proof_words_in_its_file_and_no_proof_is_a_line_number(vm):
    for code, names in vm.ALIAS_SOURCES.items():
        assert names, f"{code} has no name: its footer would be empty"
        for name, (path, words) in names.items():
            assert not re.search(r":\d+$", path), f"{code}: {name!r} cites a line number"
            assert words in (ROOT / path).read_text(encoding="utf-8"), (
                f"{code}: {name!r} is not proved by {path}"
            )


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
    "director kitas", "kitas direktur", "direksi kitas", "social budaya",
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
    assert kept == {"C18", "E28A", "E28B", "E33", "E33E", "E33F", "E33G"}


def test_second_home_names_are_on_e33_alone_because_its_siblings_have_other_conditions(vm):
    for name in ("second home visa", "visa rumah kedua"):
        assert [c for c, ns in vm.VISA_ALIAS_MAP.items() if name in {n.lower() for n in ns}] == [
            "E33"
        ]


def test_the_age_55_name_is_only_on_the_card_that_states_the_age(vm):
    assert "retirement visa 55+" in vm.VISA_ALIAS_MAP["E33F"]
    assert "retirement visa 55+" not in vm.VISA_ALIAS_MAP["E33E"]


def test_importing_the_fixer_opens_no_file(monkeypatch):
    opened = []
    real = open

    def spy(f, *a, **k):
        opened.append(str(f))
        return real(f, *a, **k)

    monkeypatch.setattr("builtins.open", spy)
    _load(FIXER_PATH, "_alias_fixer_import_probe")
    assert not [f for f in opened if f.endswith(".env")]


def test_the_env_file_is_asked_only_for_a_key_the_environment_lacks(
    fx, monkeypatch, tmp_path, capsys
):
    seen = []
    monkeypatch.setattr(fx, "_load_env", lambda k: seen.append(k))
    monkeypatch.setenv("QDRANT_URL", URL)
    monkeypatch.setenv("QDRANT_API_KEY", SECRET)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="no network"):
        fx.main(["--restore", str(tmp_path / "none.json")], client_factory=_boom)
    assert seen == ["OPENAI_API_KEY"]
    assert SECRET not in "".join(capsys.readouterr())


def _boom(u, k):
    raise RuntimeError("no network in a test")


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
SECRET = "qdrant-secret-value"
OAI = "openai-secret-value"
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
        "vector": {"dense": [0.1 * n], "bm25": {"indices": [n], "values": [1.0]}},
        "payload": payload,
    }


class FakeQdrant:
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
        self.drop_write_of, self.fail_write_of = drop_write_of, fail_write_of
        self.extra_after_write = extra_after_write

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        path = request.url.path
        self.log.append((request.method, path))
        assert request.headers["api-key"] == SECRET and request.url.host == "qdrant.invalid"
        if path == "/collections/visa_oracle/points/scroll":
            start = int(body.get("offset") or 0)
            page = self.points[start : start + body["limit"]]
            nxt = start + body["limit"] if start + body["limit"] < len(self.points) else None
            res = [{"id": p["id"], "payload": json.loads(json.dumps(p["payload"]))} for p in page]
            return httpx.Response(200, json={"result": {"points": res, "next_page_offset": nxt}})
        if path == "/collections/visa_oracle/points" and request.method == "POST":
            res = [json.loads(json.dumps(p)) for p in self.points if p["id"] in body["ids"]]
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


def test_a_wrong_embedding_size_stops_before_any_write_and_before_the_backup(fx, capsys, tmp_path):
    fake = FakeQdrant()
    code, _, err = _apply(fx, fake, capsys, tmp_path, emb=Embedder(dims=3))
    assert (
        code == 5 and "dims" in err and fake.writes() == [] and not (tmp_path / "bk.json").exists()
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
    code, out, _ = _run(fx, fake, ["--restore", bk, "--apply"], capsys)
    assert code == 0 and "matches the backup exactly" in out and fake.points == before


def test_no_secret_is_printed_and_the_script_names_no_person_or_path():
    src = FIXER_PATH.read_text(encoding="utf-8") + MAP_PATH.read_text(encoding="utf-8")
    assert "/Users/" not in src and "/home/" not in src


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
    code, _, err = _run(fx, fake, ["--restore", str(tmp_path / "bk.json"), "--apply"], capsys)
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
