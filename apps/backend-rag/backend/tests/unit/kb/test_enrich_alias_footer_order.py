"""The stay-rules rebuild keeps the "Alternative names" footer exactly once, the old line and the corrected one.

``enrich_visa_oracle_stay_rules.build_full_enriched_text`` used to cut everything after "## Procedural Notes" up to
the next heading or "---", and a footer that came after the notes was inside that cut: it was dropped. The footer is
now a block of its own that ends the block before it. Checked on the five codes that have both, in three layouts,
twice in a row, and on the validator of ``fix_visa_oracle_stay_points.py``.
"""

from __future__ import annotations

import importlib.util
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


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def tools():
    mp = pytest.MonkeyPatch()
    mp.setenv("QDRANT_API_KEY", "x")  # so that importing the enrich script reads no .env
    mp.setenv("OPENAI_API_KEY", "x")
    try:
        enrich = _load(ROOT / "scripts/enrich_visa_oracle_stay_rules.py", "_enrich_order_probe")
        vm = _load(ROOT / "apps/backend-rag/scripts/visa_alias_map.py", "_alias_map_order_probe")
    finally:
        mp.undo()
    return enrich, vm


CODES = ("D12", "E33", "E33E", "E33F", "E33G")
LABEL = "Alternative names: "
# the lines the live cards of these codes carry today (the whole old map is in test_visa_alias_map_proofs.py)
OLD_FOOTERS = {
    "D12": LABEL + "multiple entry visa, visa kunjungan beberapa kali, VKMK",
    "E33": LABEL + "second home visa, visa rumah kedua, E33 second home",
    "E33E": LABEL + "retirement visa, visa pensiun, retirement KITAS",
    "E33F": LABEL + "retirement visa 55+, visa lansia",
    "E33G": LABEL + "digital nomad KITAS, remote worker visa, E33G digital nomad",
}


def _footer(vm, code: str, which: str) -> str:
    return OLD_FOOTERS[code] if which == "old line" else vm.footer_line(vm.VISA_ALIAS_MAP[code])


def _layouts(enrich, footer: str, code: str) -> dict[str, str]:
    body, rule = f"# {code}\n\nBody of the card.\n", enrich.RULES[code]
    return {
        "footer after the procedural notes": enrich.build_full_enriched_text(body, rule)
        + "\n\n"
        + footer,
        "footer before the stay block and the notes": body + "\n\n" + footer + "\n",
        "footer right after a stay block that ends the text": body
        + enrich.build_stay_section(rule)
        + "\n\n"
        + footer,
    }


def _footers(text: str) -> list[str]:
    return [line for line in text.split("\n") if line.startswith(LABEL)]


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize(
    "layout",
    [
        "footer after the procedural notes",
        "footer before the stay block and the notes",
        "footer right after a stay block that ends the text",
    ],
)
@pytest.mark.parametrize("which", ["old line", "corrected line"])
def test_the_footer_is_kept_exactly_once_and_a_second_pass_changes_nothing(
    tools, code, layout, which
):
    enrich, vm = tools
    rule, footer = enrich.RULES[code], _footer(vm, code, which)
    once = enrich.build_full_enriched_text(_layouts(enrich, footer, code)[layout], rule)
    assert _footers(once) == [footer], "the footer is not there exactly once"
    assert enrich.build_full_enriched_text(once, rule) == once, "a second pass changed the text"
    assert once.count("## Procedural Notes (Indonesia Immigration 2024-2026)") == 1


def test_what_follows_the_footer_is_kept_and_the_label_is_the_one_of_the_map(tools):
    enrich, vm = tools
    assert enrich.ALIAS_FOOTER_LABEL == vm.FOOTER_LABEL == LABEL
    rule = enrich.RULES["E33"]
    text = "# E33\n\nBody.\n\n" + OLD_FOOTERS["E33"] + "\n\n## Later heading\n\nkept line\n"
    out = enrich.build_full_enriched_text(text, rule)
    assert "\n\n## Later heading\n\nkept line\n" in out and _footers(out) == _footers(text)


# ---- the stay points fixer's validator ends the stay block where the rebuild ends it ------------------------------


@pytest.fixture(scope="module")
def stay_fixer():
    return _load(ROOT / "scripts/fix_visa_oracle_stay_points.py", "_stay_points_order_probe")


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize(
    "order", ["alias footer after the stay block", "alias footer before the stay block"]
)
def test_the_validator_accepts_an_alias_footer_next_to_the_stay_block(
    tools, stay_fixer, code, order
):
    enrich, vm = tools
    rule, footer = enrich.RULES[code], OLD_FOOTERS[code]
    body, block = f"# {code}\n\nBody of the card.\n", enrich.build_stay_section(rule)
    text = (
        body + block + "\n\n" + footer
        if order.endswith("after the stay block")
        else body + "\n\n" + footer + "\n\n" + block
    )
    assert stay_fixer.foreign_block_lines(enrich, text, rule) == []


@pytest.mark.parametrize("code", CODES)
def test_the_validator_refuses_an_invented_line_before_inside_or_after_the_footer(
    tools, stay_fixer, code
):
    enrich, vm = tools
    rule, footer = enrich.RULES[code], OLD_FOOTERS[code]
    block = enrich.build_stay_section(rule)
    invented = "- an invented claim"
    before = (
        f"# {code}\n\nBody.\n" + block.replace("\n\n", f"\n\n{invented}\n", 1) + "\n\n" + footer
    )
    inside = f"# {code}\n\nBody.\n" + block + "\n\n" + footer.replace(", ", f", \n{invented}\n", 1)
    after = f"# {code}\n\nBody.\n" + block + "\n\n" + footer + f"\n\n{invented}\n"
    for text in (before, inside, after):
        assert invented in stay_fixer.foreign_block_lines(enrich, text, rule)


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("after", ["", "\n\n## Later heading\n\nkept line\n", "\n\n---\n\nfoot\n"])
def test_the_validator_refuses_a_line_after_the_footer_even_when_it_starts_with_a_label_of_ours(
    tools, stay_fixer, code, after
):
    """Nothing rewrites a line that stands after the footer: accepted, it would stay on the card as it is."""
    enrich, vm = tools
    rule = enrich.RULES[code]
    block = enrich.build_stay_section(rule)
    ours = next(ln for ln in block.splitlines() if ln.startswith("- **"))
    for line in ("- **KITAP conversion**: guaranteed after 1 year", ours):
        text = f"# {code}\n\nBody.\n{block}\n\n{OLD_FOOTERS[code]}\n\n{line}{after}"
        assert stay_fixer.foreign_block_lines(enrich, text, rule) == [line]
    clean = f"# {code}\n\nBody.\n{block}\n\n{OLD_FOOTERS[code]}{after}"
    assert stay_fixer.foreign_block_lines(enrich, clean, rule) == []


@pytest.mark.parametrize("code", CODES)
def test_only_a_line_that_starts_with_the_footer_label_is_accepted_as_the_footer(
    tools, stay_fixer, code
):
    enrich, vm = tools
    rule = enrich.RULES[code]
    block = enrich.build_stay_section(rule)
    text = f"# {code}\n\nBody.\n" + block
    for line, accepted in (
        (OLD_FOOTERS[code], True),
        ("Alternative names:" + "x", False),
        (" Alternative names: x", False),
        ("alternative names: x", False),
        ("Alternative name: x", False),
    ):
        got = stay_fixer.foreign_block_lines(enrich, text + "\n\n" + line, rule)
        assert (got == []) is accepted, line


# ---- a footer in the MIDDLE of the stay block ----------------------------------------------------------------------


def _stay_split(enrich, code):
    lines = enrich.build_stay_section(enrich.RULES[code]).strip("\n").split("\n")
    return "\n".join(lines[:3]), "\n".join(lines[3:])


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("footers", [1, 2])
@pytest.mark.parametrize("after", ["", "\n\n## Later heading\n\nkept line\n", "\n\n---\n\nfoot\n"])
def test_a_footer_in_the_middle_of_the_stay_block_leaves_one_block_and_every_footer_once(
    tools, code, footers, after
):
    enrich, vm = tools
    rule = enrich.RULES[code]
    first, second = _stay_split(enrich, code)
    lines = [OLD_FOOTERS[code], LABEL + "second line"][:footers]
    old = (
        f"# {code}\n\nBody of the card.\n\n{first}\n\n" + "\n".join(lines) + f"\n\n{second}{after}"
    )
    once = enrich.replace_stay_block(old, rule)
    assert _footers(once) == lines
    for line in enrich.build_stay_section(rule).splitlines():
        if line.strip():
            assert once.splitlines().count(line) == enrich.build_stay_section(
                rule
            ).splitlines().count(line)
    assert once.startswith(f"# {code}\n\nBody of the card.\n") and once.endswith(after)
    assert enrich.replace_stay_block(once, rule) == once, "a second pass changed the text"


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("line", ["a line somebody wrote", "- **Max total stay**: an old value"])
def test_a_footer_in_the_stay_block_followed_by_a_line_that_is_not_ours_is_refused(
    tools, stay_fixer, code, line
):
    """An old value after the footer is not ours either: kept, the card would say two values for one thing."""
    enrich, vm = tools
    rule = enrich.RULES[code]
    first, _ = _stay_split(enrich, code)
    old = f"# {code}\n\nBody.\n\n{first}\n\n{OLD_FOOTERS[code]}\n\n{line}\n"
    with pytest.raises(ValueError, match="the stay block holds an alias footer .* refused"):
        enrich.replace_stay_block(old, rule)
    assert stay_fixer.foreign_block_lines(enrich, old, rule) == [line]


def test_the_stay_points_tool_refuses_such_a_card_by_name_and_writes_nothing(tools, stay_fixer):
    """Through plan_changes: the refusal of the tool itself, not an exception of the rebuild."""
    enrich, vm = tools
    code = "D12"
    assert code in stay_fixer.CODES
    first, _ = _stay_split(enrich, code)
    card = f"# D12\n\nBody.\n\n{first}\n\n{OLD_FOOTERS[code]}\n\n- **Max total stay**: 60 days\n"
    point = {"id": "p1", "payload": {"text": card, "metadata": {"code": code}}}
    found = dict.fromkeys(stay_fixer.CODES, point)
    mp = pytest.MonkeyPatch()
    mp.setattr(stay_fixer, "CODES", (code,))
    try:
        with pytest.raises(stay_fixer.RefusedError, match="D12.*did not write.*60 days"):
            stay_fixer.plan_changes(enrich, found)
    finally:
        mp.undo()


# ---- a footer in the MIDDLE of the procedural notes ----------------------------------------------------------------


def _notes_split(enrich):
    lines = enrich.PROCEDURAL_NOTES_BLOCK.lstrip("\n").split("\n")
    half = len(lines) // 2
    return "\n".join(lines[:half]), "\n".join(lines[half:])


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("after", ["", "\n\n## Later heading\n\nkept line\n"])
def test_a_footer_in_the_middle_of_the_notes_leaves_no_orphan_and_keeps_every_other_byte(
    tools, code, after
):
    enrich, vm = tools
    first, second = _notes_split(enrich)
    footer = OLD_FOOTERS[code]
    old = f"# {code}\n\nBody of the card.\n\n{first}\n\n{footer}\n\n{second}{after}"
    once = enrich.build_full_enriched_text(old, enrich.RULES[code])
    assert _footers(once) == [footer]
    assert once.count(second.strip().splitlines()[-1]) == 1  # the notes are there once, not twice
    assert once.count("## Procedural Notes (Indonesia Immigration 2024-2026)") == 1
    assert once.startswith(f"# {code}\n\nBody of the card.\n") and after in once
    assert (
        enrich.build_full_enriched_text(once, enrich.RULES[code]) == once
    )  # a second pass changes nothing


def test_two_footers_in_the_middle_of_the_notes_are_both_kept(tools):
    enrich, vm = tools
    first, second = _notes_split(enrich)
    lines = [OLD_FOOTERS["E33"], LABEL + "second line"]
    old = f"# E33\n\nBody.\n\n{first}\n\n" + "\n".join(lines) + f"\n\n{second}"
    assert _footers(enrich.build_full_enriched_text(old, enrich.RULES["E33"])) == lines


def test_a_footer_in_the_middle_of_the_notes_followed_by_a_line_that_is_not_ours_is_refused(tools):
    enrich, vm = tools
    first, _ = _notes_split(enrich)
    old = f"# E33\n\nBody.\n\n{first}\n\n{OLD_FOOTERS['E33']}\n\na line somebody wrote\n"
    with pytest.raises(ValueError, match="refused, nothing guessed"):
        enrich.build_full_enriched_text(old, enrich.RULES["E33"])


def test_a_footer_after_the_whole_notes_still_changes_nothing_but_the_notes(tools):
    enrich, vm = tools
    rule = enrich.RULES["E33"]
    text = enrich.build_full_enriched_text("# E33\n\nBody.\n", rule) + "\n" + OLD_FOOTERS["E33"]
    assert enrich.build_full_enriched_text(text, rule) == text
