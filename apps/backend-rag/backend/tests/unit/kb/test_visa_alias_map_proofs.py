"""The proof of every alias: (code, alias, quote) are tied together, and every name the old map had is accounted for.

``visa_alias_map.ALIAS_SOURCES`` gives each alias of each code the file and the words that prove it. Three things
are checked here, none of them a global substring search:

1. the quoted words are in the ENTRY of that code in that file (its table row, catalogue entry, migration insert,
   route), not anywhere in the file: an alias moved to another code finds its words in another entry and fails;
2. the quote is about the alias (its words are in the quote), except the few names that are the colloquial English of
   an official name, and those must carry exactly the quote listed here;
3. every name of the map the old script ran with, and was removed, is gone from its code, with its own test.
"""

from __future__ import annotations

import importlib.util
import json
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


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


VM = _load(ROOT / "apps/backend-rag/scripts/visa_alias_map.py", "_alias_map_proofs")

# How each file is cut into the entries of its codes (start of an entry, by file name). A file not listed here is
# one entry (a note about one code).
ENTRY_START = {
    "catalogue.py": r"^\s+VisaType\.\w+: VisaMeta\(",
    "pricing_bridge.py": r"^\s+VisaType\.\w+: \(",
    "kg_enhanced_retrieval.py": r'^\s+"\w+": (?:\[|GoldenRoute\()',
    "seed_visa_types_complete_2026.py": r"^    \{\s*$",
    "01-raw-extraction.md": r"^\| \*\*",
}
HEAD = 600  # the code must be named in the first characters of its entry


def _entries(path: str) -> list[str]:
    text = (ROOT / path).read_text(encoding="utf-8")
    name = Path(path).name
    pattern = ENTRY_START.get(name) or (r"^INSERT INTO" if name.endswith(".sql") else None)
    if pattern is None:
        return [text]
    starts = [m.start() for m in re.finditer(pattern, text, re.M)]
    if not starts:
        return [text]
    return [text[a:b] for a, b in zip(starts, [*starts[1:], len(text)], strict=True)]


def _names_code(text: str, code: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9]){code}(?![A-Za-z0-9])", text, re.I) is not None


def _route_of(code: str) -> str | None:
    """The route the triggers of the retrieval file send ``code`` to (``"E23": "kitas_work"``)."""
    text = (ROOT / VM._KG).read_text(encoding="utf-8")
    one = re.search(rf'"{code}": "(\w+)"', text)
    many = re.search(rf'dict\.fromkeys\(\([^)]*"{code}"[^)]*\), "(\w+)"\)', text)
    return (one or many).group(1) if (one or many) else None


def _entry_belongs_to(entry: str, path: str, code: str) -> bool:
    head = (
        entry if len(_entries(path)) == 1 else entry[:HEAD]
    )  # a note about one code names it anywhere
    if _names_code(head, code) or _names_code(Path(path).name, code):
        return True
    key = re.match(
        r'\s*"(\w+)": (?:\[|GoldenRoute\()', entry
    )  # a trigger list is named after a route
    return bool(key) and key.group(1) == _route_of(code)


PROOFS = [(c, a, f, q) for c, names in VM.ALIAS_SOURCES.items() for a, (f, q) in names.items()]
IDS = [f"{c}-{a}" for c, a, _, _ in PROOFS]


@pytest.mark.parametrize(("code", "alias", "path", "quote"), PROOFS, ids=IDS)
def test_the_quote_is_in_the_entry_of_that_code_and_in_no_other(code, alias, path, quote):
    assert not re.search(r":\d+$", path), "a line number cites a living file"
    entries = [e for e in _entries(path) if quote in e]
    assert entries, f"{quote!r} is not in {path}"
    assert any(_entry_belongs_to(e, path, code) for e in entries), (
        f"{code}/{alias}: {quote!r} is in {path} but not in the part that belongs to {code}"
    )


# The few names that are the colloquial English (or the plain meaning) of the official words they quote, so their
# words are not in the quote. Each must carry exactly this quote: a swapped quote cannot ride on the exemption.
COLLOQUIAL = {
    ("B1", "tourist visa"): "B1 Visa Kunjungan Wisata",
    ("C7", "cultural visa"): "Visit Visa Penampilan Seni dan Budaya",
    ("E23", "employee KITAS"): "Employer-sponsored",
    ("E28B", "investor company setup"): "(Company Establishment)",
    (
        "E25B",
        "direksi KITAS",
    ): "Melakukan pekerjaan sebagai direktur",  # direksi: the directors, in the same job
    ("E33F", "visa pensiun"): "Standard 55+ retirement",
}


def _words(alias: str, code: str) -> list[str]:
    alias = re.sub(rf"\b{code}\b", " ", alias, flags=re.I)
    return [w for w in re.findall(r"[a-z0-9]+", alias.lower()) if w not in {"visa", "kitas"}]


@pytest.mark.parametrize(("code", "alias", "path", "quote"), PROOFS, ids=IDS)
def test_the_quote_is_about_the_alias(code, alias, path, quote):
    if (code, alias) in COLLOQUIAL:
        assert quote == COLLOQUIAL[(code, alias)]
        return
    low = quote.lower()
    assert all(w in low for w in _words(alias, code)), (
        f"{code}/{alias}: the quote {quote!r} does not say it"
    )


def test_every_colloquial_exemption_is_still_a_name_of_the_map():
    assert all(a in VM.ALIAS_SOURCES[c] for c, a in COLLOQUIAL)


# ---- the old map: what was removed ------------------------------------------------------------------------------

OLD_MAP_AS_RAN = {
    "B1": ["B211A", "B211", "visit visa", "visa kunjungan", "wisata"],
    "C6": ["social visa", "visa sosial", "social budaya", "B211A social"],
    "C7": ["cultural visa", "visa budaya", "seni budaya", "B211A budaya"],
    "C2": ["business visa", "visa bisnis", "B211 business"],
    "C1": ["tourism visa", "visa wisata", "tourist visa", "VOA", "visa on arrival"],
    "C18": ["work trial visa", "visa uji coba kerja"],
    "E23": ["employee KITAS", "work permit", "KITAS kerja", "working KITAS"],
    "E25B": ["director KITAS", "KITAS direktur", "direksi KITAS"],
    "E28A": ["investor KITAS", "KITAS investor", "investor visa"],
    "E28B": ["investor company setup", "KITAS investor pendirian"],
    "E33": ["second home visa", "visa rumah kedua", "E33 second home"],
    "E33E": ["retirement visa", "visa pensiun", "retirement KITAS"],
    "E33F": ["retirement visa 55+", "visa lansia"],
    "E33G": ["digital nomad KITAS", "remote worker visa", "E33G digital nomad"],
    "D12": ["multiple entry visa", "visa kunjungan beberapa kali", "VKMK"],
}

# Every old name that is not on its code any more, with the reason (A true and kept, B on both, C removed):
REMOVED = {
    ("B1", "B211A"): "B211A is a retired code (Permenkumham 22/2023), not another name of B1",
    ("B1", "B211"): "as B211A",
    ("B1", "visit visa"): "too general for one card",
    ("B1", "visa kunjungan"): "too general for one card",
    ("B1", "wisata"): "too general for one card",
    ("C6", "social budaya"): "mixes in C7",
    ("C6", "B211A social"): "B211A is retired: the former code of C6, not another name of it",
    ("C7", "B211A budaya"): "B211A is retired, not another name of C7",
    ("C2", "B211 business"): "the B211 codes are retired, not another name of C2",
    ("C1", "VOA"): "that is B1",
    ("C1", "visa on arrival"): "that is B1",
    ("E23", "work permit"): "the work permit is the employer's RPTKA, not the KITAS",
    ("E33F", "retirement visa 55+"): "our law card records a 55-vs-60 conflict on the minimum age",
    ("D12", "multiple entry visa"): "pulls a general question to the pre-investment visa",
    ("D12", "visa kunjungan beberapa kali"): "as multiple entry visa",
    ("D12", "VKMK"): "no source gives it to D12",
}


def test_the_removed_names_are_exactly_the_old_names_the_new_map_dropped():
    dropped = {
        (c, n)
        for c, old in OLD_MAP_AS_RAN.items()
        for n in old
        if n.lower() not in {x.lower() for x in VM.VISA_ALIAS_MAP[c]}
    }
    assert dropped == set(REMOVED)


@pytest.mark.parametrize(
    ("code", "name"), sorted(REMOVED), ids=[f"{c}-{n}" for c, n in sorted(REMOVED)]
)
def test_a_removed_name_is_gone_from_its_code_and_from_its_footer(code, name):
    assert name in VM.footer_line(OLD_MAP_AS_RAN[code])
    assert name.lower() not in {n.lower() for n in VM.VISA_ALIAS_MAP[code]}
    names = VM.footer_line(VM.VISA_ALIAS_MAP[code]).split(": ", 1)[1].split(",")
    assert name.lower() not in {n.strip().lower() for n in names}


def test_e25b_has_the_director_names_of_the_old_map_and_e33f_no_age():
    assert set(OLD_MAP_AS_RAN["E25B"]) <= set(VM.VISA_ALIAS_MAP["E25B"])
    assert "retirement visa 55+" not in VM.VISA_ALIAS_MAP["E33F"]


PACK = "apps/backend-rag/backend/services/visa_engine/contracts/packs/rulepack-prod-038.source.json"


def test_the_reason_why_b211a_goes_is_the_one_our_sources_give():
    # Guilty sentence: "no source gives it to this code". The signed pack does, as a FORMER code.
    pack = json.loads((ROOT / PACK).read_text(encoding="utf-8"))
    former = {
        p["product_code"]: set(p["legacy_codes"])
        for p in pack["products"]
        if any(c.startswith("B211") for c in p["legacy_codes"])
    }
    assert former == {"C1": {"B211A"}, "C2": {"B211A", "B211B"}, "C6": {"B211A"}, "E28A": {"B211"}}
    rule = (ROOT / "apps/backend-rag/backend/app/routers/visa_oracle.py").read_text(
        encoding="utf-8"
    )
    assert "B211A is an OBSOLETE visa code" in rule and "DO NOT treat it as a valid alias" in rule
    assert all("retired" in why for (_, name), why in REMOVED.items() if name.startswith("B211A"))


# every name of the codes whose footer changed, pinned literally: a name added, dropped or reordered is a decision
PINNED = {
    "B1": [
        "Visa on Arrival",
        "VOA",
        "e-VOA",
        "Visa Kunjungan Saat Kedatangan",
        "B1 Visa Kunjungan Wisata",
        "tourist visa",
        "tourism visa",
        "visa wisata",
    ],
    "C1": ["tourism visa", "tourist visa", "visa wisata", "C1 Visa Kunjungan Wisata"],
    "C2": ["business visa", "visa bisnis", "C2 Visa Kunjungan Bisnis"],
    "C6": [
        "social visa",
        "visa sosial",
        "C6 Visa Kunjungan Kegiatan Sosial",
        "Visit Visa Social Activity",
    ],
    "C7": [
        "cultural visa",
        "visa budaya",
        "seni budaya",
        "C7 Visa Kunjungan Penampilan Seni dan Budaya",
    ],
    "D12": [
        "pre-investment visa",
        "D12 Visa Kunjungan Pra-Investasi",
        "D12 Business Investigation",
    ],
    "E23": ["working KITAS", "KITAS kerja", "employee KITAS", "E23 Visa Kerja"],
    "E25B": ["director KITAS", "KITAS direktur", "direksi KITAS", "Working Visa Company Director"],
    "E33E": [
        "retirement visa",
        "visa pensiun",
        "retirement KITAS",
        "visa lansia",
    ],
    "E33F": ["retirement visa", "visa pensiun", "retirement KITAS", "visa lansia"],
}


@pytest.mark.parametrize("code", sorted(PINNED))
def test_the_names_of_a_changed_code_are_pinned_literally_and_in_order(code):
    assert VM.VISA_ALIAS_MAP[code] == PINNED[code]


def test_the_codes_whose_footer_changes_are_exactly_these_ten():
    changed = {c for c, names in VM.VISA_ALIAS_MAP.items() if OLD_MAP_AS_RAN[c] != names}
    assert changed == set(PINNED)


def test_the_names_of_the_codes_that_keep_their_footer_are_pinned_too():
    assert {c: VM.VISA_ALIAS_MAP[c] for c in ("C18", "E28A", "E28B", "E33", "E33G")} == {
        "C18": ["work trial visa", "visa uji coba kerja"],
        "E28A": ["investor KITAS", "KITAS investor", "investor visa"],
        "E28B": ["investor company setup", "KITAS investor pendirian"],
        "E33": ["second home visa", "visa rumah kedua", "E33 second home"],
        "E33G": ["digital nomad KITAS", "remote worker visa", "E33G digital nomad"],
    }
