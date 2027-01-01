"""Obligations register engine: statutory-obligation catalog, applicability and due dates.

Pure functions; the only I/O is load_catalog reading the YAML catalog
(backend/data/obligations_catalog.yaml). Nothing here writes to a database or sends anything.

Due-date semantics (v1):
- monthly: the period is a calendar month; due on `day` of the month that is
  `months_after_period_end` months after it (0 = the same month).
- quarterly: Q1..Q4 of the client's fiscal year (basis: fiscal, the default) or of the calendar
  year (basis: calendar); due on `day` of the month `months_after_period_end` after the quarter's
  last month.
- annual: the period is the fiscal year; due on `day` of the month `months_after_period_end`
  after its last month, or on the first `month`/`day` after the fiscal year end when `month` is set.
- one_time: ONE proposal per client, period_key "once". The due date is the generation date
  (`start`) unless the rule states `due.fixed_date`, the one statutory deadline an unscheduled
  rule can carry: a fixed_date at or after `start` becomes the due date, a fixed_date already
  past leaves the generation date and says so in needs_review_reason. The reviewer sets the real
  deadline. UNIQUE (client_id, rule_id, "once") makes the row appear once and stay, so a later
  run never duplicates it and never moves it either.
- event: nothing is scheduled; the dates are per person or per event (each expat's KITAS, each
  data change), so the rule names its `trigger` instead.
A `day` past the end of a month means that month's last day. Fiscal years are month-granular:
the MM of fiscal_year_end is the closing month. Period keys: "YYYY-MM" (monthly), "YYYY-Qn"
(calendar quarter), "FYyyyy-Qn" (fiscal quarter), "FYyyyy" (annual), where yyyy is the calendar
year in which the fiscal year ends.
roll=next_business_day moves a date that is not an Indonesian business day to the first one after
it: Saturday, Sunday, libur nasional and cuti bersama all push it (`business_days.py`, PMK
81/2024 Pasal 100 for payment and Pasal 173 for reporting). When the due date's year has no
decreed holiday table the roll degrades to weekends only, and `propose` attaches
"holiday calendar for <year> not loaded" to that proposal's needs_review_reason so the reviewer
sees a date the engine could not finish computing. roll=none never moves, holiday or not.
`due.announced` (calendar quarters only) lists the single periods whose date the authority moved by
official notice: that date replaces the computed one and is never rolled.
The horizon window is [start, start + horizon_days): start inclusive, end exclusive, after rolling.
"""

from __future__ import annotations

import calendar
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml

from backend.services.compliance.business_days import holiday_years_loaded, next_business_day

DEFAULT_CATALOG_PATH = Path(__file__).resolve().parents[2] / "data" / "obligations_catalog.yaml"

COMPANY_TYPES = frozenset({"PT_PMA", "PT_PMDN", "CV", "KP3A", "KPPA", "FOREIGN_PLATFORM", "OTHER"})
ONE_TIME_PERIOD_KEY = "once"
ONE_TIME_REVIEW_NOTE = (
    "one_time: due date is the generation date, set the statutory deadline on review"
)
BOOL_ATTRS = frozenset(
    {
        "has_employees",
        "has_foreign_employees",
        "pkp",
        "serves_indonesian_users_online",
        "pse_registered",
        "pmse_vat_appointed",
        "has_expat_staff_over_6_months",
    }
)
INT_ATTRS = frozenset({"employee_count", "annual_turnover_idr"})
ATTRIBUTES = BOOL_ATTRS | INT_ATTRS | {"company_type", "investment_stage", "fiscal_year_end"}
INVESTMENT_STAGES = frozenset({"construction", "commercial"})
OPS = frozenset({"eq", "in", "gte", "lte", "is_true", "is_false"})
SCHEDULED = frozenset({"monthly", "quarterly", "annual"})
FREQUENCIES = SCHEDULED | {"one_time", "event"}

_RULE_KEYS = frozenset(
    {"id", "name", "authority", "legal_source", "verified", "applies_if", "due"}
    | {"needs_review_reason", "trigger", "notes"}
)
_DUE_KEYS = frozenset(
    {
        "frequency",
        "day",
        "month",
        "months_after_period_end",
        "roll",
        "basis",
        "fixed_date",
        "announced",
    }
)
_RULE_ID_RE = re.compile(r"^[a-z0-9_]{3,64}$")
_FYE_RE = re.compile(r"^\d{2}-\d{2}$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_COMPANY_TYPE_MAP = {
    "PT PMA": "PT_PMA",
    "PT PMDN": "PT_PMDN",
    "PT PERORANGAN": "PT_PMDN",
    "PT": "PT_PMDN",
    "CV": "CV",
    "KP3A": "KP3A",
    "KPPA": "KPPA",
    "PMA": "PT_PMA",
}


class CatalogError(ValueError):
    """The obligations catalog is malformed."""


def _valid_fye(value: Any) -> bool:
    if not isinstance(value, str) or not _FYE_RE.match(value):
        return False
    try:
        date(2000, int(value[:2]), int(value[3:]))  # leap year: 02-29 is a valid year end
    except ValueError:
        return False
    return True


@dataclass(frozen=True)
class ClientProfile:
    """Applicability attributes of one client. Only company_type is required."""

    company_type: str
    has_employees: bool = False
    employee_count: int = 0
    has_foreign_employees: bool = False
    pkp: bool = False
    annual_turnover_idr: int | None = None
    investment_stage: str | None = None
    fiscal_year_end: str = "12-31"
    serves_indonesian_users_online: bool = False
    pse_registered: bool = False
    pmse_vat_appointed: bool = False
    has_expat_staff_over_6_months: bool = False

    def __post_init__(self) -> None:
        if self.company_type not in COMPANY_TYPES:
            raise ValueError(f"unknown company_type {self.company_type!r}")
        if not _valid_fye(self.fiscal_year_end):
            raise ValueError(f"fiscal_year_end must be MM-DD, got {self.fiscal_year_end!r}")


@dataclass(frozen=True)
class Predicate:
    attr: str
    op: str
    value: Any = None

    def holds(self, profile: ClientProfile) -> bool:
        actual = getattr(profile, self.attr)
        if self.op == "is_true":
            return actual is True
        if self.op == "is_false":
            return not actual
        if self.op == "eq":
            return bool(actual == self.value)
        if self.op == "in":
            return actual in self.value
        if actual is None:  # unknown number: keep the rule (safe superset)
            return True
        return bool(actual >= self.value) if self.op == "gte" else bool(actual <= self.value)


@dataclass(frozen=True)
class DueRule:
    frequency: str
    day: int | None
    month: int | None
    months_after_period_end: int
    roll: str
    basis: str
    fixed_date: date | None = None  # one_time only: the statutory deadline, when there is one
    # quarterly only: (period_key, due date) of the periods the authority moved by official notice
    announced: tuple[tuple[str, date], ...] = ()


@dataclass(frozen=True)
class ObligationRule:
    id: str
    name: str
    authority: str
    legal_source: str
    verified: bool
    applies_if: tuple[Predicate, ...]
    due: DueRule
    needs_review_reason: str | None = None
    trigger: str | None = None
    notes: str | None = None


@dataclass(frozen=True)
class ProposedObligation:
    rule_id: str
    period_key: str
    due_date: date
    needs_review_reason: str | None


def _require(ok: bool, where: str, msg: str) -> None:
    if not ok:
        raise CatalogError(f"{where}: {msg}")


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_predicate(raw: Any, where: str) -> Predicate:
    _require(isinstance(raw, Mapping), where, "predicate must be a mapping")
    extra = set(raw) - {"attr", "op", "value"}
    _require(not extra, where, f"unknown predicate keys {sorted(extra)}")
    attr, op, value = raw.get("attr"), raw.get("op"), raw.get("value")
    _require(attr in ATTRIBUTES, where, f"unknown attr {attr!r}")
    _require(op in OPS, where, f"unknown op {op!r}")
    if op in ("is_true", "is_false"):
        _require(
            attr in BOOL_ATTRS and "value" not in raw, where, f"{op} needs a bool attr, no value"
        )
    elif op in ("gte", "lte"):
        _require(
            attr in INT_ATTRS and _is_int(value), where, f"{op} needs an int attr and int value"
        )
    elif op == "in":
        _require(isinstance(value, list) and bool(value), where, "in needs a non-empty list")
        value = tuple(value)
    else:
        _require("value" in raw, where, "eq needs a value")
    if op in ("eq", "in"):
        bad = [v for v in (value if op == "in" else (value,)) if not _value_ok(attr, v)]
        _require(not bad, where, f"impossible {attr} value(s) {bad!r}")
    return Predicate(attr, op, value)


def _value_ok(attr: str, value: Any) -> bool:
    """A predicate value that the attribute can actually take (else the rule silently never fires)."""
    if attr in BOOL_ATTRS:
        return isinstance(value, bool)
    if attr in INT_ATTRS:
        return _is_int(value)
    if attr == "fiscal_year_end":
        return _valid_fye(value)
    domain = COMPANY_TYPES if attr == "company_type" else INVESTMENT_STAGES
    return isinstance(value, str) and value in domain


def _parse_fixed_date(raw: Any, frequency: str, where: str) -> date | None:
    """The optional statutory deadline of a one_time rule: YYYY-MM-DD, or a YAML date scalar.

    Only one_time rules take it. A scheduled rule computes its dates from the period, and an
    event rule's dates are per person or per event, so in both cases a fixed_date would be a
    value nothing reads — the catalog fails to load instead of carrying a dead key.
    """
    if raw is None:
        return None
    _require(frequency == "one_time", where, "fixed_date is only for one_time rules")
    if type(raw) is date:  # an unquoted 2026-10-17 in the YAML is already a date scalar
        return raw
    ok = isinstance(raw, str) and bool(_ISO_DATE_RE.match(raw))
    _require(ok, where, f"fixed_date must be YYYY-MM-DD, got {raw!r}")
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise CatalogError(f"{where}: impossible fixed_date {raw!r}") from None


def _parse_announced(raw: Any, frequency: str, basis: str, where: str) -> tuple:
    """The periods whose due date the authority announced instead of the computed one.

    A mapping of period key to date, on calendar-quarter rules only: that is where one exists
    today, and a key nothing reads must not load. The date is final: it is never rolled.
    """
    if raw is None:
        return ()
    _require(
        frequency == "quarterly" and basis == "calendar",
        where,
        "announced is only for calendar-quarter rules",
    )
    _require(isinstance(raw, Mapping) and bool(raw), where, "announced must be a non-empty mapping")
    for key, due in raw.items():
        ok = (
            isinstance(key, str)
            and bool(re.fullmatch(r"[0-9]{4}-Q[1-4]", key))
            and type(due) is date
        )
        _require(ok, where, f"announced takes YYYY-Qn: YYYY-MM-DD, got {key!r}: {due!r}")
        # Filed in the quarter after the period: this catches a date typed with the wrong year.
        index = int(key[:4]) * 4 + int(key[-1])
        ok = due.year * 4 + (due.month - 1) // 3 == index
        _require(ok, where, f"announced {key}: {due} is not in the quarter after the period")
    return tuple(sorted(raw.items()))


def _parse_due(raw: Any, where: str) -> DueRule:
    _require(isinstance(raw, Mapping), where, "due must be a mapping")
    extra = set(raw) - _DUE_KEYS
    _require(not extra, where, f"unknown due keys {sorted(extra)}")
    freq, day, month = raw.get("frequency"), raw.get("day"), raw.get("month")
    after = raw.get("months_after_period_end", 0)
    roll, basis = raw.get("roll", "none"), raw.get("basis", "fiscal")
    _require(freq in FREQUENCIES, where, f"unknown frequency {freq!r}")
    _require(roll in ("next_business_day", "none"), where, f"unknown roll {roll!r}")
    _require(basis in ("fiscal", "calendar"), where, f"unknown basis {basis!r}")
    _require(_is_int(after) and 0 <= after <= 24, where, "months_after_period_end must be 0..24")
    if freq in SCHEDULED:
        _require(_is_int(day) and 1 <= day <= 31, where, "day must be 1..31")
    else:
        _require(day is None, where, f"{freq} rules take no day")
    month_ok = month is None or (freq == "annual" and _is_int(month) and 1 <= month <= 12)
    _require(month_ok, where, "month must be null, or 1..12 on annual rules")
    fixed_date = _parse_fixed_date(raw.get("fixed_date"), freq, where)
    announced = _parse_announced(raw.get("announced"), freq, basis, where)
    return DueRule(freq, day, month, after, roll, basis, fixed_date, announced)


def _parse_rule(raw: Any, index: int) -> ObligationRule:
    _require(isinstance(raw, Mapping), f"rule #{index}", "must be a mapping")
    where = f"rule {raw.get('id', index)!r}"
    extra = set(raw) - _RULE_KEYS
    missing = [k for k in ("id", "name", "authority", "legal_source", "due") if k not in raw]
    _require(not extra, where, f"unknown keys {sorted(extra)}")
    _require(not missing, where, f"missing keys {missing}")
    _require(isinstance(raw["id"], str) and bool(_RULE_ID_RE.match(raw["id"])), where, "bad id")
    for key in ("name", "authority", "legal_source", "needs_review_reason", "trigger", "notes"):
        val = raw.get(key)
        ok = isinstance(val, str) and bool(val.strip())
        _require(
            ok or (val is None and key not in ("name", "authority", "legal_source")), where, key
        )
    verified, preds = raw.get("verified", False), raw.get("applies_if", [])
    _require(isinstance(verified, bool), where, "verified must be a bool")
    _require(isinstance(preds, list), where, "applies_if must be a list")
    due = _parse_due(raw["due"], where)
    has_trigger = raw.get("trigger") is not None
    _require(has_trigger != (due.frequency in SCHEDULED), where, "trigger iff one_time/event")
    return ObligationRule(
        id=raw["id"],
        name=raw["name"],
        authority=raw["authority"],
        legal_source=raw["legal_source"],
        verified=verified,
        applies_if=tuple(_parse_predicate(p, where) for p in preds),
        due=due,
        needs_review_reason=raw.get("needs_review_reason"),
        trigger=raw.get("trigger"),
        notes=raw.get("notes"),
    )


class _StrictLoader(yaml.SafeLoader):
    """SafeLoader that refuses duplicate mapping keys instead of keeping the last one."""


def _unique_mapping(loader: _StrictLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    keys = [loader.construct_object(k, deep=True) for k, _ in node.value]
    dupes = {str(k) for k in keys if keys.count(k) > 1}
    if dupes:
        raise CatalogError(f"line {node.start_mark.line + 1}: duplicate keys {sorted(dupes)}")
    return loader.construct_mapping(node, deep=True)


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def load_catalog(path: str | Path = DEFAULT_CATALOG_PATH) -> list[ObligationRule]:
    """Load and validate the catalog; raise CatalogError on any unknown key, op, attr or value."""
    with open(path, encoding="utf-8") as fh:
        doc = yaml.load(fh, Loader=_StrictLoader)  # SafeLoader subclass: no arbitrary objects
    _require(isinstance(doc, Mapping) and isinstance(doc.get("rules"), list), str(path), "no rules")
    rules = [_parse_rule(raw, i) for i, raw in enumerate(doc["rules"])]
    ids = [r.id for r in rules]
    _require(len(ids) == len(set(ids)), str(path), f"duplicate rule ids {sorted(ids)}")
    return rules


def applies(rule: ObligationRule, profile: ClientProfile) -> bool:
    return all(p.holds(profile) for p in rule.applies_if)


def _add_months(year: int, month: int, k: int) -> tuple[int, int]:
    total = year * 12 + month - 1 + k
    return total // 12, total % 12 + 1


def _on_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _periods(
    rule: ObligationRule, profile: ClientProfile, years: range
) -> Iterable[tuple[str, date]]:
    due = rule.due
    day = due.day or 1
    fy_end = int(profile.fiscal_year_end[:2])
    for y in years:
        if due.frequency == "monthly":
            for m in range(1, 13):
                yield (
                    f"{y:04d}-{m:02d}",
                    _on_day(*_add_months(y, m, due.months_after_period_end), day),
                )
        elif due.frequency == "quarterly":
            close, prefix = (12, "") if due.basis == "calendar" else (fy_end, "FY")
            for q in range(1, 5):
                qy, qm = _add_months(y, close, -3 * (4 - q))
                yield (
                    f"{prefix}{y:04d}-Q{q}",
                    _on_day(*_add_months(qy, qm, due.months_after_period_end), day),
                )
        elif due.frequency == "annual":
            if due.month is None:
                yield (
                    f"FY{y:04d}",
                    _on_day(*_add_months(y, fy_end, due.months_after_period_end), day),
                )
            else:
                first = _on_day(y, due.month, day)
                later = first <= _on_day(y, fy_end, 31)
                yield f"FY{y:04d}", _on_day(y + 1, due.month, day) if later else first


def _final_due(rule: ObligationRule, period_key: str, due: date) -> date:
    """The date a period is really due: the announced one if there is one, else rolled as the rule says."""
    for key, announced in rule.due.announced:
        if key == period_key:
            return announced
    return next_business_day(due) if rule.due.roll == "next_business_day" else due


def due_dates(
    rule: ObligationRule, profile: ClientProfile, start: date, horizon_days: int
) -> list[tuple[str, date]]:
    """(period_key, due_date) pairs with due_date in [start, start + horizon_days), sorted."""
    if horizon_days < 0:
        raise ValueError("horizon_days must be >= 0")
    end = start + timedelta(days=horizon_days)
    span = rule.due.months_after_period_end // 12 + 2
    out = []
    for key, due in _periods(rule, profile, range(start.year - span, end.year + 2)):
        due = _final_due(rule, key, due)
        if start <= due < end:
            out.append((key, due))
    return sorted(out, key=lambda kd: (kd[1], kd[0]))


_PERIOD_KEY_YEAR_RE = re.compile(r"^(?:FY)?(\d{4})(?:-\d{2}|-Q[1-4])?$")


def due_date_for(rule: ObligationRule, period_key: str, fiscal_year_end: str = "12-31") -> date:
    """The due date of one period of a scheduled rule, rolled as the rule says: the date `due_dates`
    gives for the same key. ValueError for a rule that is not scheduled, a malformed key, a key the
    rule does not emit (a month for an annual rule) or an invalid fiscal_year_end."""
    if rule.due.frequency not in SCHEDULED:
        raise ValueError(f"rule {rule.id!r} is not scheduled")
    match = _PERIOD_KEY_YEAR_RE.match(period_key) if isinstance(period_key, str) else None
    if match is None:
        raise ValueError(f"malformed period key {period_key!r}")
    profile = ClientProfile(company_type="OTHER", fiscal_year_end=fiscal_year_end)
    year = int(match.group(1))
    for key, due in _periods(rule, profile, range(year, year + 1)):
        if key == period_key:
            return _final_due(rule, key, due)
    raise ValueError(f"rule {rule.id!r} has no period {period_key!r}")


def _with_note(reason: str | None, note: str) -> str:
    """Append a note to a rule's own needs_review_reason, keeping both."""
    return f"{reason}; {note}" if reason else note


def _review_reason(rule: ObligationRule, due: date) -> str | None:
    """The rule's own reason, plus the holiday gap when this date's year has no decreed table.

    Only a rolling rule can be wrong for that reason: a roll=none date never moved in the first
    place, so an undecreed year tells the reviewer nothing about it.
    """
    if rule.due.roll != "next_business_day" or due.year in holiday_years_loaded():
        return rule.needs_review_reason
    return _with_note(rule.needs_review_reason, f"holiday calendar for {due.year} not loaded")


def _one_time_proposal(rule: ObligationRule, start: date) -> ProposedObligation:
    """The single proposal a one_time rule makes, dated as well as the catalog can date it.

    The horizon does not gate it: a one_time obligation is already live the moment the rule
    applies — that is what `trigger` says — so withholding it until some window contains a date
    the engine does not have is exactly the silence M2 exists to end. What the engine cannot do
    is invent a deadline, so an undated one_time proposal carries the generation date and a
    reason that tells the reviewer the date is a placeholder, not a computed deadline.
    """
    fixed = rule.due.fixed_date
    if fixed is None:
        reason = _with_note(rule.needs_review_reason, ONE_TIME_REVIEW_NOTE)
        return ProposedObligation(rule.id, ONE_TIME_PERIOD_KEY, start, reason)
    if fixed >= start:  # a statutory date the catalog knows: no placeholder note, it IS the date
        return ProposedObligation(rule.id, ONE_TIME_PERIOD_KEY, fixed, rule.needs_review_reason)
    passed = f"fixed statutory date {fixed.isoformat()} already passed"
    return ProposedObligation(
        rule.id, ONE_TIME_PERIOD_KEY, start, _with_note(rule.needs_review_reason, passed)
    )


def propose(
    rules: Iterable[ObligationRule], profile: ClientProfile, start: date, horizon_days: int
) -> list[ProposedObligation]:
    """Every obligation an applicable rule puts on this client in [start, start + horizon_days).

    Scheduled rules contribute one proposal per period whose due date falls in the window;
    one_time rules contribute exactly one "once" proposal (see `_one_time_proposal`); event
    rules contribute nothing, because their dates live per person or per event and not in any
    profile attribute.
    """
    if horizon_days < 0:
        raise ValueError("horizon_days must be >= 0")
    out: list[ProposedObligation] = []
    for rule in rules:
        if not applies(rule, profile):
            continue
        if rule.due.frequency == "one_time":
            out.append(_one_time_proposal(rule, start))
            continue
        out.extend(
            ProposedObligation(rule.id, key, due, _review_reason(rule, due))
            for key, due in due_dates(rule, profile, start, horizon_days)
        )
    return sorted(out, key=lambda p: (p.due_date, p.rule_id, p.period_key))


def _as_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if _is_int(value) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "yes", "y", "1"):
            return True
        if text in ("false", "no", "n", "0"):
            return False
    return None


def _as_int(value: Any) -> int | None:
    if _is_int(value) and value >= 0:
        return int(value)
    if isinstance(value, float) and value.is_integer() and value >= 0:
        return int(value)
    # isdecimal(), NOT isdigit(): "\u00b2".isdigit() is True but int("\u00b2") raises, which turned a
    # malformed custom_fields value into a 500 (Codex spalla, PR M3). Every isdecimal()
    # string — including Arabic-Indic digits — int() parses.
    if isinstance(value, str) and value.strip().isdecimal():
        return int(value.strip())
    return None


def _custom_fields(row: Mapping[str, Any] | None) -> dict[str, Any]:
    raw = row.get("custom_fields") if row else None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return dict(raw) if isinstance(raw, Mapping) else {}


@dataclass(frozen=True)
class ProfileInputs:
    """A computed profile plus WHICH custom_fields keys produced it.

    ``present_keys``: engine-recognised custom_fields keys that carried a value the engine could
    parse, so they actually shaped the profile. ``missing_attributes``: engine ATTRIBUTES left at
    their ClientProfile default because nothing valid was supplied (``company_type`` is listed
    when it fell back to OTHER without an explicit ``compliance_company_type``).
    """

    profile: ClientProfile
    present_keys: tuple[str, ...]
    missing_attributes: tuple[str, ...]


def profile_inputs(
    client_row: Mapping[str, Any] | None, company_row: Mapping[str, Any] | None
) -> ProfileInputs:
    """Build a profile from a clients row and a companies row, with its provenance.

    company_type precedence, highest first:
    1. ``custom_fields["compliance_company_type"]`` when it is one of COMPANY_TYPES. This key is
       written by PATCH /api/compliance/obligations/profile/{client_id} and WINS over the
       companies.company_type string, so a reviewer can classify a company whose string spelling
       the map below reads as OTHER.
    2. the companies.company_type string mapped through _COMPANY_TYPE_MAP ("PT PMA" -> PT_PMA,
       "PT Perorangan"/"PT" -> PT_PMDN, "CV" -> CV); anything unrecognised is OTHER.
    3. FOREIGN_PLATFORM, when 2. yielded OTHER and custom_fields has is_foreign_platform true.

    Every other attribute is read from custom_fields under its own name (companies.custom_fields
    wins over clients.custom_fields); missing or malformed values fall back to the ClientProfile
    defaults. has_employees is true if set or if employee_count > 0.
    """
    custom = {**_custom_fields(client_row), **_custom_fields(company_row)}
    present: list[str] = []
    supplied: set[str] = set()

    explicit = custom.get("compliance_company_type")
    company_type = explicit.strip().upper() if isinstance(explicit, str) else ""
    if company_type in COMPANY_TYPES:
        present.append("compliance_company_type")
        supplied.add("company_type")
    else:
        raw_type = str((company_row or {}).get("company_type") or "").upper()
        raw_type = " ".join(re.sub(r"\(.*?\)|\.", " ", raw_type).split())  # "PT. PMA (Persero)"
        company_type = _COMPANY_TYPE_MAP.get(raw_type, "OTHER")
        if company_type != "OTHER":
            supplied.add("company_type")
        elif _as_bool(custom.get("is_foreign_platform")):
            company_type = "FOREIGN_PLATFORM"
            present.append("is_foreign_platform")
            supplied.add("company_type")

    kwargs: dict[str, Any] = {"company_type": company_type}
    for name in BOOL_ATTRS:
        flag = _as_bool(custom.get(name))
        if flag is not None:
            kwargs[name] = flag
            present.append(name)
            supplied.add(name)
    for name in INT_ATTRS:
        number = _as_int(custom.get(name))
        if number is not None:
            kwargs[name] = number
            present.append(name)
            supplied.add(name)
    stage = custom.get("investment_stage")
    if isinstance(stage, str) and stage in INVESTMENT_STAGES:
        kwargs["investment_stage"] = stage
        present.append("investment_stage")
        supplied.add("investment_stage")
    if _valid_fye(custom.get("fiscal_year_end")):
        kwargs["fiscal_year_end"] = custom["fiscal_year_end"]
        present.append("fiscal_year_end")
        supplied.add("fiscal_year_end")
    kwargs["has_employees"] = (
        bool(kwargs.get("has_employees")) or kwargs.get("employee_count", 0) > 0
    )
    if kwargs["has_employees"]:  # explicit, or derived from a positive employee_count
        supplied.add("has_employees")
    return ProfileInputs(
        profile=ClientProfile(**kwargs),
        present_keys=tuple(sorted(present)),
        missing_attributes=tuple(sorted(ATTRIBUTES - supplied)),
    )


def profile_from_rows(
    client_row: Mapping[str, Any] | None, company_row: Mapping[str, Any] | None
) -> ClientProfile:
    """The profile only. See ``profile_inputs`` for the company_type precedence it applies."""
    return profile_inputs(client_row, company_row).profile


__all__ = [
    "ATTRIBUTES",
    "COMPANY_TYPES",
    "DEFAULT_CATALOG_PATH",
    "ONE_TIME_PERIOD_KEY",
    "ONE_TIME_REVIEW_NOTE",
    "CatalogError",
    "ClientProfile",
    "DueRule",
    "ObligationRule",
    "Predicate",
    "ProfileInputs",
    "ProposedObligation",
    "applies",
    "due_date_for",
    "due_dates",
    "load_catalog",
    "profile_from_rows",
    "profile_inputs",
    "propose",
]
