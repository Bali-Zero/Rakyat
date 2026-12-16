"""The stay-rules rebuild keeps the "Alternative names" footer exactly once, in whichever order the two tools run.

``enrich_visa_oracle_stay_rules.build_full_enriched_text`` used to cut everything after "## Procedural Notes" up to
the next heading or "---", and a footer that came after the notes was inside that cut: it was dropped. The footer is
now a block of its own that ends the block before it. Checked on the five codes both tools write, in three layouts,
in both orders, twice in a row.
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
        fixer = _load(ROOT / "scripts/fix_visa_oracle_alias_footers.py", "_fixer_order_probe")
    finally:
        mp.undo()
    return enrich, fixer


CODES = ("D12", "E33", "E33E", "E33F", "E33G")
LABEL = "Alternative names: "


def _old_footer(fixer, code: str) -> str:
    return fixer.MAP.footer_line(fixer.OLD_VISA_ALIAS_MAP[code])


def _layouts(enrich, fixer, code: str) -> dict[str, str]:
    body, rule, footer = (
        f"# {code}\n\nBody of the card.\n",
        enrich.RULES[code],
        _old_footer(fixer, code),
    )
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


def _cure(fixer, code: str, text: str) -> str:
    change = fixer.plan_point({"id": "a", "payload": {"text": text, "metadata": {"code": code}}})
    return text if change is None else change.new_text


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
@pytest.mark.parametrize("order", ["fixer then enrich", "enrich then fixer"])
def test_the_footer_is_kept_exactly_once_in_both_orders_and_a_second_pass_changes_nothing(
    tools, code, layout, order
):
    enrich, fixer = tools
    rule = enrich.RULES[code]
    text = _layouts(enrich, fixer, code)[layout]
    new_footer = fixer.MAP.footer_line(fixer.MAP.VISA_ALIAS_MAP[code])
    if order == "fixer then enrich":
        once = enrich.build_full_enriched_text(_cure(fixer, code, text), rule)
    else:
        once = _cure(fixer, code, enrich.build_full_enriched_text(text, rule))
    assert _footers(once) == [new_footer], f"{order}: the footer is not there exactly once"
    again = enrich.build_full_enriched_text(_cure(fixer, code, once), rule)
    assert again == once, "a second pass changed the text"
    assert _footers(enrich.build_full_enriched_text(once, rule)) == [new_footer]
    assert once.count("## Procedural Notes (Indonesia Immigration 2024-2026)") == 1


def test_what_follows_the_footer_is_kept_and_the_label_is_the_one_of_the_map(tools):
    enrich, fixer = tools
    assert enrich.ALIAS_FOOTER_LABEL == fixer.MAP.FOOTER_LABEL == LABEL
    rule = enrich.RULES["E33"]
    text = "# E33\n\nBody.\n\n" + _old_footer(fixer, "E33") + "\n\n## Later heading\n\nkept line\n"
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
    enrich, fixer = tools
    rule, footer = enrich.RULES[code], _old_footer(fixer, code)
    body, block = f"# {code}\n\nBody of the card.\n", enrich.build_stay_section(rule)
    text = (
        body + block + "\n\n" + footer
        if order.endswith("after the stay block")
        else body + "\n\n" + footer + "\n\n" + block
    )
    assert stay_fixer.foreign_block_lines(enrich, text, rule) == []


@pytest.mark.parametrize("code", CODES)
def test_the_validator_still_refuses_a_line_it_did_not_write_before_or_after_the_footer(
    tools, stay_fixer, code
):
    enrich, fixer = tools
    rule, footer = enrich.RULES[code], _old_footer(fixer, code)
    block = enrich.build_stay_section(rule)
    base = f"# {code}\n\nBody.\n" + block.replace("\n\n", "\n\n- an invented claim\n", 1)
    for text in (base, base + "\n\n" + footer):
        assert "- an invented claim" in stay_fixer.foreign_block_lines(enrich, text, rule)
    after = f"# {code}\n\nBody.\n" + block + "\n\n" + footer + "\n\n- a line after the footer\n"
    assert (
        stay_fixer.foreign_block_lines(enrich, after, rule) == []
    )  # past the footer is not the stay block


def test_the_validator_takes_its_block_end_from_the_rebuild_and_has_no_copy_of_it(stay_fixer):
    source = (ROOT / "scripts/fix_visa_oracle_stay_points.py").read_text(encoding="utf-8")
    assert "src._block_end(" in source and 'find("\\n---"' not in source
