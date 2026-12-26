"""Server-defined measures. Money is converted from plan units only in the private API."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

AREAS = {
    "time": "Time saved",
    "customers": "New customers",
    "protection": "Data protection",
    "experience": "Customer experience",
    "reliability": "Reliability",
    "initiative": "Initiative",
}
TARGETS = {"usage", "contacts", "completion", "replies", "invitations", "passports"}
# A target the result must stay at or below. Every other target is a floor.
LOWER = {"contacts", "replies"}
# A target of two goals: the baseline, then a first and a higher goal worth one step each.
TIERED = {"passports"}
VERSION = "impact-2"
MAX_COUNT = 10**8
MAX_CURRENCY = 10**14


@dataclass(frozen=True)
class Rule:
    area: str
    title: str
    steps: tuple[tuple[int, int], ...]
    fields: dict[str, str]
    measure: str
    evidence: str
    example: str
    unit: str = ""

    @property
    def limit(self) -> int:
        return self.steps[-1][1]


SAMPLES = {"base_n": "Cases before", "n": "Cases now"}
RATES = {**SAMPLES, "before": "Matching cases before", "after": "Matching cases now"}
TESTED = {"n": "Items checked", "passed": "Items meeting the requirement"}
CHAIN = (
    "Trace the article, service, WhatsApp handoff and CRM record. Exclude tests, existing "
    "customers, duplicates, spam and reversals. Check the comparison period and attribution."
)
RULES = {
    "time": Rule(
        "time",
        "Net hours saved",
        ((20, 10), (40, 20), (60, 30)),
        {
            **SAMPLES,
            "before": "Total minutes before",
            "after": "Total minutes now",
            "overhead": "Extra work in minutes",
            "overlap": "Overlapping minutes",
        },
        "Compare time per task at today's volume. Subtract extra work and overlap.",
        "Check actual use, comparable tasks and time logs. Exclude gains from unrelated changes.",
        "Saving 55 hours reaches the second step.",
        "hours",
    ),
    "leads": Rule(
        "customers",
        "Extra qualified enquiries",
        ((10, 6), (25, 12)),
        {
            **RATES,
            "control_base_n": "Comparison visitors before",
            "control_n": "Comparison visitors now",
            "control_before": "Comparison enquiries before",
            "control_after": "Comparison enquiries now",
            "attributed": "Attributable qualified enquiries",
        },
        "Compare qualification rates at current volume. Subtract any improvement in a comparable group. Count only attributable enquiries.",
        CHAIN + " Use comparable eligible visitors and a measured comparison group.",
        "Ten extra qualified enquiries reach the first step. Page views alone earn nothing.",
        "enquiries",
    ),
    "paid": Rule(
        "customers",
        "New paying customers",
        ((5, 18),),
        {**RATES, "attributed": "Attributable first payments"},
        "Count attributable first payments after checking the baseline conversion rate.",
        CHAIN
        + " Match each new customer to a settled first invoice and a distinct payment benefit.",
        "Five eligible first payments add to the enquiry result.",
        "customers",
    ),
    "duplicates": Rule(
        "protection",
        "Fewer new CRM duplicates",
        ((80, 6),),
        RATES,
        "Compare the share of new entries that are duplicates. Measure the relative reduction.",
        "Check comparable CRM intake records before and after an authorised change.",
        "A fall from five duplicates per hundred entries to one is an 80% reduction.",
        "% fewer",
    ),
    "overwrites": Rule(
        "protection",
        "Stop incorrect document overwrites",
        ((1, 5),),
        RATES,
        "Show that prior errors fell to zero in a real sample.",
        "Compare document reads and field histories before and after the authorised fix.",
        "A sample with no previous errors cannot demonstrate elimination.",
    ),
    "stalls": Rule(
        "protection",
        "Paid cases without system delays",
        ((1, 5),),
        {
            "n": "Eligible payments observed for 24 hours",
            "late": "Cases delayed by the system beyond 24 hours",
        },
        "No eligible paid case stalled beyond 24 hours because of the system.",
        "Wait 24 hours after full payment. Check for delivery and closure of the same service "
        "within that time. For other cases, the owner must verify the cause independently.",
        "Payment can mark a case as in progress automatically. Its status alone cannot show when work began.",
    ),
    "integrity": Rule(
        "protection",
        "Resolve a recurring data issue",
        ((1, 4),),
        {
            "incidents": "Earlier occurrences",
            "n": "Follow-up cases checked",
            "recurrences": "Repeat failures after the fix",
        },
        "One lasting fix for a recurring issue, confirmed in later use.",
        "Check the repeated fault, authorisation, production fix and later records.",
        "A repeated link error stops after an approved correction.",
    ),
    "usage": Rule(
        "experience",
        "More useful portal visits",
        ((1, 5),),
        RATES,
        "Increase the share of eligible clients completing a meaningful task.",
        "Compare eligible clients and completed useful tasks with the agreed baseline.",
        "Opening a page without completing a task does not count.",
    ),
    "contacts": Rule(
        "experience",
        "Fewer repeat WhatsApp requests",
        ((1, 5),),
        RATES,
        "Reduce the share of cases with repeat questions about the same issue.",
        "Check comparable case groups and repeated contacts using the agreed definition.",
        "An unanswered question is not evidence of better service.",
    ),
    "replies": Rule(
        "experience",
        "Fewer client questions left waiting",
        ((1, 5),),
        RATES,
        "Reduce the share of WhatsApp client questions with no human reply within 4 hours.",
        "Count each client once per waiting question, across every linked team phone. "
        "An automatic reply never counts as a reply. Compare with the agreed baseline.",
        "An away message does not answer a question. A person has to.",
    ),
    "invitations": Rule(
        "experience",
        "More new clients invited to the portal",
        ((1, 5),),
        RATES,
        "Increase the share of clients with a new case and no portal account who are sent an invitation.",
        "Each client counts once, from the first new case of the period. The invitation must be created "
        "after that case opened and its email must be recorded as sent. A client invited before the case "
        "counts when invited again after it. A client with no email on file cannot be invited.",
        "A client whose case opens today and who is invited tomorrow counts. An invitation sent last month does not.",
    ),
    "passports": Rule(
        "protection",
        "Passports read correctly",
        ((1, 5), (2, 10)),
        {
            "base_n": "Clients before",
            "n": "Clients now",
            "before": "Passport read correctly before",
            "after": "Passport read correctly now",
        },
        "Increase the share of clients who uploaded a passport in the period whose passport is read and matches their card.",
        "Each active client who uploaded a passport counts once, however many they sent. It succeeds when "
        "any of them was read completely and its number, name, birth date and expiry equal the card. A "
        "client with no such reading yet, or whose readings carry no dates, waits until the period "
        "closes and then counts as not read.",
        "A blurred photo replaced by a clear one that is read correctly counts. A reading that cannot be checked does not.",
    ),
    "completion": Rule(
        "experience",
        "More online completions",
        ((1, 5),),
        RATES,
        "Increase the share of started online processes that are completed.",
        "Compare starts and completions on the same journey using the agreed baseline.",
        "Count completed submissions once, even if a page is reloaded.",
    ),
    "speed": Rule(
        "reliability",
        "Faster service",
        ((1, 5),),
        {
            **SAMPLES,
            "before": "Baseline duration in milliseconds",
            "after": "New duration in milliseconds",
        },
        "Demonstrate a measured reduction in duration under comparable conditions.",
        "Check production timing samples for the same task, device class, network and percentile.",
        "Compare the same client page before and after a change.",
    ),
    "workflows": Rule(
        "reliability",
        "Critical workflows checked",
        ((1, 5),),
        TESTED,
        "Verify every agreed critical journey in production.",
        "Check dated production results, including any fixes and successful retests.",
        "A passing build alone does not prove a journey works.",
    ),
    "reporting": Rule(
        "reliability",
        "Accurate reports and approvals",
        ((1, 5),),
        TESTED,
        "Confirm accurate reports and traceable decisions. Prompt disclosure never counts against you.",
        "Match reports and approval times to their sources. Include corrections.",
        "An incident reported promptly can pass this check.",
    ),
    "initiative": Rule(
        "initiative",
        "An idea put to use",
        ((1, 10),),
        {"n": "Observed real uses", "benefited": "Uses with a verified benefit"},
        "One self-initiated improvement used in practice with a verified benefit.",
        "Check who proposed it, evidence of adoption and independent feedback or measured benefit.",
        "A team uses a simpler workflow that prevents repeated mistakes.",
    ),
    "innovation": Rule(
        "award",
        "Innovation award",
        ((500, 20), (1000, 40), (2000, 80), (5000, 150), (10000, 300)),
        {
            "gross": "Annual incremental margin or realised savings (IDR)",
            "delivery": "Implementation costs (IDR)",
            "upkeep": "Annual upkeep (IDR)",
        },
        "Use one year of verified incremental margin or realised savings, less implementation and upkeep. Only the highest step applies.",
        "Check a full year's independent financial records and all costs. Confirm this is an extraordinary, unique benefit never credited elsewhere.",
        "A forecast alone cannot qualify. This one-off estimate stays outside the monthly limit.",
        "IDR",
    ),
}
# The monthly ceiling is agreed money, not the sum of whichever rows exist: a new row can never
# raise it. 120 units of the agreed unit (IDR 6,000,000 at 50,000).
MONTHLY_CAP = 120
# The extra step: it is earned when each of these measures stands at its highest step (the passports
# at their higher goal). It has no reading and no record of its own: it is computed from the six.
EXTRA_MEASURES = ("workflows", "passports", "invitations", "completion", "usage", "replies")
EXTRA_UNITS = 5


class EvidenceError(ValueError):
    """A safe message that never contains an input value."""


def _require(check: bool, message: str = "Check the counts against the sample sizes.") -> None:
    if not check:
        raise EvidenceError(message)


def _rate(hit: int, total: int) -> Fraction:
    _require(total > 0 and 0 <= hit <= total)
    return Fraction(hit, total)


def measured(key: str, v: dict[str, int], target: tuple[int, ...] | None) -> Fraction:
    """Measure without rounding up across a step. Empty samples are never zero failures."""
    r = RULES[key]
    _require(set(v) == set(r.fields), "Complete the evidence fields.")
    high = MAX_CURRENCY if key == "innovation" else MAX_COUNT
    _require(all(type(n) is int and 0 <= n <= high for n in v.values()))
    _require(v.get("n", 1) > 0 and v.get("base_n", 1) > 0, "Provide a real sample for each period.")
    if key == "innovation":
        return Fraction(v["gross"] - v["delivery"] - v["upkeep"])
    n = v["n"]
    if key == "time":
        _require(0 < v["before"] <= 1440 * v["base_n"] and 0 < v["after"] <= 1440 * n)
        net = Fraction(v["before"] * n, v["base_n"]) - v["after"] - v["overhead"] - v["overlap"]
        return net / 60
    if key == "speed":
        _require(min(v["before"], v["after"]) > 0)
        return Fraction(int(v["after"] < v["before"]))
    if key == "integrity":
        _require(v["incidents"] >= 2 and v["recurrences"] <= n)
        return Fraction(int(v["recurrences"] == 0))
    if key == "stalls":
        _require(v["late"] <= n)
        return Fraction(int(v["late"] == 0))
    if key == "initiative":
        _require(v["benefited"] <= n)
        return Fraction(int(v["benefited"] > 0))
    if key in {"workflows", "reporting"}:
        _require(v["passed"] <= n)
        return Fraction(int(v["passed"] == n))
    before = _rate(v["before"], v["base_n"])
    after = _rate(v["after"], n)
    if key in TARGETS:
        _require(target is not None, "Agree a baseline and target before submitting.")
        assert target is not None
        _base, *goals = target
        _require(
            len(goals) == (2 if key in TIERED else 1),
            "Agree a baseline and target before submitting.",
        )
        # The baseline of the agreement is a fixed number that its confirmation binds. The live recount
        # of the earlier period still moves (a case is cancelled, a row corrected): it is shown, never
        # compared, so it can neither stop a measure nor change its amount.
        if key in TIERED:
            return Fraction(sum(after * 10000 >= goal for goal in goals))
        goal = goals[0]
        return Fraction(int(after * 10000 <= goal if key in LOWER else after * 10000 >= goal))
    if key in {"duplicates", "overwrites"}:
        _require(before > 0, "A measured baseline with previous errors is required.")
        return (before - after) * 100 / before if key == "duplicates" else Fraction(int(after == 0))
    _require(0 <= v["attributed"] <= v["after"])
    if key == "paid":
        return Fraction(v["attributed"])
    if key != "leads":
        raise EvidenceError("Unknown measure.")
    change = _rate(v["control_after"], v["control_n"]) - _rate(
        v["control_before"], v["control_base_n"]
    )
    return min(Fraction(v["attributed"]), (after - before - max(Fraction(), change)) * n)


def extra_reached(estimates: dict[str, int], unit: int) -> bool:
    """Every one of the six measures at its highest step. A missing or lower one is no extra."""
    return all(estimates.get(k) == RULES[k].limit * unit for k in EXTRA_MEASURES)


def month_total(estimates: dict[str, int], unit: int) -> int:
    """The month's total as the statement shows it: each area clamped, the extra step, the ceiling."""
    total = EXTRA_UNITS * unit if extra_reached(estimates, unit) else 0
    for name in AREAS:
        cap = sum(r.limit for r in RULES.values() if r.area == name) * unit
        total += min(cap, sum(v for k, v in estimates.items() if RULES[k].area == name))
    return min(total, MONTHLY_CAP * unit)


def steps(key: str, unit: int) -> list[tuple[int, int]]:
    scale = unit if key == "innovation" else 1
    return [(threshold * scale, units * unit) for threshold, units in RULES[key].steps]


def calculate(
    key: str, values: dict[str, int], unit: int, target: tuple[int, ...] | None = None
) -> tuple[int, int | float]:
    value = measured(key, values, target)
    estimate = max(
        (amount for threshold, amount in steps(key, unit) if value >= threshold), default=0
    )
    # Show at most two decimals. Never display a higher tier than the one actually reached.
    return estimate, (value.numerator if value.denominator == 1 else (value * 100 // 1) / 100)
