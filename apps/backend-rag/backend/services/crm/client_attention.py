"""Client "needs attention" list for the kita client card.

Pure module: no I/O, no DB, no clock (``today`` is injectable). The profile
endpoint feeds it rows it already fetched and returns the result as two
ADDITIVE keys (``attention`` / ``attention_stats``) next to the legacy
``expiry_alerts`` / ``stats`` that come from the ``client_expiry_alerts_view``
SQL view (same 8/12-month thresholds for everything, no supersession, deleted
documents counted, family items hardcoded as "visa").

Owner's rules (decided 2026-11-03), per PERSON (the client + each family
member):

* Documents that are deleted, archived or rejected never count.
* Immigration documents (stay permits, visit visas, EPO) supersede each other:
  a client never holds two permits at once, so one given later replaces the one
  before it, even when it ends earlier (a KITAS after a D12). Of those that
  nothing surely replaced, only the one that ends last is live
  (``live_permit``); the others produce no item. A visit visa does not replace
  another, as long as its own stamp is on file (``takes_over`` has the other
  case). ITK stamps are not part of that race.
* A limited-stay e-visa prints the last day to ENTER, 90 days after its issue.
  That day is never the end of a stay: it produces no item and hides none
  (2 January 2027).
* A visit visa whose ITK stamp is not on file says the last day to enter too. Given
  in the last 90 days of a stay, it is for after that stay, which goes on until its
  end. Given earlier, it replaces that stay like any other permit.
* When the reader of documents declares the kind of permit, that kind wins.
* Stay permit (KITAS/KITAP): ``urgent`` at <= 90 days, ``expired`` at <= 0.
* Visit visa: an item also when it is far; its date is the expiry of the ITK stamp that
  extends it. Without that stamp the item has ``note: "itk_missing"`` and the last day to
  enter: staff ask for the stamp, and the client is told no date (owner, 2 January 2027,
  in the place of the rule of 3 November; ``stay_dates``).
* Passport: only the latest per person; ``urgent`` at <= 240 days, its last valid day
  included, ``expired`` from the day after (2026-12-26, as the client portal says it).
* LKPM windows and SPT deadlines for tax clients. ``overdue`` is time-boxed
  (owner, no noise): only the 30 days after the LKPM window closes or the SPT
  deadline passes, then no item (LKPM: until the next countdown begins). LKPM
  ``overdue`` also needs the company to TRACK LKPM on kita: a filed report
  (submitted/approved, oss_submitted or a receipt) whose window closed within
  the last 12 months; untracked companies get countdown/open/done only.
  Every linked company of a tax client owes its window, with or without a
  report on kita; a client-level report counts for the only linked company.

The permit taxonomy is NOT redefined here: ``permit_label.resolve_permit_label``
supplies the family / index, this module only maps that onto the owner's
buckets (stay / visit / itk / epo / entry / other) and adds the few keywords
the taxonomy has no family for (VOA, B211, EPO).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from backend.services.crm.documents import is_client_document_date
from backend.services.crm.permit_label import (
    FAMILY_EVISA,
    FAMILY_ITK,
    FAMILY_KITAP,
    FAMILY_KITAS,
    FAMILY_MERP,
    normalize_permit_title,
    permit_families,
    resolve_permit_label,
)

if TYPE_CHECKING:
    from backend.services.crm.stay_dates import StayDate

WITA = ZoneInfo("Asia/Makassar")

# Thresholds (days)
STAY_URGENT_DAYS = 90
VISIT_URGENT_DAYS = 14
PASSPORT_URGENT_DAYS = 240
LKPM_COUNTDOWN_DAYS = 10
SPT_COUNTDOWN_DAYS = 30
SPT_URGENT_DAYS = 10
OVERDUE_DAYS = 30

SPT_PERSONAL_DEADLINE = (3, 31)
SPT_COMPANY_DEADLINE = (4, 30)

# Classification buckets
STAY = "stay"
VISIT = "visit"
ITK = "itk"
EPO = "epo"
ENTRY = "entry"  # a limited-stay e-visa: its date is the last day to enter

_STATE_ORDER = {
    "expired": 0,
    "overdue": 1,
    "urgent": 2,
    "open": 3,
    "upcoming": 4,
    "done": 5,
}

_GENERIC_TYPES = {"visa", "misc_document", "other", "document", "immigration_document"}

_ITK_RE = re.compile(r"\be?itk(?=\b|[0-9])|visit stay|izin tinggal kunjungan")
_EPO_RE = re.compile(r"\bepo\b|exit permit only")
# A file that the team named as the closing of the stay ("20260821 EPO - ...", "TSP - ...").
_CLOSING_FILE_RE = re.compile(r"^[\d_\s-]*(?:epo|tsp)(?![a-z])", re.IGNORECASE)
# "Must be used before": issue + 90 days, counted with or without the first day. Of the limited
# stays on file only e-visas are that short; the next one lasts 96 days and is an exit.
_ENTRY_DEADLINE_DAYS = frozenset({89, 90})
# An exit is given for some days. With no issue date it was given at most this long before its day.
_DAYS_TO_LEAVE = timedelta(days=30)
VISIT_LABEL = "Visit visa"
# What the reader of documents declares (``permit_kind``). "imk" and "evisa" have their own branch.
_DECLARED = {"itk": (ITK, "ITK"), "itas": (STAY, "KITAS"), "itap": (STAY, "KITAP")}
_LIMITED_STAY_RE = re.compile(r"limited stay|tinggal\s+terbatas|\bvtt\b", re.IGNORECASE)
_VISIT_TITLE = r"\be?-?voa\b|visa on arrival|visa kunjungan|visit visa|visitor visa"
_VISIT_RE = re.compile(_VISIT_TITLE + r"|\bb[\s-]?211")
_INDEX_RE = re.compile(r"^[A-E]\d")


def today_wita() -> date:
    return datetime.now(WITA).date()


def _as_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value if is_client_document_date(value) else None
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value[:10])
            return parsed if is_client_document_date(parsed) else None
        except ValueError:
            return None
    return None


def _ts(value: Any) -> float:
    """Upload time as a sortable number; missing sorts oldest."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.timestamp()
    return float("-inf")


def classify_immigration(
    document_type: str | None,
    visa_text: str | None,
    catalogue: Mapping[str, str] | None = None,
) -> tuple[str, str, str | None] | None:
    """Return ``(bucket, label, code)`` or ``None`` for a non-immigration item.

    ``visa_text`` is the OCR ``visa_type`` (documents) or ``current_visa_type``
    (family members). It is only consulted when ``document_type`` is generic or
    itself classifies, so an RPTKA that quotes a KITAS number stays "other".
    """
    dt = str(document_type or "").strip().lower()
    dt_probe = dt.replace("_", " ")
    text = str(visa_text or "").strip().lower()
    trust_text = dt in _GENERIC_TYPES or not dt
    probe = normalize_permit_title(f"{dt_probe} {text}" if trust_text else dt_probe)

    # Only the OCR-text path needs a synthetic raw_response for the taxonomy.
    ocr = {"raw_response": {"visa_type": visa_text}} if visa_text else None
    permit = resolve_permit_label(dt or "visa", ocr, catalogue=catalogue)
    family = permit["permit_family"] if permit else None
    code = permit["permit_code"] if permit else None
    code = code if code and _INDEX_RE.match(code) else None

    if _EPO_RE.search(probe):
        return EPO, "EPO", None
    if family == FAMILY_MERP:
        # A re-entry index alone supplies no stay date. A combined title
        # still carries the explicit stay or visit, even when MERP displays first.
        titles = permit_families(probe) - {FAMILY_MERP}
        if not titles and not re.search(_VISIT_TITLE, probe):
            return None
        family = next(
            (f for f in (FAMILY_KITAP, FAMILY_KITAS, FAMILY_ITK, FAMILY_EVISA) if f in titles),
            None,
        )
    # The taxonomy files "visit visa" under ITK; the owner's VISIT bucket wins
    # unless the text names the stay stamp itself.
    if _ITK_RE.search(probe) or (family == FAMILY_ITK and not _VISIT_RE.search(probe)):
        return ITK, "ITK", code
    if family == FAMILY_KITAP:
        return STAY, "KITAP", code
    if family == FAMILY_KITAS:
        return STAY, "KITAS", code
    if _VISIT_RE.search(probe):
        return VISIT, VISIT_LABEL, code
    if permit is None:
        return None
    if code and code[0] == "E":
        return STAY, "KITAS", code
    if code:
        return VISIT, VISIT_LABEL, code
    if family == FAMILY_EVISA:
        return VISIT, VISIT_LABEL, None
    return None


@dataclass
class _Imm:
    bucket: str
    label: str
    code: str | None
    expiry: date
    issue: date | None
    uploaded: float
    document_id: int | None


def classify_document(
    doc: Mapping[str, Any], catalogue: Mapping[str, str] | None = None
) -> tuple[str, str, str | None] | None:
    """``classify_immigration`` for a whole document: its file name and its two dates count too."""
    text, kind = _visa_text(doc), _read(doc).get("permit_kind")
    if kind == "imk":  # the reader of documents says so: a re-entry permit, whatever index it has
        return None
    cls = classify_immigration(doc.get("document_type"), text, catalogue)
    if kind in _DECLARED:
        return (*_DECLARED[kind], cls[2] if cls else None)
    filed = str(doc.get("document_type") or "").lower() in ("visa", "immigration_document")
    if not kind and (cls or filed) and _CLOSING_FILE_RE.match(str(doc.get("file_name") or "")):
        return EPO, "EPO", None
    issue, expiry = _as_date(doc.get("issue_date")), _as_date(doc.get("expiry_date"))
    days = (expiry - issue).days if issue and expiry else None
    to_enter = kind == "evisa" or (not kind and days in _ENTRY_DEADLINE_DAYS)
    limited = bool(_LIMITED_STAY_RE.search(text or ""))
    if cls is None:
        # "VTT" alone is no title of a permit: it can say a last day to enter, never a stay.
        return (ENTRY, "KITAS", None) if filed and limited and to_enter else None
    bucket, label, code = cls
    if bucket == VISIT and limited:
        bucket, label = STAY, "KITAS"  # filed as an e-visa, read as a limited stay
    return (ENTRY if bucket == STAY and to_enter else bucket), label, code


def read_immigration(
    doc: Mapping[str, Any], catalogue: Mapping[str, str] | None = None
) -> _Imm | None:
    """What one dated document says of the stay, or None when it says nothing.

    The reader of documents keeps the last day to enter of an e-visa in a field of its own, and
    leaves the expiry empty.
    """
    expiry = _as_date(doc.get("expiry_date"))
    cls = classify_document(doc, catalogue)
    if expiry is None and cls and cls[0] in (ENTRY, VISIT):
        expiry = _as_date(_read(doc).get("entry_deadline"))
    if expiry is None or cls is None:
        return None
    issue = _as_date(doc.get("issue_date"))
    if issue and (issue > expiry or (issue == expiry and cls[0] != EPO)):
        issue = None  # misread: no stay lasts zero days, only the days given to leave can
    return _Imm(*cls, expiry, issue, _ts(doc.get("created_at")), doc.get("id"))


def given_on(paper: _Imm) -> date:
    """The day a paper was given. With no issue date, the last day on which it can have been."""
    if paper.issue:
        return paper.issue
    if paper.uploaded == float("-inf"):
        return paper.expiry
    return min(paper.expiry, datetime.fromtimestamp(paper.uploaded, WITA).date())


def given_after(new: _Imm, old: _Imm) -> bool:
    """``new`` was surely given after ``old``. On one day the exit comes before a new permit."""
    first = new.issue
    if first is None and new.bucket == EPO:
        first = given_on(new) - _DAYS_TO_LEAVE
    if first is None:
        return False  # a permit with no issue date may be older
    return first > given_on(old) or (first == given_on(old) and old.bucket == EPO != new.bucket)


def live_permit(immigration: Sequence[_Imm]) -> _Imm | None:
    """The permit or the exit that speaks for the person; ITK stamps only extend it.

    Nobody has two permits: of the papers that no other one surely replaced, it is the one that ends
    last. A visit visa does not replace another: one for many entries outlives each visit. An e-visa
    still to enter with is none of them.
    """
    pool = [i for i in immigration if i.bucket in (STAY, VISIT, EPO)]
    left = [i for i in pool if not any(_replaces(new, i) for new in pool)]
    return max(
        left,
        key=lambda i: (i.expiry, i.issue or date.min, i.uploaded, i.bucket == STAY),
        default=None,
    )


def _replaces(new: _Imm, old: _Imm) -> bool:
    return not new.bucket == old.bucket == VISIT and given_after(new, old)


def to_enter_with(immigration: Sequence[_Imm]) -> list[_Imm]:
    """The visas that no permit followed: the person can have entered with one, or still can."""
    permits = [i for i in immigration if i.bucket in (STAY, VISIT)]
    return [
        i for i in immigration if i.bucket == ENTRY and not any(given_after(p, i) for p in permits)
    ]


def stamp_of(visit: _Imm, immigration: Sequence[_Imm]) -> _Imm | None:
    """The stamp (ITK) that sets the end of a visit. None when it is not on file."""
    # The authorized stay of a visit visa ends with its ITK, not with the e-Visa's validity
    # (Permenkumham 29/2021 art. 2), so an ITK issued (or, without issue dates, uploaded) after the
    # permit sets the date even when it ends earlier: that stay is over.
    # A visa can be filed twice: the stamp of one copy is the stamp of the other.
    copies = [i for i in immigration if i.bucket == VISIT and i.expiry == visit.expiry]
    candidates = []
    for visa, itk in ((v, i) for v in copies for i in immigration if i.bucket == ITK):
        if visa.issue is not None and itk.issue is not None:
            ok = itk.issue >= visa.issue
        elif visa.uploaded not in (float("-inf"), itk.uploaded):
            # A stamp that ended before the issue of the permit is of an earlier stay.
            ok = itk.uploaded > visa.uploaded and itk.expiry > (visa.issue or date.min)
        else:
            # A permit read from the family member's own fields has no issue or
            # upload time, or those of the stamp it was copied from, so nothing
            # orders the two: an ITK is taken as its extension only when it runs
            # at least to the permit's end.
            ok = itk.expiry >= visa.expiry
        if ok:
            candidates.append(itk)
    return max(candidates, key=lambda i: (i.expiry, i.issue or date.min, i.uploaded), default=None)


def says_the_end(live: _Imm, immigration: Sequence[_Imm]) -> _Imm:
    """The paper with the last day of this stay: the stamp of a visit, else the permit itself."""
    return (stamp_of(live, immigration) if live.bucket == VISIT else None) or live


def visits_to_come(immigration: Sequence[_Imm]) -> list[_Imm]:
    """The same papers, where a visit visa whose stamp is not on file says the last day to enter, like
    the e-visa of a KITAS: nobody knows when the person came in with it (owner, 2 January 2027)."""
    return [
        replace(i, bucket=ENTRY) if i.bucket == VISIT and stamp_of(i, immigration) is None else i
        for i in immigration
    ]


def takes_over(visa: _Imm, stay: _Imm, end: date, today: date) -> bool:
    """``stay`` ends on ``end``: does the visa to enter with speak in its place?

    The e-visa of a KITAS does while the person can still enter and the stay is over. A visit visa
    does for good, also when its last day to enter is past, in two cases. It was given before the
    last 90 days of the stay: nobody has two permits, so the person had left that stay. Or the stay
    is over and the person could still enter after it: the stamp of that visit is missing.
    """
    if visa.label != VISIT_LABEL:
        return end < today <= visa.expiry
    had_left = end - given_on(visa) > timedelta(days=STAY_URGENT_DAYS)
    return (given_after(visa, stay) and had_left) or end < min(today, visa.expiry)


def _days(target: date, today: date) -> int:
    return (target - today).days


def _item(
    kind: str,
    subject: str,
    subject_id: int | None,
    subject_name: str | None,
    label: str,
    state: str,
    *,
    code: str | None = None,
    date_: date | None = None,
    opens_on: date | None = None,
    days: int | None = None,
    note: str | None = None,
    document_id: int | None = None,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "subject": subject,
        "subject_id": subject_id,
        "subject_name": subject_name,
        "label": label,
        "code": code,
        "state": state,
        "date": date_.isoformat() if date_ else None,
        "opens_on": opens_on.isoformat() if opens_on else None,
        "days": days,
        "note": note,
        "document_id": document_id,
    }


def _usable(doc: Mapping[str, Any]) -> bool:
    return (
        doc.get("deleted_at") is None
        and not doc.get("is_archived")
        and str(doc.get("status") or "").lower() not in {"rejected", "deleted"}
    )


def _read(doc: Mapping[str, Any]) -> Mapping[str, Any]:
    """What was read on the paper."""
    ocr = doc.get("ocr_extracted_data")
    raw = ocr.get("raw_response") if isinstance(ocr, dict) else None
    return raw if isinstance(raw, dict) else {}


def _visa_text(doc: Mapping[str, Any]) -> str | None:
    text = _read(doc).get("visa_type")
    return str(text) if text else None


def _person_permit_items(
    subject: str,
    subject_id: int | None,
    name: str | None,
    immigration: list[_Imm],
    today: date,
) -> list[dict[str, Any]]:
    live = live_permit(immigration)
    if live is None or live.bucket == EPO:
        return []
    here = live_permit(visits_to_come(immigration))
    if here and here.bucket != EPO:
        end = says_the_end(here, immigration).expiry
        if not takes_over(live, here, end, today):
            live = here  # the visit visa is for the next trip

    if live.bucket == STAY:
        days = _days(live.expiry, today)
        if days <= 0:
            state = "expired"
        elif days <= STAY_URGENT_DAYS:
            state = "urgent"
        else:
            return []
        return [
            _item(
                "permit",
                subject,
                subject_id,
                name,
                live.label,
                state,
                code=live.code,
                date_=live.expiry,
                days=days,
                document_id=live.document_id,
            )
        ]

    if itk := stamp_of(live, immigration):
        target, note, doc_id = itk.expiry, None, itk.document_id
    else:
        target, note, doc_id = live.expiry, "itk_missing", live.document_id
    days = _days(target, today)
    state = "expired" if days <= 0 else "urgent" if days <= VISIT_URGENT_DAYS else "upcoming"
    return [
        _item(
            "permit",
            subject,
            subject_id,
            name,
            live.label,
            state,
            code=live.code,
            date_=target,
            days=days,
            note=note,
            document_id=doc_id,
        )
    ]


def _passport_item(
    subject: str,
    subject_id: int | None,
    name: str | None,
    field_expiry: date | None,
    docs: list[Mapping[str, Any]],
    today: date,
) -> dict[str, Any] | None:
    cands: list[tuple[date, float, int | None]] = []
    if field_expiry:
        cands.append((field_expiry, float("-inf"), None))
    for d in docs:
        exp = _as_date(d.get("expiry_date"))
        if exp:
            cands.append((exp, _ts(d.get("created_at")), d.get("id")))
    if not cands:
        return None
    # Dedupe: the same expiry from the person's field and a document is one
    # passport; the document (carries an id) wins the tie.
    exp, _, doc_id = max(cands, key=lambda c: (c[0], c[2] is not None, c[1]))
    days = _days(exp, today)
    if days < 0:
        state = "expired"
    elif days <= PASSPORT_URGENT_DAYS:
        state = "urgent"
    else:
        return None
    return _item(
        "passport",
        subject,
        subject_id,
        name,
        "Passport",
        state,
        date_=exp,
        days=days,
        document_id=doc_id,
    )


def _quarter_window(quarter: str, year: int) -> tuple[date, date] | None:
    # Here, not above: the compliance package reads the stay dates, which read this module.
    from backend.services.compliance.lkpm_service import quarter_deadline

    close = quarter_deadline(quarter, year)
    return (close.replace(day=1), close) if close else None


def _lkpm_filed(r: Mapping[str, Any]) -> bool:
    return (
        str(r.get("status") or "").lower() in {"submitted", "approved"}
        or bool(r.get("oss_submitted"))
        or bool(r.get("has_receipts"))
    )


def _filed_recently(r: Mapping[str, Any], today: date) -> bool:
    window = _quarter_window(str(r.get("quarter") or "").upper(), r.get("year") or 0)
    return bool(window) and window[1] >= today - timedelta(days=365)


def _lkpm_items(
    company_names: Mapping[int | None, str | None],
    reports: Sequence[Mapping[str, Any]],
    today: date,
    owing: Sequence[int],
) -> list[dict[str, Any]]:
    # Every company in ``owing`` gets its window even with no report on kita;
    # a client-level report (company_id NULL) belongs to the only linked
    # company when there is exactly one, else it keeps its own group.
    by_company: dict[int | None, list[Mapping[str, Any]]] = {cid: [] for cid in owing}
    sole = next(iter(company_names)) if len(company_names) == 1 else None
    for r in reports:
        cid = r.get("company_id")
        if cid is None and sole is not None:
            cid = sole
        by_company.setdefault(cid, []).append(r)

    items: list[dict[str, Any]] = []
    for company_id, rows in by_company.items():
        # Contiguous periods: [opens - 10d, next quarter's opens - 10d).
        spans = []
        for year in (today.year - 1, today.year, today.year + 1):
            for quarter in ("Q1", "Q2", "Q3", "Q4"):
                w = _quarter_window(quarter, year)
                if w:
                    spans.append((w[0], w[1], quarter, year))
        spans.sort()
        countdown = timedelta(days=LKPM_COUNTDOWN_DAYS)
        chosen = None
        for idx, (opens, close, quarter, year) in enumerate(spans[:-1]):
            if opens - countdown <= today < spans[idx + 1][0] - countdown:
                chosen = (opens, close, quarter, year)
                break
        if not chosen:
            continue
        opens, close, quarter, year = chosen
        done = any(
            str(r.get("quarter") or "").upper() == quarter
            and r.get("year") == year
            and _lkpm_filed(r)
            for r in rows
        )
        # Only companies that TRACK LKPM on kita (a filed report whose window
        # closed within the last 12 months) can be overdue.
        tracked = any(_lkpm_filed(r) and _filed_recently(r, today) for r in rows)
        label = f"LKPM {quarter} {year}"
        name = company_names.get(company_id)
        common = {"code": None, "date_": close}
        if today > close:
            if done or not tracked or today > close + timedelta(days=OVERDUE_DAYS):
                continue
            state, days, opens_on = "overdue", _days(close, today), None
        elif today >= opens:
            state, days, opens_on = ("done" if done else "open"), _days(close, today), None
        else:
            state = "done" if done else "upcoming"
            days = _days(opens, today)
            opens_on = None if done else opens
            if done:
                days = _days(close, today)
        items.append(
            _item(
                "lkpm",
                "company",
                company_id,
                name,
                label,
                state,
                opens_on=opens_on,
                days=days,
                **common,
            )
        )
    return items


def _spt_item(
    kind: str,
    subject: str,
    subject_id: int | None,
    name: str | None,
    label_prefix: str,
    deadline_md: tuple[int, int],
    have_doc: bool,
    today: date,
) -> dict[str, Any] | None:
    fiscal_year = today.year - 1
    deadline = date(today.year, *deadline_md)
    if not (deadline - timedelta(days=SPT_COUNTDOWN_DAYS) <= today <= date(today.year, 12, 31)):
        return None
    days = _days(deadline, today)
    if have_doc:
        state = "done"
    elif days < 0:
        if days < -OVERDUE_DAYS:
            return None
        state = "overdue"
    elif days <= SPT_URGENT_DAYS:
        state = "urgent"
    else:
        state = "upcoming"
    return _item(
        kind,
        subject,
        subject_id,
        name,
        f"{label_prefix} {fiscal_year}",
        state,
        date_=deadline,
        days=days,
    )


# company_documents.document_type values that prove a company's annual SPT:
# the return itself, or its electronic receipt (BPE).
COMPANY_SPT_DOCUMENT_TYPES = frozenset({"spt", "spt_badan", "spt_tahunan_badan", "bpe_spt_badan"})


def build_client_attention(
    *,
    client: Mapping[str, Any],
    family_members: Sequence[Mapping[str, Any]],
    documents: Sequence[Mapping[str, Any]],
    company_links: Sequence[Mapping[str, Any]],
    lkpm_reports: Sequence[Mapping[str, Any]],
    company_documents: Sequence[Mapping[str, Any]] = (),
    catalogue: Mapping[str, str] | None = None,
    today: date | None = None,
    stay: StayDate | None = None,
    relative_stays: Mapping[int, StayDate] | None = None,
) -> dict[str, Any]:
    """Build ``{"attention": [...], "attention_stats": {...}}`` for one client.

    ``stay`` is the answer of ``stay_dates`` for the client in person, ``relative_stays`` its answers
    for the relatives, by their id. With an answer the permit item of that person tells that day and
    no other. When no day is true there is none, but for the request of the stamp that a visit visa
    is waiting for.

    ``documents`` rows carry ``document_type``, ``file_name``, ``status``, ``expiry_date``,
    ``issue_date``, ``fiscal_year``, ``family_member_id``, ``created_at``,
    ``deleted_at``, ``is_archived`` and the raw ``ocr_extracted_data``.
    ``lkpm_reports`` rows carry ``company_id``, ``quarter``, ``year``,
    ``status``, ``oss_submitted`` and ``has_receipts``.
    """
    today = today or today_wita()
    docs = [d for d in documents if _usable(d)]
    items: list[dict[str, Any]] = []

    persons: list[tuple[str, int | None, str | None, int | None, Mapping[str, Any]]] = [
        ("client", None, client.get("full_name"), None, client)
    ]
    for fm in family_members:
        persons.append(("family_member", fm.get("id"), fm.get("full_name"), fm.get("id"), fm))

    for subject, subject_id, name, fm_id, row in persons:
        mine = [d for d in docs if (d.get("family_member_id") or None) == fm_id]
        immigration = [i for i in (read_immigration(d, catalogue) for d in mine) if i]
        if subject == "family_member":
            exp = _as_date(row.get("visa_expiry"))
            cls = classify_immigration("visa", row.get("current_visa_type"), catalogue)
            # A field that repeats the day of a paper was copied from it: the paper speaks, or the
            # one that replaced it. A stamp says no permit, so the field does, as old as the stamp,
            # also beside an e-visa with the same last day to enter.
            same = [i for i in immigration if i.expiry == exp]
            stamps = [i for i in same if i.bucket == ITK]
            copied = any(i.bucket != ENTRY or not stamps for i in same if i.bucket != ITK)
            if exp and cls and not copied:
                given = [(i.issue, i.uploaded) for i in stamps] or [(None, _ts(None))]
                issue, uploaded = max(given, key=lambda g: (g[0] or date.min, g[1]))
                immigration.append(_Imm(cls[0], cls[1], cls[2], exp, issue, uploaded, None))
        permit = _person_permit_items(subject, subject_id, name, immigration, today)
        answer = stay if subject == "client" else (relative_stays or {}).get(fm_id)
        if answer is not None:
            no_stamp = answer.state == "entry" and answer.label == VISIT_LABEL
            day = answer.old_date if no_stamp else answer.end
            permit = [
                i
                for i in permit
                if day and i["date"] == day.isoformat() and i["document_id"] == answer.document_id
            ]
            # A date typed on a relative has its type, so it was judged above: a KITAS that is far
            # has no item, and is not to be asked again with no type.
            typed = answer.document_id is None and any(
                i.document_id is None and i.expiry == day for i in immigration
            )
            if day and not permit and not typed:  # the card says it, or a paper not read here
                bucket = STAY if answer.label in ("KITAS", "KITAP") else VISIT
                label = answer.label or "Stay permit"
                said = _Imm(bucket, label, None, day, None, float("-inf"), answer.document_id)
                permit = _person_permit_items(subject, subject_id, name, [said], today)
                for item in permit:
                    item["note"] = "itk_missing" if no_stamp else None
        items += permit

        passports = [d for d in mine if str(d.get("document_type") or "").lower() == "passport"]
        p = _passport_item(
            subject, subject_id, name, _as_date(row.get("passport_expiry")), passports, today
        )
        if p:
            items.append(p)

    company_names = {
        cl.get("company_id"): cl.get("company_name")
        for cl in company_links
        if cl.get("company_id") is not None
    }
    lkpm_rows = list(lkpm_reports)
    is_tax_client = bool(str(client.get("tax_consultant") or "").strip()) or bool(lkpm_rows)
    # A tax client's linked companies all owe LKPM, reported on kita or not.
    owing = list(company_names) if is_tax_client else []
    items += _lkpm_items(company_names, lkpm_rows, today, owing)

    if is_tax_client:
        fiscal_year = today.year - 1
        client_docs = [d for d in docs if not d.get("family_member_id")]

        def has_spt(doc_type: str) -> bool:
            return any(
                str(d.get("document_type") or "").lower() == doc_type
                and d.get("fiscal_year") == fiscal_year
                for d in client_docs
            )

        spt_p = _spt_item(
            "spt_personal",
            "client",
            None,
            client.get("full_name"),
            "SPT personal",
            SPT_PERSONAL_DEADLINE,
            has_spt("spt_personal"),
            today,
        )
        if spt_p:
            items.append(spt_p)
        # A company's SPT is done only on evidence for THAT company: an SPT row in
        # company_documents for the fiscal year. A client-level "spt" document
        # names no company, so it can stand for one only when the client has
        # exactly one linked company; with two or more it would close the alarm
        # of a company that never filed.
        filed_companies = {
            cd.get("company_id")
            for cd in company_documents
            if str(cd.get("document_type") or "").lower() in COMPANY_SPT_DOCUMENT_TYPES
            and cd.get("fiscal_year") == fiscal_year
        }
        client_level_spt = has_spt("spt") and len(company_links) == 1
        for cl in company_links:
            company_done = client_level_spt or cl.get("company_id") in filed_companies
            spt_c = _spt_item(
                "spt_company",
                "company",
                cl.get("company_id"),
                cl.get("company_name"),
                "SPT company",
                SPT_COMPANY_DEADLINE,
                company_done,
                today,
            )
            if spt_c:
                items.append(spt_c)

    items.sort(
        key=lambda i: (
            _STATE_ORDER[i["state"]],
            i["days"] if i["days"] is not None else 10**9,
        )
    )
    count = {s: sum(1 for i in items if i["state"] == s) for s in _STATE_ORDER}
    stats = {
        "expired": count["expired"] + count["overdue"],
        "urgent": count["urgent"] + count["open"],
        "upcoming": count["upcoming"],
        "done": count["done"],
    }
    return {"attention": items, "attention_stats": stats}
