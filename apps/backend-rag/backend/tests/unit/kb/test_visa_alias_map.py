"""The map of the alternative names, and the script that writes it.

No old, false or generic name is on any code; a name is on two codes only when it is true for both (rule B, the
DOUBLES of ``visa_alias_map.py``, pinned below); and add_visa_aliases.py cannot write the old map again. The proof
of each name, and the codes that keep their line word for word, are in test_visa_alias_map_proofs.py.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
from pathlib import Path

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


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def vm():
    return _load(MAP_PATH, "_alias_map_under_test")


# ---- the map ----------------------------------------------------------------------------------------------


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


def test_the_names_on_more_than_one_code_are_exactly_the_deliberate_doubles(vm):
    seen: dict[str, list[str]] = {}
    for code, names in vm.VISA_ALIAS_MAP.items():
        for n in names:
            seen.setdefault(n.lower(), []).append(code)
    assert {n: tuple(c) for n, c in seen.items() if len(c) > 1} == {
        n.lower(): c for n, c in vm.DOUBLES.items()
    }
    for base, generic in {
        "E33": ("second home visa", "visa rumah kedua"),
        "E28A": ("investor visa", "investor kitas", "kitas investor"),
    }.items():  # the generic name of a family stays on its base card alone (the exception of rule B)
        assert [seen[name] for name in generic] == [[base]] * len(generic)
    assert vm.DOUBLES == {
        "tourist visa": ("B1", "C1"),
        "tourism visa": ("B1", "C1"),
        "visa wisata": ("B1", "C1"),
        "retirement visa": ("E33E", "E33F"),
        "visa pensiun": ("E33E", "E33F"),
        "retirement KITAS": ("E33E", "E33F"),
        "visa lansia": ("E33E", "E33F"),
    }


def test_no_name_carries_the_minimum_age_our_own_law_card_calls_a_conflict(vm):
    for code, names in vm.VISA_ALIAS_MAP.items():
        assert not [n for n in names if re.search(r"\b55\b|\b60\b|\+", n)], code
    e33f_card = (ROOT / vm.ALIAS_SOURCES["E33F"]["visa lansia"][0]).read_text(encoding="utf-8")
    assert (
        "55-vs-60 conflict inside the law" in e33f_card
    )  # the reason, still in the card that gives it


def test_the_alias_script_takes_the_map_from_the_module_and_writes_no_map_of_its_own():
    source = ADD_PATH.read_text(encoding="utf-8")
    assert "from visa_alias_map import" in source
    assert "B211" not in source
    tree = ast.parse(source)
    written = {
        t.id
        for n in ast.walk(tree)
        if isinstance(n, (ast.Assign, ast.AnnAssign))
        for t in (n.targets if isinstance(n, ast.Assign) else [n.target])
        if isinstance(t, ast.Name)
    }
    assert not written & {"VISA_ALIAS_MAP", "ALIAS_SUFFIX_PREFIX", "FOOTER_LABEL"}
    keys = {
        k.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Dict)
        for k in n.keys
        if isinstance(k, ast.Constant)
    }
    assert not keys & {"B1", "C1", "E23", "E33"}  # no second map under another name
    assert '"E32A"' not in source  # the spouse names must not come back (test_stay_points_fixer)


def _alias_script_functions() -> dict:
    """The helpers of add_visa_aliases.py, taken out of its source (the module opens .env at import)."""
    tree = ast.parse(ADD_PATH.read_text(encoding="utf-8"))
    wanted = {"_extract_text", "_is_already_enriched", "_build_alias_text"}
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
    vm = _load(MAP_PATH, "_alias_map_for_the_script")
    ns: dict = {
        "Any": object,
        "FOOTER_LABEL": vm.FOOTER_LABEL,
        "ALIAS_SUFFIX_PREFIX": vm.ALIAS_SUFFIX_PREFIX,
    }
    exec(compile(ast.Module(body=funcs, type_ignores=[]), "add_visa_aliases", "exec"), ns)  # noqa: S102
    return ns


def test_the_alias_script_skips_a_point_that_has_a_footer_but_no_aliases_field():
    ns = _alias_script_functions()
    assert ns["_is_already_enriched"]({"text": "x\n\nAlternative names: a, b\n\n## More\n"})
    assert ns["_is_already_enriched"]({"text": "x", "aliases": "a"})
    assert ns["_is_already_enriched"]({"content": "x\n\nAlternative names: a, b"})
    assert not ns["_is_already_enriched"]({"text": "x\n\nplain"})


def test_what_the_alias_script_appends_is_the_one_line_of_the_map(vm):
    assert vm.FOOTER_LABEL == "Alternative names: "
    assert vm.footer_line(["a", "b"]) == "Alternative names: a, b"
    ns = _alias_script_functions()
    for code, names in vm.VISA_ALIAS_MAP.items():
        text = ns["_build_alias_text"](f"# {code}", names)
        assert text == f"# {code}\n\n" + vm.footer_line(names), code
        assert ns["_is_already_enriched"]({"text": text}), "a second run would add a second line"
