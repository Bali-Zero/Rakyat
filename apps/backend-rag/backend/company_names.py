"""How company names and NIBs are compared. Standard library only, so a script run outside the
application environment compares them exactly as the application does."""

from __future__ import annotations

import re

_EDGE_NON_ALNUM = re.compile(r"^[^a-z0-9]+|[^a-z0-9]+$")
_LEADING_LEGAL_TOKEN = re.compile(r"^(?:pt|cv)(?![a-z0-9])[^a-z0-9]*")
_TRAILING_TBK_TOKEN = re.compile(r"(?<![a-z0-9])tbk$")
# "P.T. Foo" is "PT Foo": the affix rule reads the dotted form as the two words "p t".
_DOTTED_PT = re.compile(r"^\s*p\s*\.\s*t\s*\.?(?=\W)", re.IGNORECASE)


def strip_company_affixes(name: str | None) -> str:
    """The one affix rule for names, queries and save: casefold, trim every leading and
    trailing non-alphanumeric run, then drop a leading "pt"/"cv" token and a trailing
    "tbk" token, each only as a separate word (bounded by a non-alphanumeric or the
    string edge). "PTB Bayu" and "Bayu Tbkx" keep their letters; "Bayu CV" keeps "cv"."""
    text = _EDGE_NON_ALNUM.sub("", (name or "").casefold())
    text = _LEADING_LEGAL_TOKEN.sub("", text, count=1)
    return _TRAILING_TBK_TOKEN.sub("", text, count=1)


def normalize_company_name(name: str | None) -> str:
    """The comparison key: the affix rule, then only letters and digits."""
    return re.sub(r"[^a-z0-9]", "", strip_company_affixes(name))


def fold_dotted_pt(name: str | None) -> str:
    """A leading dotted "P.T." (any spacing or case) written as "PT"."""
    return _DOTTED_PT.sub("PT ", name or "")


def company_name_key(name: str | None) -> str:
    """The key two records of one company share; empty when nothing is left to compare."""
    return normalize_company_name(fold_dotted_pt(name))


def nib_digits(nib: str | None) -> str:
    """The NIB reduced to its digits; empty when it has none."""
    return re.sub(r"[^0-9]", "", nib or "")
