"""Interview-walk decisiveness census: what the PUBLIC funnel actually answers.

``test_gold_coverage_floor.py`` proves the pack can support a product when
every fact arrives. This file proves the opposite half, and it is the half
the user lives in: replay the **185 real interview walks** — every distinct
path through ``flow.ts``'s two-arm spine and ``getCategoryQuestionIds``'
eleven categories, each answered through the real ``fact-mapper.ts`` —
against the highest signed PRODUCTION pack, and pin the outcome census.
Current ENGINE census (E23V-DEFECT, mission seq-22, 2026-09-15), on signed
seq-20: **1 HUMAN_REVIEW_REQUIRED / 2 NEEDS_INPUT / 17 NO_SUPPORTED_PATH /
92 SUPPORTED_CANDIDATES** (W-VO-E's 94-walk figure was 76; W-VO-Q's 111-walk
figure was 16 NO_SUPPORTED_PATH); on signed seq-21 **1 / 1 / 17 / 93**; on
the seq-22 fold that actually CURES the E23V defect (``fold_pack_seq22.py``),
now carrying D23 "OPTION B-STUDIO" (2026-09-16) — the highest candidate
source above signed seq-20 today, seq-21 having been signed (2026-09-15) but
stopped before ACTIVATION, its bundle never entering this repo — **3 / 1 /
14 / 94** — the pins are kept per candidate/signed sequence
(``EXPECTED_OUTCOME_BY_SEQUENCE``), so the census stays green on both sides
of a signature. The FUNNEL
census the applicant actually meets is the second column of the table under
"THE DISCLOSURE-FLAG LAYER" below. The paragraphs below are the historical
record of how it got here, each keeping the count that was true when it was
written.

W-VO-E adds a THIRD question to the two this file already answered ("where
does each walk end" and "what does the applicant meet"): **which products
can the interview name at all.** Twelve of the 29 products carrying a
SUPPORT rule in the signed pack were named by ZERO of the 84 walks — a gap
no test in the repository could see, because a census grades the walks that
exist and a coverage floor grades the pack, and neither notices a product
the funnel never offers. ``test_every_support_bearing_product_is_named_by_
some_walk`` reads the universe from the COMPILED pack (not from a list
maintained here) and fails when a SUPPORT-bearing product is named on no
walk; ``UNREACHABLE_BY_RULING`` is the one documented, self-invalidating
excuse table. Eleven of the twelve needed NO tree change — only new answers
to questions ``tree.ts`` already asks — and the twelfth (BRIDGING) is
unreachable by ruling, not by accident. ENGINE-named distinct products:
**17 -> 28**; public ones **17 -> 27** (E31E is named at engine level and
held by the minor-privacy adapter at public level — see
``PRIVACY_HELD_WALKS``).

Measured 2026-09-07 on ``rulepack-prod-020.signed.json``, with PR-3's
interview on top and PR-5's age dimension on top of that: **2 NEEDS_INPUT /
10 NO_SUPPORTED_PATH / 55 SUPPORTED_CANDIDATES — at ENGINE level, with no
disclosure flags supplied.** That qualifier is load-bearing and is spelled
out under "WHAT THIS CENSUS DOES NOT SEE" below; 55 is not the number of
applicants who see a recommendation without human review. Almost no walk
asks the applicant for a fact the interview has no question for any more —
the two exceptions are PR-5's own, and the module carries their allowlist
rows below
(research/visa/2026-09-06-visa-oracle-decisiveness-investigation.md §1-§2).

Four hops got here, and this file has been re-derived at each one — never
hand-edited:

1. **seq-19 → seq-20 (the signed fold, #5867): 36/0/7 → 21/0/22.** Fold edit
   1 raised ``el.c1.tourism-family``'s stay-day bound 60 → 180, so the
   corpus's 121-stay-day walks satisfy C1 and the whole tourism/family arm
   answers. The same widening on ``el.c2.business`` made C2 reachable for the
   business/investment arm, and C2's own ``family.sponsor_confirmed == true``
   premise became the smallest missing-fact set — so 9 walks MOVED their
   block onto a fact no invest/business/other branch asks. Edits 2 and 3
   retired ``review.e33g.income-evidence`` and the eight
   ``family.sponsor_status_code`` rules.
2. **seq-20 → seq-20 + PR-2's reorder (#5853): 21/0/22 → 11/10/22.** Ten dead
   ends became the honest ``NO_SUPPORTED_PATH``: seven blocked on
   ``process.wants_onshore_conversion``, two on
   ``investment.{investment,paid_up}_capital_idr`` and one on ``sponsor.type``
   — every one of them on behalf of a product whose ELIGIBILITY rules cannot
   cover the declared purposes under ANY fact resolution, which is exactly the
   class the reorder stops from choosing the global question.
3. **PR-3, this PR — the INTERVIEW moves, not the pack: 11/10/22 → 0/10/51
   over a corpus that grows 43 → 61.** The pack is byte-identical; every
   number below moved because ``flow.ts`` now asks facts it used to skip.
   Eleven dead ends were cured and eighteen walks are NEW:

   - ``family_sponsor_confirmed`` joined the ``invest`` and ``other``
     branches, so the nine walks that blocked on ``family.sponsor_confirmed``
     answer: the six ``offshore/invest/*`` and ``onshore/invest`` on C2,
     ``offshore/other`` and ``onshore/other`` on C6.
   - ``diaspora`` maps to the ``FAMILY`` purpose and serves the family
     question set, so ``intent.purposes`` is KNOWN on that tile: the two
     diaspora dead ends are gone and the tile is enumerated like the family
     one, 7 relations × 2 sponsor nationalities.
   - ``second_home`` is its own tile with two documented bases, adding three
     walks that all reach E33.
   - ``STEPCHILD`` became a reachable option, adding four walks (family and
     diaspora × 2 nationalities) that all reach E31D — a product no
     interview could name before.
   - ``work_payer`` joined the ``remote`` branch. It changes no state: both
     remote walks were already NO_SUPPORTED_PATH, and they now carry
     ``INDONESIAN_EMPLOYER_NOT_ALLOWED`` alongside the compensation reason
     instead of reaching that verdict with the employer fact UNKNOWN.
   - ``work_role`` was deleted. Its removal is invisible to this census by
     construction: the corpus carries a walk's wire FACTS, and ``work_role``
     was ``HUMAN_CONTEXT`` — it mapped to no FactPath, only to a disclosure
     flag. Both work walks still answer E23 with the same candidates.
4. **PR-5, THIS PR — the AGE dimension: 0/10/51 → 2/10/55 over a corpus that
   grows 61 → 67.** Neither the pack nor the interview tree moved; only the
   corpus did. ``birth_date`` is a spine question no branch reads, so every
   walk before this PR answers it with a fixed 25-year-old identity — and
   every one of the six ``retirement`` walks is excluded by
   ``hf.e33e.age-below-55`` / ``hf.e33f.age-below-55`` before either
   product's own eligibility rule is ever exercised. This PR adds 6 walks —
   the same 5 offshore retirement bases plus the onshore retirement walk,
   replayed at age 64 (birth date ``1961-11-11``, deliberately outside
   ``el.e33e.age-55-59-disputed-band``) — so E33E/E33F get exercised on the
   facts for the first time:

   - ``bank_deposit``, ``passive_income`` and ``family_sponsor`` (offshore)
     and the onshore neutral walk all reach ``SUPPORTED_CANDIDATES`` — four
     new answers.
   - ``property`` and ``undecided`` (offshore) end ``NEEDS_INPUT`` on
     ``family.sponsor_confirmed``: honest dead ends, not a defect. The
     question exists in the ``retirement`` category (the ``passive_income``
     and ``family_sponsor`` bases both ask it) but neither the ``property``
     nor the ``undecided`` branch reaches it — see
     ``WALK_DEAD_END_ALLOWLIST`` below, which is why the invariant this file
     arms is no longer unconditional.

**No EXISTING walk moved.** Every one of the 61 pre-PR-5 walks keeps its
exact state and candidate list — the 6 new walks are the only entries this
PR adds to the census, and 2 of them are the first ``NEEDS_INPUT`` this file
has ever pinned.

The invariant this file exists to arm is one sentence:

    no walk may end in NEEDS_INPUT on a fact for which the interview has no
    reachable question in that walk's own history.

**It is CONDITIONAL again, on exactly two named rows.** PR-3 made
``WALK_DEAD_END_ALLOWLIST`` empty; PR-5 adds back the two rows above,
each with its own anchor checked against the walk's own ``asked`` history
(``test_every_allowlisted_dead_end_is_genuinely_unaskable_in_its_own_walk``).
Curing ``flow.ts`` so ``retirement/property`` and ``retirement/undecided``
also ask ``family_sponsor_confirmed`` — restoring the unconditional
invariant — is a second concern and a follow-up, not this PR: it would
rewrite the *young* ``offshore/retirement/property`` fixture that
``test_the_retirement_walk_merges_age_below_55_keeping_both_rules_and_both_refs``
pins. The allowlist machinery otherwise stays because a future signed pack
can raise a new ``on_unknown: NEEDS_INPUT`` rule on an unaskable fact, and
the guilt tests below keep every branch of it exercised against a
fabricated row.

THE DISCLOSURE-FLAG LAYER, carried since 2026-09-13 (W-VO-H schema half).
The bound this section used to carry — "disclosure flags are not carried, so
this file proves LESS than it looks like it proves" — is RETIRED, and the
file now measures BOTH halves of the wire request. Read the two censuses as
two different questions:

- **ENGINE level** (``outcomes``, no flags): what the pack decides on the
  facts alone. This is the census every table above pins, and it is the
  right instrument for a pack or interview change.
- **FUNNEL level** (``flagged_outcomes``, the flags each walk actually
  raises, straight from its own fixture): what the applicant meets.
  ``evaluate_path.py::_apply_disclosed_review_flags`` is monotone and,
  for any decision the engine actually produces, unconditional — ONE flag
  rewrites the whole decision to HUMAN_REVIEW_REQUIRED with
  ``candidates=()``, ``missing_facts=()``, ``no_path_reasons=()``,
  ``quotes=()`` — so a flag DELETES a verdict the signed pack had already
  proven. ("For any decision the engine actually produces" is the exact
  qualifier: the adapter returns early when ``decision_id`` or ``public_id``
  is ``None``, which no evaluated decision is — council round 1
  (council/journal.jsonl), on the word "unconditional".)

MEASURED 2026-09-13 on ``rulepack-prod-020.signed.json`` over all 94 walks
(re-measured 2026-09-14 over W-VO-Q's 111 — see below the table),
both censuses in the same run (``test_the_flagged_census_is_the_funnel_the_
applicant_meets``):
   - **92 SUPPORTED_CANDIDATES means 92 walks reach candidates AT ENGINE
     LEVEL, with no disclosure flags supplied.** It does NOT mean 92
     applicants see a recommendation without human review — the FUNNEL
     column, 85, is the one an applicant meets.
   - **The hold counts are a property of these fixtures, not of
     production.** The ENGINE column's single hold was ``== 0`` until
     W-VO-E; it now allows exactly one and pins its walk and its reason code
     (``MINOR_GUARDIAN_PRIVACY_REVIEW``). The FUNNEL column's nine are that
     same one plus the eight walks that raise a disclosure flag.
   - **Both arms of ``apply_public_policy_adapters`` are now exercised, and
     the two sentences that used to stand here are retired.** They said the
     review-FLAG arm was untouched by any walk and that "a regression which
     ADDS a disclosure flag — or fails to REMOVE one — passes this census
     invisibly"; both stopped being true when the disclosure-flag layer
     landed. ``test_guilt_a_walk_that_gains_a_flag_is_caught`` and
     ``test_guilt_a_walk_that_loses_its_flag_is_caught`` are what stopped it
     (council round 4 (council/journal.jsonl), on exactly this
     contradiction).
     The ``work_role`` episode the old text cited remains the reason the
     layer exists at all.

===========================  ======  =======
state                        ENGINE  FUNNEL
===========================  ======  =======
SUPPORTED_CANDIDATES             92       85
NO_SUPPORTED_PATH                16       16
NEEDS_INPUT                       2        1
HUMAN_REVIEW_REQUIRED             1        9
===========================  ======  =======

W-VO-Q (mission SAETTA-VO3) moved the corpus 94 -> 111 and the table
above is re-measured on it (2026-09-14, signed seq-20): ENGINE and FUNNEL
both +16 SUPPORTED_CANDIDATES (76 -> 92, 69 -> 85) and +1
NO_SUPPORTED_PATH (the business explorer who converts onshore with no
investor route, on the named cause ``D12_NOT_CONVERTIBLE``), and no new
hold — none of its seventeen walks raises a disclosure flag, so the per-flag
table below is unchanged. With the signed seq-21 bundle as the highest pack
the ENGINE column reads 93/16/1/1 (``offshore/other/paid/sponsor_unsure``
moves NEEDS_INPUT -> SUPPORTED_CANDIDATES [E33B]) and the FUNNEL column is
identical, because that walk is held by its NOT_CERTAIN flag on both. (Its
capital-market walk first answered the `undecided` vehicle and was held by
ACTIVITY_BOUNDARY; council round 1 (council/journal.jsonl) caught that the
funnel then named E28C to nobody, and the tree gained the
``capital_market`` vehicle the pack decides.) The history of the 94-walk
columns follows unchanged.

W-VO-E moved both columns by the same +9/+1 shape — +9
SUPPORTED_CANDIDATES and +1 HUMAN_REVIEW_REQUIRED, i.e. ENGINE 67/15/2/0 ->
76/15/2/1 and FUNNEL 60/15/1/8 -> 69/15/1/9 (an earlier draft of this
sentence said "+9/-1", which sums to eight walks, not ten — council round 6,
reserve seat (council/journal.jsonl)): nine of its ten new walks answer at both levels, and
the tenth — the minor — is the single ENGINE hold. The FUNNEL column keeps its 8 flag-driven holds and gains
that same one: no new walk raises a disclosure flag (the per-flag table
below is unchanged from the 84-walk corpus, measured, not derived).

Per flag — ``test_every_disclosure_flag_reports_the_walks_it_rewrites``
prints this table on every run:

=================  ========  ==================================================
flag               rewrites  from-state -> to-state
=================  ========  ==================================================
ACTIVITY_BOUNDARY         6  SUPPORTED_CANDIDATES -> HUMAN_REVIEW_REQUIRED (×6)
NOT_CERTAIN               2  SUPPORTED_CANDIDATES -> HUMAN_REVIEW_REQUIRED (×1)
                             NEEDS_INPUT -> HUMAN_REVIEW_REQUIRED (×1)
=================  ========  ==================================================

(On signed seq-21 the NOT_CERTAIN row reads SUPPORTED_CANDIDATES ->
HUMAN_REVIEW_REQUIRED ×2: the sponsor_unsure walk is answered at engine
level there, and its flag still rewrote it — PRE-A1.)

**PLAN VISA-ORACLE-DW-20260919 slice A1 (owner ruling 2026-09-13), landed
2026-09-19 as PR #6839: neither ``ACTIVITY_BOUNDARY`` nor ``NOT_CERTAIN``
"rewrites" a walk any more.** ``_apply_disclosed_review_flags`` held ONLY
``CRIMINAL_RECORD`` — every other flag, including both this corpus raises,
added a named ``notices`` condition and kept the pack's own state and
candidates. A fresh gate (vo-gate-a1) returned REWORK-BUILD on that PR
(OBS-1, HIGH): ``ACTIVITY_BOUNDARY`` is the flag `fact-mapper.ts` raises
for what the signed pack CANNOT decide at all (the seven undecidable
``other_purpose`` values and ``diaspora_connection = dual``), and PLAN's
own OD-2/OD-3 defaults name a dead end for exactly that case, not a
condition — releasing it to ``SUPPORTED_CANDIDATES`` ahead of the UI that
renders the condition was a legal-exposure regression.

**Slice A1' (this PR) cures it: ``HOLDING_DISCLOSED_FLAGS`` now holds
``ACTIVITY_BOUNDARY`` alongside ``CRIMINAL_RECORD``; only the other nine
flags condition.** On signed seq-22 (94/14/1/3 ENGINE, W-VO-Q's 111-walk
corpus), the FUNNEL census is 88/14/1/9: SUPPORTED_CANDIDATES drops by the
six ``ACTIVITY_BOUNDARY`` walks (94 -> 88) and HUMAN_REVIEW_REQUIRED gains
exactly those six on top of the engine's own 3 (1 minor-privacy + 2 Studio;
3 + 6 = 9 — see ``test_the_flagged_census_is_the_funnel_the_applicant_
meets`` for the walk-by-walk accounting). ``NOT_CERTAIN``'s two walks still
condition exactly as A1 shipped them.
``test_every_disclosure_flag_reports_the_walks_it_rewrites`` asserts BOTH
halves now: the holding half (``ACTIVITY_BOUNDARY``) against
``EXPECTED_REVIEW_REASON_FOR_HOLDING_FLAG``, and the conditioning half
(``NOT_CERTAIN``) against ``EXPECTED_CONDITION_REASON_FOR_FLAG`` — the
retired ``EXPECTED_REVIEW_REASON_FOR_FLAG`` this comment used to name was a
different, pre-A1 table, not either of these. The fleet-wide kill switch
``VISA_ORACLE_HOLDING_FLAGS`` can still restore ANY flag's pre-A1 hold
without a redeploy — see ``test_guilt_the_holding_env_var_restores_a_
deleted_verdict`` — and it now fails CLOSED (all eleven) on every malformed
shape, including a value that recognizes zero tokens or mixes a recognized
token with an unrecognized one (gate vo-gate-a1, OBS-2, HIGH).

**Before A4 (mission VISA-ORACLE-DW-20260919), the other nine flags in
``DisclosedReviewFlag`` rewrote ZERO walks:** no corpus walk answered
``trip_scope = "multiple"`` (``MULTI_PURPOSE_TRIP``), none disclosed a
``review_gate`` item (the seven compliance disclosures — the generator
answered that question with its first option, ``none``), and none answered
``unsure`` to either of the two questions ``AMBIGUOUS_SPONSOR`` actually
reads, ``family_sponsor_status_code`` / ``family_sponsor_confirmed``. Two
walks DO answer ``unsure`` to a sponsor question —
``offshore/other/paid/sponsor_unsure`` on ``work_sponsor_confirmed`` and
``offshore/work/sponsor_unsure`` on ``sponsor_category`` — but neither is a
FAMILY sponsor fact, so what they raise is the generic ``NOT_CERTAIN``, the
two rows already counted above (council round 1, council/journal.jsonl: this
sentence used to say "a sponsor question" flatly and contradicted the
table 470 lines below it).
That zero was a property of THIS enumeration, never of production: every
real visitor with two purposes was held, and no walk measured it.

**A4 closes that gap.** ``review_gate`` is a comma-joined SET
(``fact-mapper.ts:406``), so three new walks —
``offshore/tourism/disclosed_conditions`` (the nine conditioning items at
once), ``offshore/tourism/disclosed_criminal`` (``criminal_record`` ALONE,
a holding flag), and ``offshore/tourism/multi_purpose``
(``trip_scope: "multiple"``) — raise all nine remaining reachable flags.
Only ``CONFLICTING_IMMIGRATION_STATUS`` still rewrites zero walks, and it
is impossible from the interview by construction (every walk's
``immigration.overstay_days`` is ``KNOWN 0``): covered by an allowlist row
instead, citing ``test_evaluate_endpoint.py:2641``/``:2727``. See
``test_every_disclosure_flag_is_raised_by_at_least_one_walk``, which
iterates ``DisclosedReviewFlag`` itself rather than this corpus, so a
fifteenth enum member with no walk fails loudly instead of silently costing
nothing.

The six ``ACTIVITY_BOUNDARY`` rewrites are the ones a derivation misses,
and one did: reasoning from "the generator answers every question with its
FIRST option" predicts 2 flagged walks, because the first option of every
question in ``ACTIVITY_BOUNDARY_DECIDABLE_ANSWERS`` is decidable. The
SCENARIO OVERRIDES are what break it — ``investment_vehicle`` answered
``merit``/``family``/``undecided`` (only ``pt_pma``/``property``/
``bank_deposit`` are decidable) and ``other_purpose`` answered ``medical``
(only ``transit`` is). Executed, not derived: 8.

WHAT THIS CENSUS STILL DOES NOT SEE:

1. **The enumeration is a chosen sample, not a cover.** Every question is
   answered with its FIRST option unless the scenario overrides it, only
   TWO of the 94 walks ever answer the literal ``unsure`` (the two
   ``NOT_CERTAIN`` rows of ``EXPECTED_DISCLOSED_REVIEW_FLAGS`` below — this
   sentence used to say "no walk ever answers ``unsure``", which stopped
   being true when PR-D3/PR-D4d added them and was caught by council round 2
   (council/journal.jsonl)), and
   the onshore arm is ONE neutral walk per category — its sub-branches
   (``onshore/second_home/property``, ``onshore/diaspora/STEPCHILD/...``)
   are deliberately not enumerated, as they never were for invest,
   retirement or family. Byte-for-byte reproducibility is proven; coverage
   of every reachable path is not claimed.

The corpus under ``gold_coverage/fixtures/walks/`` is DATA, generated by driving the
real ``computeNextNode``/``getCategoryQuestionIds``/``mapOracleFactsToApplicantFacts``
(first option answered at every question a scenario does not override, 121
stay-days), never hand-written:
each file carries the walk's ``asked`` question ids, the exact wire
``overrides`` that walk produced, and — when the walk raises any — the
``disclosed_review_flags`` the same mapper computed for it. The expectations
live HERE, in one reviewable table, so a wave PR that moves an outcome must
state which outcome it moved.

Regenerate the corpus with ``npm run visa-oracle:walk-corpus -w apps/mouth``
(``apps/mouth/scripts/visa-oracle/generate-walk-corpus.ts``, proved byte-for-byte
reproducible by ``walk-corpus-determinism.test.ts``): a PR that changes the
interview tree MUST regenerate it and update ``EXPECTED_OUTCOME`` /
``WALK_DEAD_END_ALLOWLIST`` / ``EXPECTED_DISCLOSED_REVIEW_FLAGS`` below in
that same PR.
"""

from __future__ import annotations

import copy
import functools
import json
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from backend.scripts.visa_engine import gold_coverage_eval
from backend.scripts.visa_engine.compile_pack import load_rule_pack_payload, wrap_as_unsigned_pack
from backend.scripts.visa_engine.gold_coverage_eval import _evaluate
from backend.scripts.visa_engine.gold_replay_driver import (
    PACKS_DIR,
    _parse_utc,
    build_persona_request,
    select_highest_repository_pack,
)
from backend.services.visa_engine import ast as ast_module
from backend.services.visa_engine import compiler, evaluate_path, evaluator
from backend.services.visa_engine.api_models import DisclosedReviewFlag, VisaOracleEvaluateRequest
from backend.services.visa_engine.ast import KnownFact, UnknownFact
from backend.services.visa_engine.enums import (
    DecisionState,
    FactPath,
    RuleEffectType,
    RuleStage,
    TruthValue,
    UnknownReason,
    VisaProductStatus,
)
from backend.tests.services.visa_engine.gold_replay import _decision_actual
from backend.tests.services.visa_engine.test_evaluator_gold import Persona

CORPUS_DIR = Path(__file__).resolve().parent / "gold_coverage" / "fixtures" / "walks"

# PINNED to the highest signed pack's own `signed_at`, never the wall clock —
# same clock bomb `test_gold_coverage_floor.py` documents at length: the
# selected pack's source_records carry a freshness_policy with as little as a
# 604800s (7-day) window, so evaluating at `datetime.now(UTC)` is guaranteed
# to turn this whole census into HUMAN_REVIEW_REQUIRED seven days after the
# newest source's verified_at, with zero code change. `signed_at` (not
# `payload.created_at`) because the same instant drives `verify_rule_pack`'s
# `observed_at`, which rejects a signature dated after the observation.
_, _HIGHEST_SIGNED_PACK = select_highest_repository_pack(PACKS_DIR)
_AS_OF = _parse_utc(_HIGHEST_SIGNED_PACK["protected"]["signed_at"])

#: The sequence every per-walk pin below is read for. W-VO-Q (mission
#: SAETTA-VO3): the pins are kept PER SIGNED SEQUENCE, because the census has
#: to stay green on both sides of a signature — on main while seq-20 is the
#: highest signed pack, and in the PR that lands the next fold's signed
#: bundle (seq-22 today; seq-21 was signed but stopped before activation and
#: never entered this repo — see `fold_pack_seq22.py`), which changes no walk's
#: facts but does change what the engine answers. A signed sequence with no
#: pins fails `test_the_census_pins_the_signed_sequence` by name instead of
#: quietly grading against the previous one.
_SIGNED_SEQUENCE = int(_HIGHEST_SIGNED_PACK["payload"]["sequence"])


@dataclass(frozen=True)
class PackUnderTest:
    """A compiled pack and the instant the reachability guard grades it at."""

    compiled: Any
    as_of: datetime


def _signed_pack() -> PackUnderTest:
    """The default: the highest SIGNED pack, verified, at its own ``signed_at``."""

    _pack_path, compiled = gold_coverage_eval._verified_compiled_pack(_AS_OF)
    return PackUnderTest(compiled=compiled, as_of=_AS_OF)


def _candidate_source_pack_path() -> Path | None:
    """The highest-sequence UNSIGNED production source pack above the highest
    signed one, or ``None`` when every source pack on disk is already signed.

    W-VO-Q (mission SAETTA-VO3): the CANDIDATE mode of the reachability guard.
    A tree change that exists to make an unsigned pack's products reachable
    has to be proven against THAT pack before the owner signs it — the signed
    default above cannot see a rule that is not signed yet. Once the candidate
    is signed it stops being "above the signed one", this returns ``None``,
    and the candidate tests skip: the signed guard covers it from then on."""

    signed_sequence = int(_HIGHEST_SIGNED_PACK["payload"]["sequence"])
    above: list[tuple[int, Path]] = []
    for path in sorted(PACKS_DIR.glob("rulepack-prod-*.source.json")):
        sequence = int(json.loads(path.read_text(encoding="utf-8"))["sequence"])
        if sequence > signed_sequence:
            above.append((sequence, path))
    return max(above)[1] if above else None


@functools.lru_cache(maxsize=1)
def _candidate_pack() -> PackUnderTest | None:
    """The candidate compiled through ``wrap_as_unsigned_pack`` — a placeholder
    envelope, never a trust claim (the same path ``test_seq21_pack.py`` uses
    to exercise the real evaluator on an unsigned pack).

    Graded 12 hours after the LATEST ``valid_period.from`` among its rules, so
    every rule the candidate inserts is in force — evaluating a candidate at
    the INCUMBENT's ``signed_at`` reports "nothing moved" for rules that are
    not effective yet, the mistake the first seq-21 census made. For seq-21
    (every new rule valid from 2026-09-13T00:00Z since #6479) this is
    2026-09-13T12:00Z."""

    path = _candidate_source_pack_path()
    if path is None:
        return None
    return _pack_from_source(path)


def _pack_from_source(path: Path) -> PackUnderTest:
    """Compile ONE source pack through the unsigned-candidate path, whatever its signing
    state on disk — a signed sibling may exist (seq-26 ships signed) and a test that
    targets that pack by sequence must not depend on it being the highest unsigned one."""
    payload = load_rule_pack_payload(path)
    compiled = compiler.build_compiled_pack(wrap_as_unsigned_pack(payload))
    latest = max(rule.valid_period.from_ for rule in payload.rules)
    # A re-stamped candidate (seq-25, seq-26) carries portal reads NEWER than its newest
    # rule: grading before the newest read makes every source "not yet verified" and holds
    # every walk, so grade after both.
    latest_read = max(record.verified_at for record in payload.source_records)
    return PackUnderTest(compiled=compiled, as_of=max(latest, latest_read) + timedelta(hours=12))


#: Why an allowlisted NEEDS_INPUT is a DEAD END and not a question the funnel
#: could ask. Each value is checked against the walk's own `asked` history.
NO_QUESTION_IN_TREE = "no question in tree.ts can ever set this fact"
QUESTION_NOT_IN_THIS_WALK = "the question exists but this walk's branch never asks it"
ANSWER_NEVER_CERTIFIED = "the question IS asked, and the mapper refuses to certify the answer"


@dataclass(frozen=True)
class DeadEnd:
    """One allowlisted dead end: the blocking fact, its source question in
    ``tree.ts`` (``None`` when no question emits it at all), and the reason
    the funnel cannot supply it."""

    fact: str
    source_question: str | None
    why_unaskable: str


#: Was EMPTY between PR-3 and PR-5: the invariant below was UNCONDITIONAL for
#: that stretch. A row here says "this walk may end NEEDS_INPUT on this fact
#: because the funnel genuinely cannot ask for it" — PR-5 is the first PR
#: since PR-3 for which that is true again, on exactly 2 walks.
#:
#: History (every shape before PR-5 was retired by CURING it, never by
#: loosening a count):
#:
#: - seq-20's fold: `family.sponsor_status_code` (its eight rules made
#:   NO_EFFECT) and `intent.requested_product_code` (the four BRIDGING rules
#:   guarded on a `known` premise).
#: - PR-2's reorder: `process.wants_onshore_conversion` (7 rows),
#:   `investment.{investment,paid_up}_capital_idr` (2 rows, always paired) and
#:   `sponsor.type` (1 row) — each raised on behalf of a product that could
#:   not cover the walk's declared purposes under ANY fact resolution.
#: - PR-3: `family.sponsor_confirmed` (9 rows) by adding
#:   `family_sponsor_confirmed` to the `invest` and `other` branches, and
#:   `intent.purposes` (2 rows) by giving the `diaspora` tile the `FAMILY`
#:   purpose instead of `unknownFact(NOT_APPLICABLE)`.
#: - THIS PR (PR-5): `family.sponsor_confirmed` (2 rows) on
#:   `offshore/retirement/property/age64` and
#:   `offshore/retirement/undecided/age64` — the age-64 walks are the first
#:   to clear `hf.e33e.age-below-55` / `hf.e33f.age-below-55` and exercise
#:   `el.e33e.retirement` / `el.e33f.retirement` on the facts, and neither the
#:   `property` nor the `undecided` retirement branch (`flow.ts`,
#:   `getCategoryQuestionIds`) ever asks `family_sponsor_confirmed` — only the
#:   `passive_income` and `family_sponsor` bases do. Curing that (making
#:   `property`/`undecided` ask it too) is a follow-up, not this PR: it would
#:   also rewrite the *young* `offshore/retirement/property` fixture pinned by
#:   `test_the_retirement_walk_merges_age_below_55_keeping_both_rules_and_both_refs`.
#:
#: Never add a row without an anchor showing the fact is genuinely unaskable
#: in that walk — and prefer curing it, which is what every row before THIS
#: PR became.
#: PR-D3 (D3-3) cures BOTH rows above by making `property` and `undecided`
#: ask `family_sponsor_confirmed` too (flow.ts) — measured 2026-09-13,
#: `offshore/retirement/property/age64` now answers `SUPPORTED_CANDIDATES
#: [E33F]` and `offshore/retirement/undecided/age64` answers
#: `SUPPORTED_CANDIDATES [E33E, E33F]`.
#:
#: A first pass of D3-3 landed with 5 rows: `family_sponsor_confirmed`'s
#: cure exposed a TWIN pattern on `offshore/invest/property/below_threshold`,
#: `offshore/invest/bank_deposit/below_threshold` and `offshore/retirement/
#: property/age64/sponsor_no` — once the CHOSEN basis fails, `el.e33.
#: property-basis` / `el.e33.deposit-basis` / `el.e33e.retirement`
#: (`on_unknown: NEEDS_INPUT`, verified against rulepack-prod-020.
#: source.json) surface the TWIN, unasked basis's facts as still-missing,
#: because "unknown AND known" does not short-circuit the way "known-false
#: AND known" does. Owner ruling 2026-09-13: closed, not allowlisted — a
#: below-threshold answer on a Second Home base is a definitive negative
#: ("I did not claim a deposit/property via this route"), not an unresolved
#: one, so `mapOracleFactsToApplicantFacts` (fact-mapper.ts,
#: `depositBasisDecisivelyNotChosen` / `propertyBasisDecisivelyNotChosen`)
#: now emits the twin basis's facts as KNOWN(0)/KNOWN(false) whenever the
#: interview has decisively routed to the OTHER basis — turning the rule's
#: own AND definitively false instead of leaving it unknown. Measured
#: 2026-09-13: all three now answer `NO_SUPPORTED_PATH` with `missing_facts
#: == []`. The two `invest` walks reach `OPERATIONAL_NO_PRODUCT_MATCHES_
#: DECLARED_PURPOSES` (the pack has no EXCLUDE-type reason naming this
#: threshold — a SUPPORT rule that fails to fire emits no reason_code of its
#: own), which `engine-adapter.ts`'s `secondHomeBelowThresholdReason` now
#: renders naming the applicant's declared value and the exact USD
#: threshold instead of the generic catalogue sentence. The retirement walk
#: reaches the pre-existing, now-reachable-for-the-first-time
#: `SPONSOR_REQUIRED` (`hf.e33f.sponsor-required`), given real copy in the
#: same PR. Two rows remain, neither this pattern:
#:
#: - `offshore/other/paid/sponsor_unsure`: `work_sponsor_confirmed` IS asked
#:   on this walk (D3-2's employment route) and the mapper refuses to
#:   certify "unsure" — `ANSWER_NEVER_CERTIFIED`, correctly nameable as a
#:   follow-up since the question is already in this walk's own history.
#: - `offshore/retirement/undecided/age64/still_unsure`: the honest
#:   non-answer D3-3 asks for — no evidence question follows a genuine "I
#:   still can't say", so `family.sponsor_confirmed` stays unknown exactly
#:   as it did pre-cure, but `family_sponsor_confirmed` IS nameable as a
#:   follow-up (asked unconditionally by the `family`/`diaspora`/`invest`/
#:   `other` categories, which is what `followUpPrerequisitesMet` checks).
#:
#: W-VO-Q: on seq-21 the first row is CURED, not excused. The walk answers
#: `sponsor_category`'s first option (NONE), so the tree now asks it the
#: government-collaboration question (`el.e33b.government-collaboration`),
#: and its "yes" names E33B whatever the uncertified E23 sponsor answer is —
#: SUPPORTED_CANDIDATES [E33B], nothing left to ask. The row stays on seq-20,
#: which reads none of the ten facts.
_STILL_UNSURE_RETIREMENT_ROW: tuple[DeadEnd, ...] = (
    DeadEnd(
        fact="family.sponsor_confirmed",
        source_question="family_sponsor_confirmed",
        why_unaskable=QUESTION_NOT_IN_THIS_WALK,
    ),
)
#: seq-24 (2026-09-27, Zero's E33F ruling): `el.e33f.retirement` no longer
#: reads `family.sponsor_confirmed`, so the honest "still can't say" retiree
#: stops dead-ending on the sponsor question and dead-ends on the NEXT fact the
#: rule reads, `secondhome.passive_monthly_income_usd`. The question that sets
#: it (`secondhome_passive_income_usd`) exists in tree.ts but this walk's
#: `retirement_undecided_basis` branch never routes to it — the same shape as
#: the row above, on the fact that now decides. Measured on the seq-24 candidate
#: and reproduced on the signed seq-24 tree (2026-09-27).
_STILL_UNSURE_RETIREMENT_ROW_SEQ24: tuple[DeadEnd, ...] = (
    DeadEnd(
        fact="secondhome.passive_monthly_income_usd",
        source_question="secondhome_passive_income_usd",
        why_unaskable=QUESTION_NOT_IN_THIS_WALK,
    ),
)
#: Slice A7-B, 2026-09-21: `person.guardian_consent` — no question in
#: tree.ts set it yet (B3-bis: the mouth sent it as UNKNOWN, contract-only
#: that PR), so the ONE walk the fact's UnknownFact arm reached
#: (`offshore/family/PARENT/spNat=IT/minor`) dead-ended NEEDS_INPUT on it.
#: Slice A7-M, 2026-09-22: `tree.ts` now asks `guardian_consent` of every
#: minor, so this row is CURED (not excused) — the walk answers instead of
#: dead-ending. No `_MINOR_GUARDIAN_CONSENT_ROW` survives this PR.
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE: dict[int, dict[str, tuple[DeadEnd, ...]]] = {
    20: {
        "offshore/other/paid/sponsor_unsure": (
            DeadEnd(
                fact="work.indonesian_work_sponsor_confirmed",
                source_question="work_sponsor_confirmed",
                why_unaskable=ANSWER_NEVER_CERTIFIED,
            ),
        ),
        "offshore/retirement/undecided/age64/still_unsure": _STILL_UNSURE_RETIREMENT_ROW,
    },
    21: {
        "offshore/retirement/undecided/age64/still_unsure": _STILL_UNSURE_RETIREMENT_ROW,
    },
    # E23V-DEFECT (mission seq-22): unchanged from seq-21 — the walk this
    # fold cures was never allowlisted (it dead-ended on NO_SUPPORTED_PATH,
    # an ANSWER, not a NEEDS_INPUT this table would need to excuse).
    22: {
        "offshore/retirement/undecided/age64/still_unsure": _STILL_UNSURE_RETIREMENT_ROW,
    },
    # A8-1 (seq-23 candidate): unchanged from seq-22 — the 82-walk corpus
    # exercises none of the eight REQUIRE_REVIEW rules this fold retires, so
    # the candidate replay (test_every_walk_ends_in_its_pinned_outcome_on_
    # the_candidate_pack) produces zero dead-end violations against this same
    # row; confirmed by running the replay, not carried over unverified.
    23: {
        "offshore/retirement/undecided/age64/still_unsure": _STILL_UNSURE_RETIREMENT_ROW,
    },
    # seq-24 (signed 2026-09-27): same walk, the fact that now blocks it moves
    # from the sponsor question to the passive-income question (see the row's
    # comment).
    24: {
        "offshore/retirement/undecided/age64/still_unsure": _STILL_UNSURE_RETIREMENT_ROW_SEQ24,
    },
}
# seq-25 re-stamps the 18 portal sources from the 2026-10-07 read ledger and moves
# no rule and no product — every seq-24 pin is reproduced byte-for-byte.
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[25] = WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[24]
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[26] = WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[25]
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[27] = WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[26]
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[28] = WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[27]
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[29] = WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[28]
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[30] = WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[29]
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[31] = WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[30]
# seq-32 moves no dead end: the D12 explorer boundary walks (stay 180 / 181) both end SUPPORTED.
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[32] = WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[31]
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[33] = dict(WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[32])
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[34] = dict(WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[33])
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[35] = dict(WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[34])
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[36] = dict(WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[35])
# Seq-37 adds C12 candidates but does not create or cure a dead end.
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[37] = dict(WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[36])
#: PR-12: the three unsure work walks. Both questions ARE asked in each walk
#: and the mapper refuses to certify "unsure" (`ANSWER_NEVER_CERTIFIED`), so
#: the fact stays open; the sponsor-confirmation walk is the same shape as the
#: seq-20 `offshore/other/paid/sponsor_unsure` row above, on the `work` tile.
#: `offshore/work/payer_unsure` is NEEDS_INPUT on seq-20 only.
_PR12_UNSURE_PAYER_ROW = (
    DeadEnd(
        fact="work.employer_is_indonesian_entity",
        source_question="work_payer",
        why_unaskable=ANSWER_NEVER_CERTIFIED,
    ),
)
_PR12_UNSURE_SPONSOR_ROW = (
    DeadEnd(
        fact="work.indonesian_work_sponsor_confirmed",
        source_question="work_sponsor_confirmed",
        why_unaskable=ANSWER_NEVER_CERTIFIED,
    ),
)
#: PR-13: a minor on the employment tile. The pack reads `family.sponsor_confirmed` for
#: an applicant under 18 (E31E child scope), the work branch never asks the family
#: sponsor question, so the walk ends NEEDS_INPUT on a fact its own tile cannot supply
#: (`QUESTION_NOT_IN_THIS_WALK`). Measured on seq-20..29; reported, not cured, here.
# The volunteer interview asks about an institutional sponsor. That answer does not
# establish family sponsorship either. Its public ACTIVITY_BOUNDARY is pinned below.
_FAMILY_SPONSOR_OUTSIDE_WALK = (
    DeadEnd(
        fact="family.sponsor_confirmed",
        source_question="family_sponsor_confirmed",
        why_unaskable=QUESTION_NOT_IN_THIS_WALK,
    ),
)
for _seq, _rows in WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE.items():
    _rows["offshore/work/minor"] = _FAMILY_SPONSOR_OUTSIDE_WALK
    _rows["offshore/other/volunteer"] = _FAMILY_SPONSOR_OUTSIDE_WALK
    _rows["offshore/work/no_government_collaboration/payer_unsure"] = _PR12_UNSURE_PAYER_ROW
    _rows["offshore/work/no_government_collaboration/sponsor_confirmed_unsure"] = (
        _PR12_UNSURE_SPONSOR_ROW
    )
    if _seq == 20:
        _rows["offshore/work/payer_unsure"] = _PR12_UNSURE_PAYER_ROW
# seq-38 moves sources and nothing else. Pinned above the lookup of the signed sequence, which
# binds here, as are the two other seq-38 pins that a `.get(_SIGNED_SEQUENCE)` below reads.
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[38] = dict(WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[37])
# seq-39: every walk ends as on seq-38 (see its EXPECTED_OUTCOME pin). Same place, same reason.
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[39] = dict(WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[38])
# seq-40 re-reads the portal pages and moves no rule or product: every pin of 39 holds.
WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[40] = dict(WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[39])
WALK_DEAD_END_ALLOWLIST: dict[str, tuple[DeadEnd, ...]] = WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE.get(
    _SIGNED_SEQUENCE, {}
)


#: Products the highest signed pack gives a SUPPORT rule and NO interview
#: walk can name — the class `test_every_support_bearing_product_is_named_by_
#: some_walk` below exists to keep at zero. A row may only be a RULING; an
#: omission is a bug and gets a walk, not a row. Each row states the fact the
#: product's own rules need, and why the funnel may not collect it.
#:
#: Measured 2026-09-13 on rulepack-prod-020.signed.json: 29 products carry a
#: SUPPORT rule, 17 were named by some walk, and the 12 that were not are
#: this window's subject. Eleven of them needed no code at all — every fact
#: their rules read was already collected, and what kept them dark was the
#: corpus's own answering convention: its first-option default for choice
#: questions, and its ONE fixed synthetic identity for typed ones (a 25-year
#: -old, 121 stay-days, IDR 1,000,000,000 for every amount), which is what
#: hid A1/B1 (stay-day bounds), E28A (both capital bounds) and E31E (age).
#: The twelfth is below.
#: The excuse is STRUCTURED, not prose, on the first council round's finding
#: (council round 1 (council/journal.jsonl)): a row that only carried a
#: sentence would go on silencing this product even if a FUTURE pack gave it a
#: SUPPORT route that does not read the forbidden fact at all. Naming the fact
#: lets `test_every_ruled_unreachable_product_still_depends_on_its_forbidden_fact`
#: re-derive the excuse from the pack on every run.
@dataclass(frozen=True)
class RuledUnreachable:
    """One excused product: the fact its SUPPORT rules need, which the funnel
    is forbidden to collect, and the ruling that forbids collecting it."""

    forbidden_fact: str
    ruling: str


UNREACHABLE_BY_RULING: dict[str, RuledUnreachable] = {
    "BRIDGING": RuledUnreachable(
        forbidden_fact="intent.requested_product_code",
        ruling=(
            "All four BRIDGING SUPPORT rules (`el.bridging.destination-stated`, "
            "`.t3-window-manual`, `.overstay-shield-payment`, "
            "`.source-status-verify`) require `intent.requested_product_code` to "
            "be KNOWN — the permit the applicant wants to switch TO. Since seq-33, "
            "`mapRequestedProductCode` in `fact-mapper.ts` derives it on "
            "onshore PT PMA `INVESTMENT` flows (`E28A`). An OTHER-purpose "
            "bridging walk cannot establish a destination from the current permit. "
            "The owner's D4 ruling in `tree.ts` still holds: the Oracle says the "
            "product, it never asks which visa the applicant wants. BRIDGING "
            "remains named by zero census walks. `test_seq33_pack.py` verifies "
            "the signed rules when an actual destination is supplied explicitly. "
            "BRIDGING is also one of the "
            "two products in this pack with `public_catalog: false` (the "
            "other, E30, the funnel already names), so surfacing it publicly is "
            "Zero's call twice over."
        ),
    ),
}

#: Per-walk outcome pin: state plus the candidate products, in rank order.
#: Candidates are pinned too — a pack edit that adds or drops a product for a
#: walk that already had an answer is exactly as much of a shift as a state
#: change, and this table is the only place either becomes visible.
#:
#: This literal is the seq-20 table; `EXPECTED_OUTCOME` (below it) is the one
#: for the signed sequence under test, built from it and the seq-21 changes.
_EXPECTED_OUTCOME_ON_SEQ20: dict[str, tuple[str, tuple[str, ...]]] = {
    "offshore/business": ("NO_SUPPORTED_PATH", ()),
    # W-VO-E: the business visitor who is NOT paid from inside Indonesia —
    # `el.d2-*`, the multiple-entry business visa. The walk above answers
    # `work_indonesia_compensation`'s first option (`yes`) and is excluded
    # on BUSINESS_LOCAL_COMPENSATION_NOT_ALLOWED, which is a correct answer
    # to a different question; D2 had no walk at all.
    "offshore/business/no_local_compensation": ("SUPPORTED_CANDIDATES", ("D2",)),
    # W-VO-Q item 7 (owner ruling 2026-09-14): the business explorer,
    # INVESTMENT purpose. The default walk answers the conversion question
    # `yes` (D12 excluded, the investor facts asked) and is decided by C2's
    # sponsor; the two offshore-application walks name D12 with and without a
    # sponsor; the explorer who converts onshore with no sponsor and no
    # investor route ends on the named cause `D12_NOT_CONVERTIBLE`, never on
    # a question.
    "offshore/business/exploring": ("NEEDS_INPUT", ()),
    "offshore/business/exploring/offshore_application": ("SUPPORTED_CANDIDATES", ("C2", "D12")),
    "offshore/business/exploring/offshore_application/sponsor_no": (
        "SUPPORTED_CANDIDATES",
        ("D12",),
    ),
    "offshore/business/exploring/sponsor_no/no_route": ("NO_SUPPORTED_PATH", ()),
    "offshore/diaspora/CHILD/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1", "E31G")),
    # D4a (owner ruling SHWEB-20260911, 2026-09-13): `family_sponsor_status_
    # code` is now a closed-catalogue FACT instead of always-UNVERIFIED — the
    # foreign-sponsor (`spNat=IT`) SPOUSE/CHILD/SIBLING relation walks below
    # now name E31B/E31H/E31J alongside C1 (`el.e31{b,h,j}-*-itas-itap`,
    # `on_unknown: NO_EFFECT`, previously silent). PARENT/DEPENDENT/OTHER
    # stay unchanged: their sibling rules require facts (age < 18, a
    # different relation value) this corpus's default identity does not
    # clear, unaffected by this fix. E31E needs the same age < 18 gate — no
    # existing walk here exercises a minor identity; verified separately
    # (report only, not a new pinned walk — see the D4a PR body).
    "offshore/diaspora/CHILD/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1", "E31H")),
    "offshore/diaspora/DEPENDENT/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/diaspora/DEPENDENT/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/diaspora/OTHER/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/diaspora/OTHER/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/diaspora/PARENT/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1", "E31C", "E31F")),
    "offshore/diaspora/PARENT/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/diaspora/SIBLING/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/diaspora/SIBLING/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1", "E31J")),
    "offshore/diaspora/SPOUSE/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1", "E31A")),
    "offshore/diaspora/SPOUSE/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1", "E31B")),
    "offshore/diaspora/STEPCHILD/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1", "E31D")),
    "offshore/diaspora/STEPCHILD/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1", "E31D")),
    "offshore/family/CHILD/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1", "E31G")),
    "offshore/family/CHILD/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1", "E31H")),
    "offshore/family/DEPENDENT/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/family/DEPENDENT/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/family/OTHER/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/family/OTHER/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/family/PARENT/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1", "E31C", "E31F")),
    "offshore/family/PARENT/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1",)),
    # W-VO-E: the SAME walk with a minor's birth date — the only corpus walk
    # whose PUBLIC outcome moves off the engine's own answer, and
    # deliberately so. The ENGINE names C1 and E31E
    # (`el.e31e-child-itas-support`, whose `derived.age_years < 18` gate no
    # adult walk can clear); `evaluate_path._apply_minor_privacy_hold` then
    # empties the candidates of ANY known minor, because the public contract
    # has no PROVEN guardian-safety signal for this walk yet. That is
    # Privacy Policy V1, a product control, not engine incompleteness — and
    # it is the reason the reachability guard below reads the engine
    # decision rather than this table.
    # Slice A7-B, 2026-09-21 (OD-4b re-ruled): the public contract now
    # carries `person.guardian_consent`. Slice A7-M, 2026-09-22: the tree
    # now asks it of every minor, and this walk does not override the
    # answer, so `answerFor` gives it the question's FIRST option (`"yes"`)
    # — `_apply_minor_privacy_hold`'s `true` arm passes the decision through
    # UNTOUCHED (no unconditional hold survives), and the underlying
    # evaluation is SUPPORTED_CANDIDATES (MEASURED, never assumed — see the
    # module docstring's warning). The sibling walk below declares
    # `guardian_consent: "no"` and is what now exercises the hold's `false`
    # arm; see `TestGuardianConsentArms` in test_evaluate_endpoint.py for the
    # `true`/`false`/UNKNOWN arms pinned directly.
    "offshore/family/PARENT/spNat=IT/minor": ("SUPPORTED_CANDIDATES", ("C1", "E31E")),
    # seq-29 adds this walk to the shared corpus: the one minor sibling, so E31J stays named
    # once the pack excludes adult siblings. Every sequence from seq-20 on answers it the same.
    "offshore/family/SIBLING/spNat=IT/minor": ("SUPPORTED_CANDIDATES", ("C1", "E31J")),
    # Slice A7-M, 2026-09-22: same facts as the walk above, only
    # `guardian_consent: "no"` differs — the earned hold, now exercised by a
    # real walk instead of only PR 1's persona test.
    "offshore/family/PARENT/spNat=IT/minor/guardian=no": ("HUMAN_REVIEW_REQUIRED", ()),
    "offshore/family/SIBLING/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/family/SIBLING/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1", "E31J")),
    "offshore/family/SPOUSE/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1", "E31A")),
    "offshore/family/SPOUSE/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1", "E31B")),
    "offshore/family/STEPCHILD/spNat=ID": ("SUPPORTED_CANDIDATES", ("C1", "E31D")),
    "offshore/family/STEPCHILD/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1", "E31D")),
    # D3-4's `sponsor_permit_no`/`sponsor_permit_unsure` walks (and the
    # question/hold they exercised) were REMOVED (owner ruling
    # SHWEB-20260911, 2026-09-13, fresh grader review): no pack requirement
    # for the sponsor's own permit exists for E31D — see fact-mapper.ts's
    # `mapDisclosedReviewFlags` and tree.ts. The corpus shrinks 78 -> 76.
    "offshore/holdsPermit/current/tourism": ("SUPPORTED_CANDIDATES", ("C1",)),
    # D3-1 (PR-D3, owner ruling SHWEB-20260911): `property`/`bank_deposit`
    # now route to Second Home — `mapPurposes` emits SECOND_HOME alone, never
    # joined with INVESTMENT (owner ruling 3) — and the corpus's canned
    # numeric answer (1_000_000_000, `generate-walk-corpus.ts::answerFor`)
    # clears both E33 thresholds (USD 1,000,000 property / USD 130,000
    # deposit), so both walks answer E33 instead of C2.
    "offshore/invest/bank_deposit": ("SUPPORTED_CANDIDATES", ("E33",)),
    "offshore/invest/family": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/invest/merit": ("SUPPORTED_CANDIDATES", ("C2",)),
    # PR-D4c-2 (owner ruling SHWEB-20260911): the currency-bound
    # `investment.investment_amount_usd` fact, asked only on the
    # `merit`/`family`/`undecided` vehicles (`pt_pma` untouched — E28A's IDR-
    # bound rules). An explicit USD answer is a silent extra fact under the
    # pack signed today (no rule reads it yet — seq-22, unsigned): this walk
    # answers exactly like its unmodified `merit` sibling above, C2, off the
    # same `family.sponsor_confirmed == true` default.
    "offshore/invest/merit/currency_usd": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/invest/property": ("SUPPORTED_CANDIDATES", ("E33",)),
    "offshore/invest/pt_pma": ("SUPPORTED_CANDIDATES", ("C2",)),
    # W-VO-E: the investor applying from abroad with the capital figures
    # `el.e28a.investment` actually reads. `full_capital` differs from
    # `offshore_application` in exactly the two amounts (the rule's own
    # bounds), which is what separates D12 from the Investor KITAS itself.
    "offshore/invest/pt_pma/full_capital": (
        "SUPPORTED_CANDIDATES",
        ("C2", "D12", "E28A"),
    ),
    # E28A own-shareholding step B: the two boundary witnesses answer like
    # `full_capital` on every pack up to seq-30, which ignores the fact.
    "offshore/invest/pt_pma/own_shareholding_9999999999": (
        "SUPPORTED_CANDIDATES",
        ("C2", "D12", "E28A"),
    ),
    "offshore/invest/pt_pma/own_shareholding_10000000000": (
        "SUPPORTED_CANDIDATES",
        ("C2", "D12", "E28A"),
    ),
    # W-VO-E: `hf.d12-onshore-conversion-excluded` is why D12 had no walk —
    # `wants_onshore_conversion`'s first option is `yes`, which excludes the
    # multiple-entry investment visa by regulation. Answering `no` is the
    # ordinary offshore applicant this product exists for.
    "offshore/invest/pt_pma/offshore_application": (
        "SUPPORTED_CANDIDATES",
        ("C2", "D12"),
    ),
    # PR-D4d (seq-21 corpus prep, unsigned — activation caveat in the PR
    # body): `el.e33c.world-figure-invitation` needs INVESTMENT purpose +
    # `sponsor.type eq GOVERNMENT`, so this is the `invest` walk that would
    # exercise it once seq-21 activates. Under the pack ACTUALLY signed
    # today (rulepack-prod-020, which reads no sponsor.type condition for
    # any INVESTMENT-purpose product), `sponsor.type` is a silent extra fact
    # and the walk answers exactly like its `pt_pma` sibling: C2.
    "offshore/invest/pt_pma/sponsor_government": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/invest/undecided": ("SUPPORTED_CANDIDATES", ("C2",)),
    # PR-D4c-2: the "I can't say yet" currency answer — the walk that used to
    # rest its zero-review-cost claim on a PR body, because the census could
    # not carry disclosure flags and so could only witness that the
    # ENGINE-level verdict does not move. It carries them now: this walk's own
    # fixture is pinned in `EXPECTED_DISCLOSED_REVIEW_FLAGS` below, and the
    # claim it proves is narrower than the PR body's — `still_unsure` costs no
    # NOT_CERTAIN flag (its literal is not `unsure`), but the walk raises
    # ACTIVITY_BOUNDARY anyway on `investment_vehicle = undecided`. Slice A1'
    # (gate vo-gate-a1's OBS-1 HIGH, cured 2026-09-19) put ACTIVITY_BOUNDARY
    # back in `HOLDING_DISCLOSED_FLAGS`, so at FUNNEL level this walk is one
    # of the six ACTIVITY_BOUNDARY holds — HUMAN_REVIEW_REQUIRED with
    # DISCLOSED_ACTIVITY_BOUNDARY_REVIEW, not a kept C2 with a condition. This
    # ENGINE-level row (unaffected by any disclosure flag) still reads C2:
    # neither amount fact is ever populated (`still_unsure` asks no further
    # question), and this branch's verdict is decided by
    # `family.sponsor_confirmed` alone, unaffected: C2, same as its
    # unmodified `undecided` sibling above.
    "offshore/invest/undecided/currency_still_unsure": (
        "SUPPORTED_CANDIDATES",
        ("C2",),
    ),
    # C1 gate (PR-D3): below-threshold walks for D3-1's re-route. Owner
    # ruling 2026-09-13 CLOSED the twin-base dead end this pattern first
    # produced (see WALK_DEAD_END_ALLOWLIST above) — `fact-mapper.ts` now
    # emits the twin basis's facts as KNOWN(0)/KNOWN(false), which resolves
    # `el.e33.property-basis`/`el.e33.deposit-basis` decisively instead of
    # leaving them unknown. `birth_date` is overridden past 55 on both so the
    # reason is the actual threshold story, not an unrelated AGE_BELOW_55.
    "offshore/invest/property/below_threshold": ("NO_SUPPORTED_PATH", ()),
    "offshore/invest/bank_deposit/below_threshold": ("NO_SUPPORTED_PATH", ()),
    # D3-2 (PR-D3): `other_paid_activity`'s first option is `yes`, so this
    # walk now routes to the two employment facts `el.e23-employment-support`
    # reads and `mapPurposes` emits EMPLOYMENT alone; both facts default to
    # `yes`/true (`answerFor`'s first-option rule), so E23 answers instead of
    # C6.
    # C2 gate (PR-D3): the `paid = no` walk that used to prove C6 was
    # deliverable — `offshore/other`'s own default now answers `yes` (D3-2,
    # EMPLOYMENT/E23, comment above).
    #
    # D4a (owner ruling SHWEB-20260911): this IS the corpus's transit walk.
    # `other_purpose`'s first option is `transit` (tree.ts), and `mapPurposes`
    # now maps it to the TRANSIT purpose instead of OTHER — so this walk no
    # longer reaches `el.c6.social` (`intent.purposes ∩ OTHER`) at all.
    # NO_SUPPORTED_PATH, not a regression: this synthetic identity's
    # nationality is not in `el.a1.tourism`'s ASEAN-adjacent list and its
    # `entry_pattern` is SINGLE, not `el.d1-multi-entry-support`'s required
    # MULTIPLE — so neither TRANSIT-covering product fires for THESE
    # answers. A1/D1 reachability under TRANSIT for an identity that DOES
    # clear those gates is verified separately (report only, not a new
    # pinned walk here).
    "offshore/other/no_paid_activity": ("NO_SUPPORTED_PATH", ()),
    # C6 regression walk (PR-D4d, coordinator-authorised scope addition):
    # PR-D4a repurposed `offshore/other/no_paid_activity` (above) to prove
    # the TRANSIT route instead, which silently dropped C6 from this
    # census — the rule itself never moved. `other_purpose = "medical"` (no
    # special-case mapping anywhere in fact-mapper.ts) plus
    # `other_paid_activity = "no"` keeps the purpose OTHER, so
    # `el.c6.social` answers again.
    "offshore/other/no_paid_activity/medical": ("SUPPORTED_CANDIDATES", ("C6",)),
    # C1 gate (PR-D3): the two negative D3-2 facts.
    "offshore/other": ("SUPPORTED_CANDIDATES", ("E23",)),
    "offshore/other/paid/employer_no": ("NO_SUPPORTED_PATH", ()),
    "offshore/other/paid/sponsor_unsure": ("NEEDS_INPUT", ()),
    # PR-D4d, work item 1 end to end: `other_paid_activity === "yes"` could
    # not answer `sponsor.type` at all before this PR. This walk answers
    # GOVERNMENT down that newly-added question — the second reachable path
    # (besides `work`) into seq-21's `el.e33a/b.government-*`/
    # `el.e23v.trade-office` (unsigned — activation caveat in the PR body).
    # Under the pack signed today, no EMPLOYMENT-purpose rule reads
    # sponsor.type, so the walk answers exactly like its `employer_no`
    # sibling's purpose-mate: E23.
    "offshore/other/paid/sponsor_government": ("SUPPORTED_CANDIDATES", ("E23",)),
    "offshore/remote": ("NO_SUPPORTED_PATH", ()),
    # W-VO-E: the digital nomad the remote branch was built for —
    # `el.e33g.remote-work` plus `hf.e33g`'s local-ownership exclusion,
    # answered the way a genuinely offshore-paid remote worker answers them.
    # Three of the four facts had to move: `remote_clients` already defaults
    # to `foreign`, but `work_payer`, `remote_compensation` and
    # `remote_pt_pma` all default to `yes`, and each alone excludes the
    # product — which left the highest-demand public product named by no walk
    # in the corpus.
    "offshore/remote/foreign_only": ("SUPPORTED_CANDIDATES", ("E33G",)),
    "offshore/remote/foreign_only/income_59999": ("SUPPORTED_CANDIDATES", ("E33G",)),
    "offshore/remote/foreign_only/income_60000": ("SUPPORTED_CANDIDATES", ("E33G",)),
    "offshore/retirement/bank_deposit": ("NO_SUPPORTED_PATH", ()),
    # D3-3 (PR-D3): now ALSO asks `family_sponsor_confirmed` (default "yes"),
    # and the corpus's canned passive-income default clears E33F's own
    # USD 3,000 floor too, so both products answer together.
    "offshore/retirement/bank_deposit/age64": (
        "SUPPORTED_CANDIDATES",
        ("E33E", "E33F"),
    ),
    # D3-3 (PR-D3): the funnel census's LARGEST dead end (30 production
    # walks) — below both E33 thresholds, cured only by the family-sponsor
    # fallback `property`/`bank_deposit`/`undecided` now all ask.
    "offshore/retirement/bank_deposit/age64/below_threshold": (
        "SUPPORTED_CANDIDATES",
        ("E33F",),
    ),
    "offshore/retirement/family_sponsor": ("NO_SUPPORTED_PATH", ()),
    "offshore/retirement/family_sponsor/age64": ("SUPPORTED_CANDIDATES", ("E33F",)),
    "offshore/retirement/passive_income": ("NO_SUPPORTED_PATH", ()),
    "offshore/retirement/passive_income/age64": ("SUPPORTED_CANDIDATES", ("E33F",)),
    "offshore/retirement/property": ("NO_SUPPORTED_PATH", ()),
    # D3-3 (PR-D3): CURED — `property` now asks `family_sponsor_confirmed`
    # (default "yes"), so this walk answers E33F instead of dead-ending.
    "offshore/retirement/property/age64": ("SUPPORTED_CANDIDATES", ("E33F",)),
    # C1 gate (PR-D3): the negative sponsor sub-branch. Owner ruling
    # 2026-09-13 CLOSED this (same twin-base fix as the invest walks above)
    # — `SPONSOR_REQUIRED` (`hf.e33f.sponsor-required`) now decides it, given
    # real copy in the same PR (previously unreachable, would have fallen
    # through to a raw code dump).
    "offshore/retirement/property/age64/sponsor_no": ("NO_SUPPORTED_PATH", ()),
    "offshore/retirement/undecided": ("NO_SUPPORTED_PATH", ()),
    # D3-3 (PR-D3): CURED — `undecided` now asks `retirement_undecided_basis`
    # first; its default "deposit_or_income" answer routes through the full
    # deposit-basis evidence set, clearing E33E, AND `family_sponsor_confirmed`
    # (default "yes") clears E33F too — both answer.
    "offshore/retirement/undecided/age64": (
        "SUPPORTED_CANDIDATES",
        ("E33E", "E33F"),
    ),
    "offshore/retirement/undecided/age64/family_sponsor": (
        "SUPPORTED_CANDIDATES",
        ("E33F",),
    ),
    "offshore/retirement/undecided/age64/still_unsure": ("NEEDS_INPUT", ()),
    "offshore/second_home/bank_deposit": ("SUPPORTED_CANDIDATES", ("E33",)),
    "offshore/second_home/property": ("SUPPORTED_CANDIDATES", ("E33",)),
    "offshore/study": ("SUPPORTED_CANDIDATES", ("E30", "E30A")),
    # W-VO-E: `el.e30e-*`/`el.e30f-*` both read `sponsor.type`, which the
    # study branch has asked all along — the corpus only ever answered its
    # first option (NONE), so two student products were unreachable through
    # the corpus while being one click away in the interview.
    "offshore/study/education_sponsor": (
        "SUPPORTED_CANDIDATES",
        ("E30", "E30A", "E30E", "E30F"),
    ),
    # W-VO-E: E30B shares the student SUPPORT rule with E30/E30A but carries
    # its own `hf.e30b-level-band` HARD FILTER (VOCATIONAL/UNDERGRADUATE/
    # POSTGRADUATE only). `study_level`'s first option is PRIMARY, so E30B
    # was excluded on every study walk — and E30A drops out here for the
    # mirror reason, its own level band.
    "offshore/study/vocational/education_sponsor": (
        "SUPPORTED_CANDIDATES",
        ("E30", "E30B", "E30E", "E30F"),
    ),
    # Seq-32 corpus growth (E30 level bands): the UNDERGRADUATE walk is the one that keeps E30B
    # reachable once seq-32 takes VOCATIONAL out of `hf.e30b-level-band`.  Up to seq-31 it answers
    # exactly like the vocational walk above (both levels clear E30B's band; E30A's band excludes
    # both); `_SEQ32_OUTCOME_CHANGES` moves it.
    "offshore/study/undergraduate/education_sponsor": (
        "SUPPORTED_CANDIDATES",
        ("E30", "E30B", "E30E", "E30F"),
    ),
    "offshore/tourism": ("SUPPORTED_CANDIDATES", ("C1",)),
    # W-VO-E: `el.d1-multi-entry-support`. `entry_pattern` is on the tourism
    # branch already; every walk answered SINGLE, its first option.
    "offshore/tourism/multiple_entry": ("SUPPORTED_CANDIDATES", ("C1", "D1")),
    # W-VO-E: `el.a1.tourism` — a visa-free nationality and a stay inside
    # the 30-day bound. The corpus default identity (IT, 121 days) clears
    # neither, so both visa-free arms were dark; `el.b1.tourism` rides the
    # same answers.
    "offshore/tourism/visa_free_30d": ("SUPPORTED_CANDIDATES", ("A1", "B1", "C1")),
    # W-VO-E: `el.b1.tourism` alone — Visa on Arrival's own 60-day bound,
    # with the corpus's default nationality.
    "offshore/tourism/voa_60d": ("SUPPORTED_CANDIDATES", ("B1", "C1")),
    # A4: the nine conditioning `review_gate` items keep the ENGINE state
    # unchanged (this is the pack's own verdict before any disclosure-flag
    # adapter runs; the FUNNEL side, checked by
    # `test_the_flagged_census_is_the_funnel_the_applicant_meets`, differs).
    "offshore/tourism/disclosed_conditions": ("SUPPORTED_CANDIDATES", ("C1",)),
    # A4: `criminal_record` alone. ENGINE state is unchanged too — the hold
    # is a FUNNEL-side adapter effect (`HOLDING_DISCLOSED_FLAGS`), never an
    # engine-level one.
    "offshore/tourism/disclosed_criminal": ("SUPPORTED_CANDIDATES", ("C1",)),
    # A4: `trip_scope: "multiple"` — byte-identical to `offshore/tourism`
    # except its own flag.
    "offshore/tourism/multi_purpose": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/work": ("SUPPORTED_CANDIDATES", ("E23",)),
    # PR-D4d (seq-21 corpus prep, unsigned — activation caveat in the PR
    # body). `el.e33a/b.government-*`/`el.e23v.trade-office` share an
    # IDENTICAL condition (EMPLOYMENT + sponsor.type eq GOVERNMENT), so this
    # one walk is the reachability proof for all three at once; the sibling
    # walk right below swaps in INDIVIDUAL for `el.e23u.diplomatic-
    # household` (E23U is the diplomat's household assistant — the sponsor
    # is an INDIVIDUAL, there is no `DIPLOMATIC` sponsor value). Under the
    # pack signed today, neither value is read by any rule, so both answer
    # exactly like the unmodified `offshore/work` walk above: E23.
    "offshore/work/sponsor_government": ("SUPPORTED_CANDIDATES", ("E23",)),
    "offshore/work/sponsor_individual": ("SUPPORTED_CANDIDATES", ("E23",)),
    # Work item 2, fourth bullet: leaving `sponsor.type` genuinely
    # UNRESOLVED (`unsure` -> UNVERIFIED) on a reaching tile must be
    # silence, never a hold — `offshore/work` above already proves the
    # honest-negative half (`NONE`, the question's first option). Under the
    # pack signed today this is a non-event (no EMPLOYMENT-purpose rule
    # reads sponsor.type yet), and it answers identically: E23.
    "offshore/work/sponsor_unsure": ("SUPPORTED_CANDIDATES", ("E23",)),
    "onshore/business": ("NO_SUPPORTED_PATH", ()),
    # D4a: the onshore family/diaspora walks default to SPOUSE — same
    # `family_sponsor_status_code` fix as the offshore SPOUSE/=IT walks
    # above.
    "onshore/diaspora": ("SUPPORTED_CANDIDATES", ("C1", "E31B")),
    "onshore/family": ("SUPPORTED_CANDIDATES", ("C1", "E31B")),
    "onshore/holdsPermit/current/tourism": ("SUPPORTED_CANDIDATES", ("C1",)),
    "onshore/holdsPermit/expired/tourism": ("SUPPORTED_CANDIDATES", ("C1",)),
    "onshore/invest": ("SUPPORTED_CANDIDATES", ("C2",)),
    # D3-2 (PR-D3): same route change as `offshore/other` above.
    "onshore/other": ("SUPPORTED_CANDIDATES", ("E23",)),
    "onshore/remote": ("NO_SUPPORTED_PATH", ()),
    "onshore/retirement": ("NO_SUPPORTED_PATH", ()),
    # D3-3 (PR-D3): this walk never overrides `retirement_basis`, so it
    # answers via the tree's own first-option default ("bank_deposit") —
    # same shape and same fix as `offshore/retirement/bank_deposit/age64`
    # above.
    "onshore/retirement/age64": ("SUPPORTED_CANDIDATES", ("E33E", "E33F")),
    "onshore/second_home": ("SUPPORTED_CANDIDATES", ("E33",)),
    "onshore/study": ("SUPPORTED_CANDIDATES", ("E30", "E30A")),
    "onshore/tourism": ("SUPPORTED_CANDIDATES", ("C1",)),
    "onshore/work": ("SUPPORTED_CANDIDATES", ("E23",)),
    # W-VO-Q (mission SAETTA-VO3): thirteen walks — the `capital_market`
    # vehicle's default walk and twelve over the ten seq-21 qualification
    # questions. On the pack signed TODAY (seq-20) none of the ten facts is
    # read by any rule, so every one of them answers exactly what its
    # branch's default walk answers — E23 on `work`, C2 on `invest`. What
    # they change is the CANDIDATE pack's answer, pinned per walk in
    # `test_seq21_pack.py`'s `EXPECTED_SEQ21_GAINS` and bound here by
    # `test_every_support_bearing_product_of_the_candidate_pack_is_named_by_some_walk`.
    "offshore/invest/pt_pma/below_published_threshold": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/invest/pt_pma/company_only": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/invest/pt_pma/foreign_branch_only": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/invest/pt_pma/ikn_subsidiary": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/invest/pt_pma/no_route": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/invest/pt_pma/sponsor_government/not_world_figure": (
        "SUPPORTED_CANDIDATES",
        ("C2",),
    ),
    "offshore/invest/capital_market": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/invest/capital_market/capital_market_only": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/work/no_government_collaboration": ("SUPPORTED_CANDIDATES", ("E23",)),
    "offshore/work/sponsor_government/invitation_only": ("SUPPORTED_CANDIDATES", ("E23",)),
    "offshore/work/sponsor_government/neither": ("SUPPORTED_CANDIDATES", ("E23",)),
    "offshore/work/sponsor_government/trade_office_only": ("SUPPORTED_CANDIDATES", ("E23",)),
    # E23V-DEFECT (seq-22): the trade-office applicant whose employer is
    # genuinely NOT an Indonesian entity — el.e23-employment-support already
    # requires `work.employer_is_indonesian_entity == true` on seq-20, so
    # this walk dead-ends on the generic cause. Measured
    # (`_decide` against `_signed_pack()`): NO_SUPPORTED_PATH, candidates
    # (), reason OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_PURPOSES.
    "offshore/work/sponsor_government/trade_office_only/employer_no": (
        "NO_SUPPORTED_PATH",
        (),
    ),
    "offshore/work/sponsor_individual/not_diplomatic": ("SUPPORTED_CANDIDATES", ("E23",)),
}

#: W-VO-Q (mission SAETTA-VO3): the walks whose outcome seq-21 changes, and
#: nothing else — every walk absent here answers on seq-21 exactly what it
#: answers on seq-20. Measured 2026-09-14 with the owner-signed
#: `rulepack-prod-021.signed.json` (payload fda8c312…98c7) as the highest
#: signed pack, at its own `signed_at`, and again against the unsigned
#: candidate source through `test_every_walk_ends_in_its_pinned_outcome_on_
#: the_candidate_pack` (identical payload, so identical answers).
#:
#: Every change ADDS one of the nine products seq-21 makes supportable, on
#: the answer that product's own rule reads (FACTS-FOR-THE-TREE.md), and no
#: walk loses a candidate. The corpus answers each new yes/no question with
#: its first option, "yes", which is why the default `work`, paid `other`
#: and INVESTMENT-purpose walks gain E33B or E28B/D/F; the one-product walks
#: and the honest "no" walks are the scenarios in `generate-walk-corpus.ts`.
#: One STATE moves: `offshore/other/paid/sponsor_unsure` was NEEDS_INPUT on
#: the uncertified E23 sponsor answer and is now answered by E33B, whose
#: government-collaboration question the walk's NONE sponsor now asks.
_SEQ21_OUTCOME_CHANGES: dict[str, tuple[str, tuple[str, ...]]] = {
    "offshore/business/exploring": ("SUPPORTED_CANDIDATES", ("E28B", "E28D", "E28F")),
    "offshore/invest/capital_market": ("SUPPORTED_CANDIDATES", ("C2", "E28B", "E28D", "E28F")),
    "offshore/invest/capital_market/capital_market_only": ("SUPPORTED_CANDIDATES", ("C2", "E28C")),
    "offshore/invest/family": ("SUPPORTED_CANDIDATES", ("C2", "E28B", "E28D", "E28F")),
    "offshore/invest/merit": ("SUPPORTED_CANDIDATES", ("C2", "E28B", "E28D", "E28F")),
    "offshore/invest/merit/currency_usd": ("SUPPORTED_CANDIDATES", ("C2", "E28B", "E28D", "E28F")),
    "offshore/invest/pt_pma": ("SUPPORTED_CANDIDATES", ("C2", "E28B", "E28D", "E28F")),
    "offshore/invest/pt_pma/company_only": ("SUPPORTED_CANDIDATES", ("C2", "E28B")),
    "offshore/invest/pt_pma/foreign_branch_only": ("SUPPORTED_CANDIDATES", ("C2", "E28D")),
    "offshore/invest/pt_pma/full_capital": (
        "SUPPORTED_CANDIDATES",
        ("C2", "D12", "E28A", "E28B", "E28D", "E28F"),
    ),
    "offshore/invest/pt_pma/own_shareholding_9999999999": (
        "SUPPORTED_CANDIDATES",
        ("C2", "D12", "E28A", "E28B", "E28D", "E28F"),
    ),
    "offshore/invest/pt_pma/own_shareholding_10000000000": (
        "SUPPORTED_CANDIDATES",
        ("C2", "D12", "E28A", "E28B", "E28D", "E28F"),
    ),
    "offshore/invest/pt_pma/ikn_subsidiary": ("SUPPORTED_CANDIDATES", ("C2", "E28B", "E28F")),
    "offshore/invest/pt_pma/offshore_application": (
        "SUPPORTED_CANDIDATES",
        ("C2", "D12", "E28B", "E28D", "E28F"),
    ),
    "offshore/invest/pt_pma/sponsor_government": (
        "SUPPORTED_CANDIDATES",
        ("C2", "E28B", "E28D", "E28F", "E33C"),
    ),
    "offshore/invest/pt_pma/sponsor_government/not_world_figure": (
        "SUPPORTED_CANDIDATES",
        ("C2", "E28B", "E28D", "E28F"),
    ),
    "offshore/invest/undecided": ("SUPPORTED_CANDIDATES", ("C2", "E28B", "E28D", "E28F")),
    "offshore/invest/undecided/currency_still_unsure": (
        "SUPPORTED_CANDIDATES",
        ("C2", "E28B", "E28D", "E28F"),
    ),
    "offshore/other": ("SUPPORTED_CANDIDATES", ("E23", "E33B")),
    "offshore/other/paid/sponsor_government": ("SUPPORTED_CANDIDATES", ("E23", "E23V", "E33A")),
    "offshore/other/paid/sponsor_unsure": ("SUPPORTED_CANDIDATES", ("E33B",)),
    "offshore/work": ("SUPPORTED_CANDIDATES", ("E23", "E33B")),
    "offshore/work/sponsor_government": ("SUPPORTED_CANDIDATES", ("E23", "E23V", "E33A")),
    "offshore/work/sponsor_government/invitation_only": ("SUPPORTED_CANDIDATES", ("E23", "E33A")),
    "offshore/work/sponsor_government/trade_office_only": ("SUPPORTED_CANDIDATES", ("E23", "E23V")),
    "offshore/work/sponsor_individual": ("SUPPORTED_CANDIDATES", ("E23", "E23U")),
    "onshore/invest": ("SUPPORTED_CANDIDATES", ("C2", "E28B", "E28D", "E28F")),
    "onshore/other": ("SUPPORTED_CANDIDATES", ("E23", "E33B")),
    "onshore/work": ("SUPPORTED_CANDIDATES", ("E23", "E33B")),
}

#: E23V-DEFECT (mission seq-22): seq-22's changes over seq-20, identical to
#: `_SEQ21_OUTCOME_CHANGES` with three additions.
#:
#: 1. The walk seq-21 added AFTER it (mission seq-22, corpus 111 -> 112) and
#:    never itself moved on seq-21. `fold_pack_seq22.py` scopes
#:    `hf.employment-without-indonesian-sponsor` to `("E23", "E33B")` only
#:    (E23V removed, DEFECT 1 cured), so this trade-office applicant's
#:    honest `work.employer_is_indonesian_entity == false` no longer
#:    excludes E23V — the walk answers instead of dead-ending.
#: 2. and 3. D23 "OPTION B-STUDIO" (2026-09-16, DEFECT 3's redesign): the two
#:    `offshore/invest/{property,bank_deposit}/below_threshold` walks move
#:    from `NO_SUPPORTED_PATH` to `HUMAN_REVIEW_REQUIRED`, held by
#:    `review.e33.below-threshold-studio` (`SECOND_HOME_BELOW_THRESHOLD_
#:    STUDIO`) — each walk's own DECLARED figure (property 500_000 <
#:    1_000_000; deposit 50_000 < 130_000) is below its own threshold, and
#:    the twin basis's SYNTHESISED `known(0)` conjunct is along for the ride,
#:    never the cause (see `fold_pack_seq22.py`'s DEFECT 3). Neither walk had
#:    a candidate to lose. Measured against `rulepack-prod-022.source.json`.
_SEQ22_OUTCOME_CHANGES: dict[str, tuple[str, tuple[str, ...]]] = {
    **_SEQ21_OUTCOME_CHANGES,
    "offshore/work/sponsor_government/trade_office_only/employer_no": (
        "SUPPORTED_CANDIDATES",
        ("E23V",),
    ),
    "offshore/invest/property/below_threshold": ("HUMAN_REVIEW_REQUIRED", ()),
    "offshore/invest/bank_deposit/below_threshold": ("HUMAN_REVIEW_REQUIRED", ()),
}

#: A8-1 (seq-23 candidate): empty, confirmed by running the candidate
#: replay — none of the 82 corpus walks exercise any of the eight
#: REQUIRE_REVIEW rules this fold retires (calling-visa, citizenship
#: conflict, active overstay, minor-without-guardian, bridging adverse
#: history, e33 employment, e33g local-market/company), so no walk's
#: (state, candidates) pair moves off `_EXPECTED_OUTCOME_ON_SEQ20` /
#: `_SEQ22_OUTCOME_CHANGES`.
_SEQ23_OUTCOME_CHANGES: dict[str, tuple[str, tuple[str, ...]]] = {}

#: seq-24 (2026-09-27, Zero's E33F ruling): ONE walk moves over seq-23 —
#: `offshore/retirement/property/age64/sponsor_no`. The retiree who answered
#: the sponsor question "no" used to dead-end on `hf.e33f.sponsor-required`
#: (`SPONSOR_REQUIRED`, NO_SUPPORTED_PATH, nothing to lose); with that rule
#: retired and `el.e33f.retirement` no longer reading
#: `family.sponsor_confirmed`, the walk's own age (64) and passive income clear
#: the route and E33F is its candidate. Measured against
#: `rulepack-prod-024.source.json` (candidate replay), never assumed. The
#: other retirement walks already named E33F (or dead-end on the income/age
#: filters, which stay) and do not move.
_SEQ24_OUTCOME_CHANGES: dict[str, tuple[str, tuple[str, ...]]] = {
    "offshore/retirement/property/age64/sponsor_no": ("SUPPORTED_CANDIDATES", ("E33F",)),
}

EXPECTED_OUTCOME_BY_SEQUENCE: dict[int, dict[str, tuple[str, tuple[str, ...]]]] = {
    20: _EXPECTED_OUTCOME_ON_SEQ20,
    21: {**_EXPECTED_OUTCOME_ON_SEQ20, **_SEQ21_OUTCOME_CHANGES},
    22: {**_EXPECTED_OUTCOME_ON_SEQ20, **_SEQ22_OUTCOME_CHANGES},
    23: {**_EXPECTED_OUTCOME_ON_SEQ20, **_SEQ22_OUTCOME_CHANGES, **_SEQ23_OUTCOME_CHANGES},
    24: {
        **_EXPECTED_OUTCOME_ON_SEQ20,
        **_SEQ22_OUTCOME_CHANGES,
        **_SEQ23_OUTCOME_CHANGES,
        **_SEQ24_OUTCOME_CHANGES,
    },
}
# seq-25 re-stamps the 18 portal sources from the 2026-10-07 read ledger and moves
# no rule and no product — every seq-24 pin is reproduced byte-for-byte.
EXPECTED_OUTCOME_BY_SEQUENCE[25] = EXPECTED_OUTCOME_BY_SEQUENCE[24]
EXPECTED_OUTCOME_BY_SEQUENCE[26] = EXPECTED_OUTCOME_BY_SEQUENCE[25]
#: PR-11 (Visa Oracle retirement audit, 2026-10-11): 13 retirement
#: walks at age 64, one per side of each bound the pack draws. Every row is the
#: engine's own replay, then checked against the rule text it exercises:
#: `el.e33e.retirement` = deposit >= 50,000 AND state bank AND own name AND
#: income >= 3,000; `el.e33f.retirement` = income >= 3,000 alone. A basis
#: other than `bank_deposit` and `undecided` asserts the deposit trio
#: KNOWN(0)/KNOWN(false) (`depositBasisDecisivelyNotChosen`), so those walks can
#: never name E33E; `undecided` (deposit_or_income) leaves the deposit open and
#: is the one non-bank_deposit walk that does reach E33E.
_E33E_AND_E33F = ("SUPPORTED_CANDIDATES", ("E33E", "E33F"))
_E33F_ONLY = ("SUPPORTED_CANDIDATES", ("E33F",))
_INCOME_BELOW_FLOOR = ("NO_SUPPORTED_PATH", ())  # RETIREMENT_INCOME_BELOW_THRESHOLD
_PR11_RETIREMENT_OUTCOMES: dict[str, tuple[str, tuple[str, ...]]] = {
    "offshore/retirement/bank_deposit/age64/deposit_passing": _E33E_AND_E33F,
    "offshore/retirement/bank_deposit/age64/deposit_49999": _E33F_ONLY,
    "offshore/retirement/bank_deposit/age64/deposit_50000": _E33E_AND_E33F,
    "offshore/retirement/bank_deposit/age64/state_bank_no": _E33F_ONLY,
    "offshore/retirement/bank_deposit/age64/own_name_no": _E33F_ONLY,
    "offshore/retirement/bank_deposit/age64/income_3000": _E33E_AND_E33F,
    "offshore/retirement/bank_deposit/age64/income_2999": _INCOME_BELOW_FLOOR,
    "offshore/retirement/passive_income/age64/income_3000": _E33F_ONLY,
    "offshore/retirement/passive_income/age64/income_2999": _INCOME_BELOW_FLOOR,
    "offshore/retirement/property/age64/income_3000": _E33F_ONLY,
    "offshore/retirement/family_sponsor/age64/income_3000": _E33F_ONLY,
    "offshore/retirement/family_sponsor/age64/income_2999": _INCOME_BELOW_FLOOR,
    "offshore/retirement/undecided/age64/deposit_or_income_passing": _E33E_AND_E33F,
}
EXPECTED_OUTCOME_BY_SEQUENCE[27] = EXPECTED_OUTCOME_BY_SEQUENCE[26]
# seq-28 Step C: once Step B's two income-boundary walks are present,
# only the 59,999 USD walk changes state.  The 60,000 USD walk remains E33G,
# inherited from seq-27 through the dictionary expansion.
_SEQ28_E33G_59999_WALK = "offshore/remote/foreign_only/income_59999"
EXPECTED_OUTCOME_BY_SEQUENCE[28] = {
    **EXPECTED_OUTCOME_BY_SEQUENCE[27],
    _SEQ28_E33G_59999_WALK: ("NO_SUPPORTED_PATH", ()),
}
# seq-29 (measured on the candidate replay, 132 walks): five walks lose a product and no
# walk changes state. E31J is excluded for an adult sibling (hf.e31j-adult-excluded), E31D for
# a step-parent who is not Indonesian (hf.e31d-sponsor-not-indonesian), E28F for an IKN
# subsidiary with no foreign parent company (el.e28f.ikn-subsidiary). The E31E reason scoping
# moves no walk: the family walks answer a 121-day stay that C1 covers.
_SEQ29_OUTCOME_CHANGES: dict[str, tuple[str, tuple[str, ...]]] = {
    "offshore/diaspora/SIBLING/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/family/SIBLING/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/diaspora/STEPCHILD/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/family/STEPCHILD/spNat=IT": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/invest/pt_pma/ikn_subsidiary": ("SUPPORTED_CANDIDATES", ("C2", "E28B")),
}
EXPECTED_OUTCOME_BY_SEQUENCE[29] = {
    **EXPECTED_OUTCOME_BY_SEQUENCE[28],
    **_SEQ29_OUTCOME_CHANGES,
}
# seq-30 (SEQ29-D1): `el.e28d.branch-or-subsidiary` and `el.e28f.ikn-subsidiary` now read
# `investment.proposed_role in [SHAREHOLDER_DIRECTOR, SHAREHOLDER_COMMISSIONER]` (`on_unknown:
# NEEDS_INPUT`), so the five invest walks whose vehicle does not ask `investment_role`
# (`investment.proposed_role` is `UNKNOWN NOT_ASKED`) drop E28D and E28F from
# `SUPPORTED_CANDIDATES` while E28B remains supported.
_SEQ30_OUTCOME_CHANGES: dict[str, tuple[str, tuple[str, ...]]] = {
    "offshore/invest/family": ("SUPPORTED_CANDIDATES", ("C2", "E28B")),
    "offshore/invest/merit": ("SUPPORTED_CANDIDATES", ("C2", "E28B")),
    "offshore/invest/merit/currency_usd": ("SUPPORTED_CANDIDATES", ("C2", "E28B")),
    "offshore/invest/undecided": ("SUPPORTED_CANDIDATES", ("C2", "E28B")),
    "offshore/invest/undecided/currency_still_unsure": ("SUPPORTED_CANDIDATES", ("C2", "E28B")),
}
EXPECTED_OUTCOME_BY_SEQUENCE[30] = {
    **EXPECTED_OUTCOME_BY_SEQUENCE[29],
    **_SEQ30_OUTCOME_CHANGES,
}
# seq-31 (E28A own-shareholding): `el.e28a.investment` and the new
# `hf.e28a.own-shareholding-below-min` read `investment.own_shareholding_idr` against IDR
# 10,000,000,000 instead of the company-level `investment.investment_capital_idr`. Measured on
# the candidate replay of the 182-walk corpus (whose default own-shareholding answer is
# IDR 10,000,000,000): exactly one walk loses E28A, the 9,999,999,999 boundary witness one
# rupiah under the floor, and no walk changes state. Walks on vehicles that never ask the
# question leave the fact NOT_ASKED and do not move (see test_seq31_pack.py).
_SEQ31_OUTCOME_CHANGES: dict[str, tuple[str, tuple[str, ...]]] = {
    "offshore/invest/pt_pma/own_shareholding_9999999999": (
        "SUPPORTED_CANDIDATES",
        ("C2", "D12", "E28B", "E28D", "E28F"),
    ),
}
EXPECTED_OUTCOME_BY_SEQUENCE[31] = {
    **EXPECTED_OUTCOME_BY_SEQUENCE[30],
    **_SEQ31_OUTCOME_CHANGES,
}
# seq-32 (C2 without a sponsor, D2 multiple-entry, D12 180 days per entry, E30 level bands):
# measured on the candidate replay of the 183-walk corpus (the undergraduate study walk is new),
# 15 rows move (counting the new walk).  Nine business-visitor
# walks that answered "no local compensation" on a SINGLE entry swap D2 for C2 (D2 is multiple
# entry only; C2 needs no sponsor), the `/multiple` walk gains C2 beside D1/D2, the offshore-
# application explorer without a sponsor gains C2 beside D12, and the no-route explorer now has
# C2 instead of D12_NOT_CONVERTIBLE.  The 181-day explorer loses D12 (180 days per entry; its
# boundary partner, the 180-day walk, keeps C2 + D12).  The three study walks drop the generic E30 (and E30E/F);
# the vocational walk keeps E30 and loses E30B/E30E/E30F.
_SEQ32_OUTCOME_CHANGES: dict[str, tuple[str, tuple[str, ...]]] = {
    "offshore/business/conference/no_local_compensation": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/business/negotiation/no_local_compensation": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/business/no_local_compensation": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/business/no_local_compensation/stay_180": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/business/other/no_local_compensation": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/business/training/no_local_compensation": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/business/no_local_compensation/multiple": (
        "SUPPORTED_CANDIDATES",
        ("C2", "D1", "D2"),
    ),
    "offshore/business/exploring/offshore_application/sponsor_no": (
        "SUPPORTED_CANDIDATES",
        ("C2", "D12"),
    ),
    "offshore/business/exploring/offshore_application/stay_361": (
        "SUPPORTED_CANDIDATES",
        ("E28B", "E28D", "E28F"),
    ),
    "offshore/business/exploring/sponsor_no/no_route": ("SUPPORTED_CANDIDATES", ("C2",)),
    "offshore/study": ("SUPPORTED_CANDIDATES", ("E30A",)),
    "offshore/study/education_sponsor": ("SUPPORTED_CANDIDATES", ("E30A",)),
    "onshore/study": ("SUPPORTED_CANDIDATES", ("E30A",)),
    # Generic E30 for a vocational student records TODAY'S behaviour, not a verified route: the E30
    # card is NOT_FOUND and law/E30/GUIDE.md never offers it; exclude-or-review is an open owner
    # decision (PENDING-ARMS row of PR #8908, item 6).
    "offshore/study/vocational/education_sponsor": ("SUPPORTED_CANDIDATES", ("E30",)),
    "offshore/study/undergraduate/education_sponsor": ("SUPPORTED_CANDIDATES", ("E30B",)),
}
EXPECTED_OUTCOME_BY_SEQUENCE[32] = {
    **EXPECTED_OUTCOME_BY_SEQUENCE[31],
    **_SEQ32_OUTCOME_CHANGES,
}
#: PR-12 (visa-night work family, 2026-10-13): the 12 E23-family work-tile walks.
#: Every row is the engine's own replay on each pinned sequence's source pack
#: (seq-20..29), never the audit's seq-27 prediction copied: seq-20 reads none
#: of the sponsor qualification facts, so it differs from seq-21..29, which
#: share one table. The pins record behaviour, not a legal claim: the
#: `payer_unsure` walk is SUPPORTED [E33B] from seq-21 because E33B reads the
#: government-collaboration answer and never the payer, while the same unsure
#: payer on the `no_government_collaboration` walk leaves nothing to name and
#: asks for the employer fact.
_PR12_WORK_OUTCOMES: dict[str, tuple[str, tuple[str, ...]]] = {
    "offshore/work/payer_no": ("NO_SUPPORTED_PATH", ()),
    "offshore/work/payer_unsure": ("SUPPORTED_CANDIDATES", ("E33B",)),
    "offshore/work/no_government_collaboration/payer_unsure": ("NEEDS_INPUT", ()),
    "offshore/work/no_government_collaboration/sponsor_confirmed_unsure": ("NEEDS_INPUT", ()),
    "offshore/work/no_government_collaboration/sponsor_confirmed_no": ("NO_SUPPORTED_PATH", ()),
    "offshore/work/sponsor_employer": ("SUPPORTED_CANDIDATES", ("E23",)),
    "offshore/work/sponsor_employer/employer_no": ("NO_SUPPORTED_PATH", ()),
    "offshore/work/sponsor_employer/sponsor_confirmed_no": ("NO_SUPPORTED_PATH", ()),
    "offshore/work/sponsor_individual/employer_no": ("SUPPORTED_CANDIDATES", ("E23U",)),
    "onshore/work/sponsor_individual": ("SUPPORTED_CANDIDATES", ("E23", "E23U")),
    "onshore/work/sponsor_government/trade_office_only": ("SUPPORTED_CANDIDATES", ("E23", "E23V")),
    "offshore/other/paid/sponsor_individual": ("SUPPORTED_CANDIDATES", ("E23", "E23U")),
}
_PR12_WORK_OUTCOMES_SEQ20: dict[str, tuple[str, tuple[str, ...]]] = {
    **_PR12_WORK_OUTCOMES,
    "offshore/work/payer_unsure": ("NEEDS_INPUT", ()),
    "offshore/work/sponsor_individual/employer_no": ("NO_SUPPORTED_PATH", ()),
    "onshore/work/sponsor_individual": ("SUPPORTED_CANDIDATES", ("E23",)),
    "onshore/work/sponsor_government/trade_office_only": ("SUPPORTED_CANDIDATES", ("E23",)),
    "offshore/other/paid/sponsor_individual": ("SUPPORTED_CANDIDATES", ("E23",)),
}
#: T06 (visa-night visit family, 2026-10-14): 27 walks, one per side of every stay
#: bound and entry pattern of the visit rules, plus the `business_activity` and
#: `other_purpose` answers no walk gave. Every row is the engine's own replay on
#: seq-20..29, then read against the rule it exercises: A1 (SG, <= 30), B1 (<= 60),
#: C1 (<= 180), D2 (<= 180), D1 (MULTIPLE, <= 180), C6 (OTHER, <= 180), D12 (<= 360 up to
#: seq-31, <= 180 from seq-32; the current explorer walks cover the original 180 and the out-of-range 361 days).
#: Only the explorer's 361-day walk differs by sequence: seq-20 has no investor
#: route question, seq-21+ names the E28 products. The six `other_purpose` walks
#: and the two non-meeting `business_activity` walks raise ACTIVITY_BOUNDARY, so
#: they are engine-supported and funnel-held (see the flag table).
_T06_VISIT_OUTCOMES: dict[str, tuple[str, tuple[str, ...]]] = {
    "offshore/tourism/sg/stay_30": ("SUPPORTED_CANDIDATES", ("A1", "B1", "C1")),
    "offshore/tourism/sg/stay_31": ("SUPPORTED_CANDIDATES", ("B1", "C1")),
    "offshore/tourism/stay_60": ("SUPPORTED_CANDIDATES", ("B1", "C1")),
    "offshore/tourism/stay_61": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/tourism/stay_180": ("SUPPORTED_CANDIDATES", ("C1",)),
    "offshore/tourism/stay_181": ("NO_SUPPORTED_PATH", ()),
    "offshore/tourism/voa_60d/multiple": ("SUPPORTED_CANDIDATES", ("B1", "C1", "D1")),
    "offshore/tourism/stay_180/multiple": ("SUPPORTED_CANDIDATES", ("C1", "D1")),
    "offshore/tourism/stay_181/multiple": ("NO_SUPPORTED_PATH", ()),
    "offshore/business/no_local_compensation/stay_180": ("SUPPORTED_CANDIDATES", ("D2",)),
    "offshore/business/no_local_compensation/stay_181": ("NO_SUPPORTED_PATH", ()),
    "offshore/business/no_local_compensation/multiple": ("SUPPORTED_CANDIDATES", ("D1", "D2")),
    "offshore/business/negotiation/no_local_compensation": ("SUPPORTED_CANDIDATES", ("D2",)),
    "offshore/business/conference/no_local_compensation": ("SUPPORTED_CANDIDATES", ("D2",)),
    "offshore/business/training/no_local_compensation": ("SUPPORTED_CANDIDATES", ("D2",)),
    "offshore/business/other/no_local_compensation": ("SUPPORTED_CANDIDATES", ("D2",)),
    "offshore/business/exploring/offshore_application/stay_180": (
        "SUPPORTED_CANDIDATES",
        ("C2", "D12"),
    ),
    "offshore/business/exploring/offshore_application/stay_361": (
        "SUPPORTED_CANDIDATES",
        ("E28B", "E28D", "E28F"),
    ),
    "offshore/other/transit/multiple": ("SUPPORTED_CANDIDATES", ("D1",)),
    "offshore/other/medical/stay_180": ("SUPPORTED_CANDIDATES", ("C6",)),
    "offshore/other/medical/stay_181": ("NO_SUPPORTED_PATH", ()),
    "offshore/other/volunteer": ("NEEDS_INPUT", ()),
    "offshore/other/religious": ("SUPPORTED_CANDIDATES", ("C6",)),
    "offshore/other/arts_sport": ("SUPPORTED_CANDIDATES", ("C6",)),
    "offshore/other/journalism": ("SUPPORTED_CANDIDATES", ("C6",)),
    "offshore/other/crew": ("SUPPORTED_CANDIDATES", ("C6",)),
    "offshore/other/other": ("SUPPORTED_CANDIDATES", ("C6",)),
}
_T06_EXPLORER_361 = "offshore/business/exploring/offshore_application/stay_361"
_T06_EXPLORER_361_SEQ20_REASONS = ("E28A_PAID_CAPITAL_BELOW_MIN", "E28A_TOTAL_INVESTMENT_BELOW_MIN")
#: The stay and nationality each boundary walk is NAMED for, read back from the
#: committed fixture: a regenerated corpus that moved a witness off its bound
#: (30 -> 29, 61 -> 121) keeps every outcome pin green, so the bound is pinned too.
_T06_BOUNDS: dict[str, tuple[int, tuple[str, ...]]] = {
    "offshore/tourism/sg/stay_30": (30, ("SG",)),
    "offshore/tourism/sg/stay_31": (31, ("SG",)),
    "offshore/tourism/stay_60": (60, ("IT",)),
    "offshore/tourism/stay_61": (61, ("IT",)),
    "offshore/tourism/stay_180": (180, ("IT",)),
    "offshore/tourism/stay_181": (181, ("IT",)),
    "offshore/tourism/voa_60d/multiple": (45, ("IT",)),
    "offshore/tourism/stay_180/multiple": (180, ("IT",)),
    "offshore/tourism/stay_181/multiple": (181, ("IT",)),
    "offshore/business/no_local_compensation/stay_180": (180, ("IT",)),
    "offshore/business/no_local_compensation/stay_181": (181, ("IT",)),
    "offshore/business/exploring/offshore_application/stay_180": (180, ("IT",)),
    "offshore/business/exploring/offshore_application/stay_361": (361, ("IT",)),
    "offshore/other/medical/stay_180": (180, ("IT",)),
    "offshore/other/medical/stay_181": (181, ("IT",)),
}
_T06_VISIT_OUTCOMES_SEQ20: dict[str, tuple[str, tuple[str, ...]]] = {
    **_T06_VISIT_OUTCOMES,
    _T06_EXPLORER_361: ("NO_SUPPORTED_PATH", ()),
}
#: Seq-32 moves 7 of the T06 walks (the 5 single-entry business visitors swap D2 for C2, the
#: `/multiple` one gains C2, the 361-day explorer remains outside D12); the other 20
#: keep the table above.  Sourced from `_SEQ32_OUTCOME_CHANGES` so the two cannot disagree.
_T06_VISIT_OUTCOMES_SEQ32: dict[str, tuple[str, tuple[str, ...]]] = {
    label: _SEQ32_OUTCOME_CHANGES.get(label, row) for label, row in _T06_VISIT_OUTCOMES.items()
}
#: The C6 walks and the flagged walks, named once: the flag table, the C6 witness
#: pin and the funnel reasons below all read them.
_T06_C6_WALKS = tuple(
    label for label, (_state, candidates) in _T06_VISIT_OUTCOMES.items() if candidates == ("C6",)
)
_T06_FLAGGED_WALKS = (
    *_T06_C6_WALKS,
    "offshore/other/volunteer",
    "offshore/other/medical/stay_181",
    "offshore/business/training/no_local_compensation",
    "offshore/business/other/no_local_compensation",
)
#: PR-13 (visa-night work family, 2026-10-15): 9 walks that answer a GLOBAL filter on
#: the employment tile (nationality, overstay, minor, criminal record) or the paid
#: `other` walk's medical purpose. Every row is the engine's own replay on seq-20..29
#: (never the audit's seq-27 prediction copied), as (state, candidates, no-path reason
#: codes, review reason codes). The global no-path causes land at seq-23: seq-20..22 end
#: the calling-visa and overstay walks in HUMAN_REVIEW_REQUIRED (CALLING_VISA_REVIEW /
#: ACTIVE_OVERSTAY), seq-23..29 name the cause. seq-20 has no E33B, so the two SUPPORTED
#: walks lose it there. Measured on this corpus: `OVERSTAY_EXCEEDS_60_DAYS` sits beside
#: the settle-first cause only past 60 days, and the Indonesian-citizen walk names its
#: cause on every sequence. The two SUPPORTED walks are held only at FUNNEL level, by
#: the disclosure flag they carry (see the flag and funnel tables).
_PR13_ROW = tuple[str, tuple[str, ...], tuple[str, ...], tuple[str, ...]]
_PR13_OVERSTAY_WALKS = (
    "onshore/work/overstay_30",
    "onshore/work/overstay_61",
    "onshore/work/sponsor_government/trade_office_only/overstay_61",
)
_PR13_FLAGGED_WALKS = ("offshore/work/disclosed_criminal", "offshore/other/paid/medical")
_PR13_GLOBAL_FILTER_ROWS: dict[str, _PR13_ROW] = {
    "offshore/work/nationality_id": (
        "NO_SUPPORTED_PATH",
        (),
        ("APPLICANT_IS_INDONESIAN_CITIZEN",),
        (),
    ),
    "offshore/work/nationality_calling_visa": (
        "NO_SUPPORTED_PATH",
        (),
        ("CALLING_VISA_NATIONALITY_NOT_ASSESSED",),
        (),
    ),
    "onshore/work/overstay_30": ("NO_SUPPORTED_PATH", (), ("ACTIVE_OVERSTAY_SETTLE_FIRST",), ()),
    "onshore/work/overstay_61": (
        "NO_SUPPORTED_PATH",
        (),
        ("ACTIVE_OVERSTAY_SETTLE_FIRST", "OVERSTAY_EXCEEDS_60_DAYS"),
        (),
    ),
    "offshore/work/minor": ("NEEDS_INPUT", (), (), ()),
    "offshore/work/minor/guardian_no": (
        "HUMAN_REVIEW_REQUIRED",
        (),
        (),
        ("MINOR_GUARDIAN_PRIVACY_REVIEW",),
    ),
    "offshore/work/disclosed_criminal": ("SUPPORTED_CANDIDATES", ("E23", "E33B"), (), ()),
    "onshore/work/sponsor_government/trade_office_only/overstay_61": (
        "NO_SUPPORTED_PATH",
        (),
        ("ACTIVE_OVERSTAY_SETTLE_FIRST", "OVERSTAY_EXCEEDS_60_DAYS"),
        (),
    ),
    "offshore/other/paid/medical": ("SUPPORTED_CANDIDATES", ("E23", "E33B"), (), ()),
}
_PR13_REVIEW_BEFORE_SEQ23: dict[str, _PR13_ROW] = {
    "offshore/work/nationality_calling_visa": (
        "HUMAN_REVIEW_REQUIRED",
        (),
        (),
        ("CALLING_VISA_REVIEW",),
    ),
    **dict.fromkeys(_PR13_OVERSTAY_WALKS, ("HUMAN_REVIEW_REQUIRED", (), (), ("ACTIVE_OVERSTAY",))),
}


def _pr13_rows(sequence: int) -> dict[str, _PR13_ROW]:
    """The nine PR-13 rows as measured on ``sequence`` (20..29)."""

    rows = dict(_PR13_GLOBAL_FILTER_ROWS)
    if sequence < 23:
        rows.update(_PR13_REVIEW_BEFORE_SEQ23)
    if sequence == 20:
        for label in _PR13_FLAGGED_WALKS:
            rows[label] = ("SUPPORTED_CANDIDATES", ("E23",), (), ())
    return rows


def _pr13_outcomes(sequence: int) -> dict[str, tuple[str, tuple[str, ...]]]:
    return {label: (row[0], row[1]) for label, row in _pr13_rows(sequence).items()}


# The sequences share one corpus, so every one of them pins the 13 PR-11 walks and the 12
# PR-12 walks; the replay tests
# `test_retirement_walks_replay_to_their_pins_on_every_pinned_sequence` and
# `test_the_e23_work_walks_replay_to_their_pins_on_every_pinned_sequence` re-measure
# them (and the full state census) on each pinned sequence that has a source pack.
# Only the five offshore survey walks differ from the signed sequence 36.
_SEQ37_SURVEY_OUTCOMES: dict[str, tuple[str, tuple[str, ...]]] = {
    "offshore/business/exploring": ("SUPPORTED_CANDIDATES", ("E28B", "E28D", "E28F")),
    "offshore/business/exploring/offshore_application": ("SUPPORTED_CANDIDATES", ("C12", "D12")),
    "offshore/business/exploring/offshore_application/sponsor_no": ("SUPPORTED_CANDIDATES", ("D12",)),
    "offshore/business/exploring/offshore_application/stay_180": ("SUPPORTED_CANDIDATES", ("D12",)),
    "offshore/business/exploring/sponsor_no/no_route": ("NO_SUPPORTED_PATH", ()),
}


def _t06_visit_outcomes(sequence: int) -> dict[str, tuple[str, tuple[str, ...]]]:
    if sequence == 20:
        return _T06_VISIT_OUTCOMES_SEQ20
    if sequence >= 37:
        return {key: _SEQ37_SURVEY_OUTCOMES.get(key, value) for key, value in _T06_VISIT_OUTCOMES_SEQ32.items()}
    return _T06_VISIT_OUTCOMES_SEQ32 if sequence >= 32 else _T06_VISIT_OUTCOMES


EXPECTED_OUTCOME_BY_SEQUENCE[33] = {
    **EXPECTED_OUTCOME_BY_SEQUENCE[32],
    # `mapRequestedProductCode` now emits `KNOWN("E28A")` for onshore PT PMA
    # conversion walks, so seq-33's `hf.visit.not-e28a-conversion` excludes C2.
    "onshore/invest": ("SUPPORTED_CANDIDATES", ("E28B", "E28D", "E28F")),
}
# Seq-34 re-attests the official sources and preserves every decision rule.
EXPECTED_OUTCOME_BY_SEQUENCE[34] = dict(EXPECTED_OUTCOME_BY_SEQUENCE[33])
# All 183 confirmed interviews preserve the sequence 34 decision, candidates and reasons.
EXPECTED_OUTCOME_BY_SEQUENCE[35] = dict(EXPECTED_OUTCOME_BY_SEQUENCE[34])
EXPECTED_OUTCOME_BY_SEQUENCE[36] = dict(EXPECTED_OUTCOME_BY_SEQUENCE[35])
EXPECTED_OUTCOME_BY_SEQUENCE[37] = {**EXPECTED_OUTCOME_BY_SEQUENCE[36], **_SEQ37_SURVEY_OUTCOMES}
# seq-38 moves the official sources to their new addresses and touches no rule condition and
# no product: every walk must end exactly as on seq-37.
EXPECTED_OUTCOME_BY_SEQUENCE[38] = dict(EXPECTED_OUTCOME_BY_SEQUENCE[37])
# seq-39 adds Guinea to the calling visa predicate (no walk names GN) and states three extension
# policies (no decision reads them): every walk ends exactly as on seq-38.
EXPECTED_OUTCOME_BY_SEQUENCE[39] = dict(EXPECTED_OUTCOME_BY_SEQUENCE[38])
# seq-40 is a date renewal of seq-39 (portal stamps only): every walk ends exactly as on seq-39.
EXPECTED_OUTCOME_BY_SEQUENCE[40] = dict(EXPECTED_OUTCOME_BY_SEQUENCE[39])

EXPECTED_OUTCOME_BY_SEQUENCE = {
    _seq: {
        **_pins,
        **_PR11_RETIREMENT_OUTCOMES,
        **(_PR12_WORK_OUTCOMES_SEQ20 if _seq == 20 else _PR12_WORK_OUTCOMES),
        **_t06_visit_outcomes(_seq),
        **_pr13_outcomes(_seq),
        # Seq-32 broadened C2 eligibility, including the conflicting-guarantor walk.
        **({"offshore/business/exploring": ("SUPPORTED_CANDIDATES", ("C2", "E28B", "E28D", "E28F"))} if 32 <= _seq <= 36 else {}),
        # Measured on every repository pack from sequence 20 through 37.
        "offshore/business/exploring_meetings/single": ("SUPPORTED_CANDIDATES", ("C2",)),
        "offshore/family/visit_without_sponsor": ("SUPPORTED_CANDIDATES", ("C1",)),
    }
    for _seq, _pins in EXPECTED_OUTCOME_BY_SEQUENCE.items()
}
EXPECTED_OUTCOME: dict[str, tuple[str, tuple[str, ...]]] = EXPECTED_OUTCOME_BY_SEQUENCE.get(
    _SIGNED_SEQUENCE, {}
)

#: Visit-family T04 / work-family PR-11 (visa-night, 2026-10-12): the CAUSE
#: pins. `EXPECTED_OUTCOME` records (state, candidates) only, so a walk could
#: change WHY it ends without a red pin — F125 named four unpinned no-path
#: causes (offshore/business, onshore/business, offshore/other/no_paid_activity,
#: exploring/sponsor_no/no_route) and F56 the paid-activity pair. One row per
#: walk whose engine state is not SUPPORTED_CANDIDATES, each the pair
#: (`no_path_reason_codes`, `review_reason_codes`) in the order the sheet prints
#: them; the rule each code names is the pack's, read back from the evaluated
#: actual, never re-derived here. SUPPORTED walks carry no row because they must
#: carry no reason at all (`_reason_violations` checks that half too).
#:
#: Pinned for the SIGNED sequence only — a fold adds its own sequence's table
#: (`test_the_census_pins_the_signed_sequence` names the omission) rather than
#: being graded against the previous one.
ReasonPin = tuple[tuple[str, ...], tuple[str, ...]]

_AGE_BELOW_55: ReasonPin = (("AGE_BELOW_55",), ())
_RETIREMENT_INCOME_BELOW: ReasonPin = (("RETIREMENT_INCOME_BELOW_THRESHOLD",), ())
_STUDIO_BELOW_THRESHOLD: ReasonPin = ((), ("SECOND_HOME_BELOW_THRESHOLD_STUDIO",))
_BUSINESS_NO_PATH: ReasonPin = (
    ("BUSINESS_LOCAL_COMPENSATION_NOT_ALLOWED", "AGE_BELOW_55"),
    (),
)
_REMOTE_NO_PATH: ReasonPin = (
    (
        "INDONESIAN_EMPLOYER_NOT_ALLOWED",
        "INDONESIAN_SOURCE_COMPENSATION_BANNED",
        "E33G_LOCAL_COMPANY_NOT_ALLOWED",
    ),
    (),
)
_EXPECTED_REASONS_ON_SEQ27: dict[str, ReasonPin] = {
    "offshore/other/volunteer": ((), ()),
    "offshore/business": _BUSINESS_NO_PATH,
    "onshore/business": _BUSINESS_NO_PATH,
    "offshore/business/exploring/sponsor_no/no_route": (("D12_NOT_CONVERTIBLE",), ()),
    "offshore/family/PARENT/spNat=IT/minor/guardian=no": ((), ("MINOR_GUARDIAN_PRIVACY_REVIEW",)),
    "offshore/invest/bank_deposit/below_threshold": _STUDIO_BELOW_THRESHOLD,
    "offshore/invest/property/below_threshold": _STUDIO_BELOW_THRESHOLD,
    "offshore/other/no_paid_activity": (("BVK_NATIONALITY_ONLY",), ()),
    "offshore/other/paid/employer_no": (
        ("PAID_ACTIVITY_WITHOUT_INDONESIAN_SPONSOR", "E33A_SPONSOR_NOT_GOVERNMENT"),
        (),
    ),
    "offshore/remote": _REMOTE_NO_PATH,
    "onshore/remote": _REMOTE_NO_PATH,
    "offshore/retirement/bank_deposit": _AGE_BELOW_55,
    "offshore/retirement/family_sponsor": _AGE_BELOW_55,
    "offshore/retirement/passive_income": _AGE_BELOW_55,
    "offshore/retirement/property": _AGE_BELOW_55,
    "offshore/retirement/undecided": _AGE_BELOW_55,
    "onshore/retirement": _AGE_BELOW_55,
    "offshore/retirement/bank_deposit/age64/income_2999": _RETIREMENT_INCOME_BELOW,
    "offshore/retirement/family_sponsor/age64/income_2999": _RETIREMENT_INCOME_BELOW,
    "offshore/retirement/passive_income/age64/income_2999": _RETIREMENT_INCOME_BELOW,
    # NEEDS_INPUT: the answer is open, so there is no cause to name yet.
    "offshore/retirement/undecided/age64/still_unsure": ((), ()),
    # PR-12 (measured on seq-27, 28 and 29): the work-tile walks that end without a path.
    "offshore/work/payer_no": (
        ("PAID_ACTIVITY_WITHOUT_INDONESIAN_SPONSOR", "E33A_SPONSOR_NOT_GOVERNMENT"),
        (),
    ),
    "offshore/work/no_government_collaboration/payer_unsure": ((), ()),
    "offshore/work/no_government_collaboration/sponsor_confirmed_unsure": ((), ()),
    "offshore/work/no_government_collaboration/sponsor_confirmed_no": (
        ("E33A_SPONSOR_NOT_GOVERNMENT",),
        (),
    ),
    "offshore/work/sponsor_employer/employer_no": (
        (
            "PAID_ACTIVITY_WITHOUT_INDONESIAN_SPONSOR",
            "E33A_SPONSOR_NOT_GOVERNMENT",
            "E33B_SPONSOR_NOT_GOVERNMENT_OR_NONE",
        ),
        (),
    ),
    "offshore/work/sponsor_employer/sponsor_confirmed_no": (
        ("E33A_SPONSOR_NOT_GOVERNMENT", "E33B_SPONSOR_NOT_GOVERNMENT_OR_NONE"),
        (),
    ),
    # T06 (measured on seq-27): a tourism stay past C1's 180 days names the nationality
    # cause and, until seq-28 scopes it, AGE_BELOW_55; the business visitor past D2's 180
    # names AGE_BELOW_55 alone; an OTHER stay past C6's 180 names the bridging cause.
    "offshore/tourism/stay_181": (("BVK_NATIONALITY_ONLY", "AGE_BELOW_55"), ()),
    "offshore/tourism/stay_181/multiple": (("BVK_NATIONALITY_ONLY", "AGE_BELOW_55"), ()),
    "offshore/business/no_local_compensation/stay_181": (("AGE_BELOW_55",), ()),
    "offshore/other/medical/stay_181": (("BRIDGING_ONSHORE_ONLY",), ()),
    # PR-13 (measured on seq-27, 28 and 29): the global-filter walks that end without a
    # product, every one naming its own cause beside the open minor answer.
    **{
        label: (row[2], row[3])
        for label, row in _PR13_GLOBAL_FILTER_ROWS.items()
        if row[0] != "SUPPORTED_CANDIDATES"
    },
}
#: seq-28 (E33G Step C, #8300): the business no-path stops naming AGE_BELOW_55
#: next to BUSINESS_LOCAL_COMPENSATION_NOT_ALLOWED (measured from the evaluated
#: actual, not derived), and the 59,999 USD remote walk gains its own cause,
#: E33G_INCOME_BELOW_THRESHOLD. Every other row is the seq-27 row.
_BUSINESS_NO_PATH_SEQ28: ReasonPin = (("BUSINESS_LOCAL_COMPENSATION_NOT_ALLOWED",), ())
_EXPECTED_REASONS_ON_SEQ28: dict[str, ReasonPin] = {
    **_EXPECTED_REASONS_ON_SEQ27,
    "offshore/business": _BUSINESS_NO_PATH_SEQ28,
    "onshore/business": _BUSINESS_NO_PATH_SEQ28,
    _SEQ28_E33G_59999_WALK: (("E33G_INCOME_BELOW_THRESHOLD",), ()),
    # T06: seq-28 scopes AGE_BELOW_55 to the retirement products, so these three lose it
    # (the business stay-181 walk is left with the generic operational sentence).
    "offshore/tourism/stay_181": (("BVK_NATIONALITY_ONLY",), ()),
    "offshore/tourism/stay_181/multiple": (("BVK_NATIONALITY_ONLY",), ()),
    "offshore/business/no_local_compensation/stay_181": (
        ("OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_PURPOSES",),
        (),
    ),
}
#: seq-29: measured (the replay of the 132-walk corpus on the candidate source against the seq-28
#: table reports no violation), not derived. The five walks that move keep their state (only
#: their candidate lists change), and no corpus walk answers "Another status" for an
#: E31J sibling, so `E31J_MARITAL_STATUS_OTHER_REVIEW` appears in no row; the rule is graded on
#: the field and by value in `test_seq29_pack.py`.
_EXPECTED_REASONS_ON_SEQ29: dict[str, ReasonPin] = dict(_EXPECTED_REASONS_ON_SEQ28)
_EXPECTED_REASONS_ON_SEQ30: dict[str, ReasonPin] = dict(_EXPECTED_REASONS_ON_SEQ29)
# seq-31 moves one candidate list and no reason: the walk stays SUPPORTED_CANDIDATES.
_EXPECTED_REASONS_ON_SEQ31: dict[str, ReasonPin] = dict(_EXPECTED_REASONS_ON_SEQ30)
# seq-32: the no-route explorer now ends SUPPORTED [C2], so its D12_NOT_CONVERTIBLE pin goes.
_EXPECTED_REASONS_ON_SEQ32: dict[str, ReasonPin] = {
    label: pin
    for label, pin in _EXPECTED_REASONS_ON_SEQ31.items()
    if label != "offshore/business/exploring/sponsor_no/no_route"
}
EXPECTED_REASONS_BY_SEQUENCE: dict[int, dict[str, ReasonPin]] = {
    27: _EXPECTED_REASONS_ON_SEQ27,
    28: _EXPECTED_REASONS_ON_SEQ28,
    29: _EXPECTED_REASONS_ON_SEQ29,
    30: _EXPECTED_REASONS_ON_SEQ30,
    31: _EXPECTED_REASONS_ON_SEQ31,
    32: _EXPECTED_REASONS_ON_SEQ32,
    33: dict(_EXPECTED_REASONS_ON_SEQ32),
    34: dict(_EXPECTED_REASONS_ON_SEQ32),
    35: dict(_EXPECTED_REASONS_ON_SEQ32),
    36: dict(_EXPECTED_REASONS_ON_SEQ32),
    # Seq-37 also names the conversion dead end for a survey without a guarantor.
    37: dict(_EXPECTED_REASONS_ON_SEQ32),
}
EXPECTED_REASONS_BY_SEQUENCE[37]["offshore/business/exploring/sponsor_no/no_route"] = (
    ("C12_GUARANTOR_REQUIRED", "C2_PREINVESTMENT_SURVEY_SPECIAL_ROUTE", "D12_NOT_CONVERTIBLE"), (),
)
EXPECTED_REASONS_BY_SEQUENCE[38] = dict(EXPECTED_REASONS_BY_SEQUENCE[37])
EXPECTED_REASONS_BY_SEQUENCE[39] = dict(EXPECTED_REASONS_BY_SEQUENCE[38])
EXPECTED_REASONS_BY_SEQUENCE[40] = dict(EXPECTED_REASONS_BY_SEQUENCE[39])
EXPECTED_REASONS: dict[str, ReasonPin] = EXPECTED_REASONS_BY_SEQUENCE.get(_SIGNED_SEQUENCE, {})

#: The seven walks a disclosure flag rewrites at FUNNEL level (engine
#: SUPPORTED_CANDIDATES -> the flag's named dead end or review). Their codes are
#: the flag tables above (`EXPECTED_NO_PATH_REASON_FOR_DEAD_END_FLAG`,
#: `EXPECTED_REVIEW_REASON_FOR_HOLDING_FLAG`) written out per walk, so the sheet
#: the applicant meets is pinned whole and not only "contains the flag's code".
_FUNNEL_ACTIVITY_BOUNDARY: ReasonPin = (("DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH",), ())
FUNNEL_REASON_CHANGES: dict[str, ReasonPin] = {
    "offshore/invest/family": _FUNNEL_ACTIVITY_BOUNDARY,
    "offshore/invest/merit": _FUNNEL_ACTIVITY_BOUNDARY,
    "offshore/invest/merit/currency_usd": _FUNNEL_ACTIVITY_BOUNDARY,
    "offshore/invest/undecided": _FUNNEL_ACTIVITY_BOUNDARY,
    "offshore/invest/undecided/currency_still_unsure": _FUNNEL_ACTIVITY_BOUNDARY,
    "offshore/other/no_paid_activity/medical": _FUNNEL_ACTIVITY_BOUNDARY,
    "offshore/tourism/disclosed_conditions": (
        (),
        ("DISCLOSED_BLACKLIST_ENTRY_REVIEW", "DISCLOSED_IMMIGRATION_INVESTIGATION_REVIEW"),
    ),
    "offshore/tourism/disclosed_criminal": ((), ("DISCLOSED_CRIMINAL_RECORD_REVIEW",)),
    **dict.fromkeys(_T06_FLAGGED_WALKS, _FUNNEL_ACTIVITY_BOUNDARY),
    # PR-13: the criminal-record walk is held for review and the paid medical walk dead-ends,
    # both by the flag they carry (their engine verdict is SUPPORTED_CANDIDATES).
    "offshore/work/disclosed_criminal": ((), ("DISCLOSED_CRIMINAL_RECORD_REVIEW",)),
    "offshore/other/paid/medical": _FUNNEL_ACTIVITY_BOUNDARY,
    # The one flagged walk already at NO_SUPPORTED_PATH keeps its own cause beside the flag's.
    "offshore/other/medical/stay_181": (
        ("BRIDGING_ONSHORE_ONLY", "DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH"),
        (),
    ),
}
FUNNEL_EXPECTED_REASONS: dict[str, ReasonPin] = {**EXPECTED_REASONS, **FUNNEL_REASON_CHANGES}

#: The state distribution, restated as a total so a reviewer sees the shape of
#: the funnel in one line. Derived from EXPECTED_OUTCOME on purpose: the two
#: can never disagree, and the wave PRs edit one table, not two.
EXPECTED_STATE_CENSUS: dict[str, int] = dict(
    Counter(state for state, _ in EXPECTED_OUTCOME.values())
)

#: The ENGINE-side state census per sequence — the literal the state-census
#: test compares the signed sequence's replay against, and the candidate test
#: compares the candidate's replay against BEFORE it is signed. Each row is
#: re-measured, never carried over.
EXPECTED_STATE_CENSUS_BY_SEQUENCE: dict[int, dict[str, int]] = {
    20: {
        "HUMAN_REVIEW_REQUIRED": 1,
        "NEEDS_INPUT": 2,
        "NO_SUPPORTED_PATH": 17,
        "SUPPORTED_CANDIDATES": 96,
    },
    21: {
        "HUMAN_REVIEW_REQUIRED": 1,
        "NEEDS_INPUT": 1,
        "NO_SUPPORTED_PATH": 17,
        "SUPPORTED_CANDIDATES": 97,
    },
    22: {
        "HUMAN_REVIEW_REQUIRED": 3,
        "NEEDS_INPUT": 1,
        "NO_SUPPORTED_PATH": 14,
        "SUPPORTED_CANDIDATES": 98,
    },
    # Slice A9.3: re-measured on the signed seq-23 tree (the replay
    # command is in the signing PR). Identical to seq-22: no walk's
    # engine-only outcome moves (`_SEQ23_OUTCOME_CHANGES` is empty).
    23: {
        "HUMAN_REVIEW_REQUIRED": 3,
        "NEEDS_INPUT": 1,
        "NO_SUPPORTED_PATH": 14,
        "SUPPORTED_CANDIDATES": 98,
    },
    # seq-24 (Zero's E33F ruling): the one walk that moves
    # (`offshore/retirement/property/age64/sponsor_no`) goes
    # NO_SUPPORTED_PATH -> SUPPORTED_CANDIDATES [E33F]; nothing else
    # moves. Measured on the candidate replay, reproduced on the signed tree.
    24: {
        "HUMAN_REVIEW_REQUIRED": 3,
        "NEEDS_INPUT": 1,
        "NO_SUPPORTED_PATH": 13,
        "SUPPORTED_CANDIDATES": 99,
    },
}
# seq-25 re-stamps the 18 portal sources from the 2026-10-07 read ledger and moves
# no rule and no product — every seq-24 pin is reproduced byte-for-byte.
EXPECTED_STATE_CENSUS_BY_SEQUENCE[25] = EXPECTED_STATE_CENSUS_BY_SEQUENCE[24]
EXPECTED_STATE_CENSUS_BY_SEQUENCE[26] = EXPECTED_STATE_CENSUS_BY_SEQUENCE[25]
EXPECTED_STATE_CENSUS_BY_SEQUENCE[27] = EXPECTED_STATE_CENSUS_BY_SEQUENCE[26]
# PR-11 adds 10 SUPPORTED_CANDIDATES and 3 NO_SUPPORTED_PATH walks to EVERY
# sequence (see `_PR11_RETIREMENT_OUTCOMES`), and seq-28 Step B adds the two
# remote-income boundary witnesses as SUPPORTED_CANDIDATES on seq-20..27;
# no new NEEDS_INPUT, no new hold.
EXPECTED_STATE_CENSUS_BY_SEQUENCE = {
    _seq: {
        **_census,
        "NO_SUPPORTED_PATH": _census["NO_SUPPORTED_PATH"] + 3,
        "SUPPORTED_CANDIDATES": _census["SUPPORTED_CANDIDATES"] + 13,
    }
    for _seq, _census in EXPECTED_STATE_CENSUS_BY_SEQUENCE.items()
}
# PR-12 adds 12 work-tile walks to EVERY sequence: seq-20 = 3 NEEDS_INPUT + 5
# NO_SUPPORTED_PATH + 4 SUPPORTED_CANDIDATES, seq-21..29 = 2 + 4 + 6 (see
# `_PR12_WORK_OUTCOMES`). Folded into the literals below for seq-28/29.
_PR12_STATE_DELTA_SEQ20 = {"NEEDS_INPUT": 3, "NO_SUPPORTED_PATH": 5, "SUPPORTED_CANDIDATES": 4}
_PR12_STATE_DELTA = {"NEEDS_INPUT": 2, "NO_SUPPORTED_PATH": 4, "SUPPORTED_CANDIDATES": 6}
EXPECTED_STATE_CENSUS_BY_SEQUENCE = {
    _seq: {
        _state: _count
        + (_PR12_STATE_DELTA_SEQ20 if _seq == 20 else _PR12_STATE_DELTA).get(_state, 0)
        for _state, _count in _census.items()
    }
    for _seq, _census in EXPECTED_STATE_CENSUS_BY_SEQUENCE.items()
}
# Expected after Step B's 131-walk corpus (144 with PR-12's work walks, folded in below)
# from the single ruled movement:
# one walk moves SUPPORTED_CANDIDATES -> NO_SUPPORTED_PATH; age scoping moves
# reason codes only, never a state.  The candidate replay below re-measures
# this literal as soon as the real seq-28 source exists on disk.
EXPECTED_STATE_CENSUS_BY_SEQUENCE[28] = {
    "HUMAN_REVIEW_REQUIRED": 3,
    "NEEDS_INPUT": 1 + _PR12_STATE_DELTA["NEEDS_INPUT"],
    "NO_SUPPORTED_PATH": 17 + _PR12_STATE_DELTA["NO_SUPPORTED_PATH"],
    "SUPPORTED_CANDIDATES": 111 + _PR12_STATE_DELTA["SUPPORTED_CANDIDATES"],
}
# seq-29 and seq-30 move products, never a state: measured again on the candidate replay.
EXPECTED_STATE_CENSUS_BY_SEQUENCE[29] = dict(EXPECTED_STATE_CENSUS_BY_SEQUENCE[28])
EXPECTED_STATE_CENSUS_BY_SEQUENCE[30] = dict(EXPECTED_STATE_CENSUS_BY_SEQUENCE[29])
# seq-31 moves candidates, never a state: measured on the candidate replay of the 182-walk corpus.
EXPECTED_STATE_CENSUS_BY_SEQUENCE[31] = dict(EXPECTED_STATE_CENSUS_BY_SEQUENCE[30])
# seq-32: one NO_SUPPORTED_PATH walk (the no-route explorer) becomes SUPPORTED (C2).
EXPECTED_STATE_CENSUS_BY_SEQUENCE[32] = {
    **EXPECTED_STATE_CENSUS_BY_SEQUENCE[31],
    "NO_SUPPORTED_PATH": EXPECTED_STATE_CENSUS_BY_SEQUENCE[31]["NO_SUPPORTED_PATH"] - 1,
    "SUPPORTED_CANDIDATES": EXPECTED_STATE_CENSUS_BY_SEQUENCE[31]["SUPPORTED_CANDIDATES"] + 1,
}
# T06 adds 27 visit walks to EVERY sequence (derived from `_T06_VISIT_OUTCOMES`, the one
# table the replay test re-measures; seq-20 differs by the explorer's 181-day walk).
_T06_STATE_DELTA = Counter(state for state, _candidates in _T06_VISIT_OUTCOMES.values())
_T06_STATE_DELTA_SEQ20 = Counter(state for state, _c in _T06_VISIT_OUTCOMES_SEQ20.values())
EXPECTED_STATE_CENSUS_BY_SEQUENCE[33] = dict(EXPECTED_STATE_CENSUS_BY_SEQUENCE[32])
EXPECTED_STATE_CENSUS_BY_SEQUENCE[34] = dict(EXPECTED_STATE_CENSUS_BY_SEQUENCE[33])
EXPECTED_STATE_CENSUS_BY_SEQUENCE[35] = dict(EXPECTED_STATE_CENSUS_BY_SEQUENCE[34])
EXPECTED_STATE_CENSUS_BY_SEQUENCE[36] = dict(EXPECTED_STATE_CENSUS_BY_SEQUENCE[35])

EXPECTED_STATE_CENSUS_BY_SEQUENCE = {
    _seq: {
        _state: _count + (_T06_STATE_DELTA_SEQ20 if _seq == 20 else _T06_STATE_DELTA).get(_state, 0)
        for _state, _count in _census.items()
    }
    for _seq, _census in EXPECTED_STATE_CENSUS_BY_SEQUENCE.items()
}
# PR-13 adds 9 global-filter walks to EVERY sequence, derived from `_pr13_rows(seq)`, the one
# table the replay test re-measures (seq-20..22 hold four of them for review instead: calling-visa and the three overstay walks).
EXPECTED_STATE_CENSUS_BY_SEQUENCE = {
    _seq: {
        _state: _census.get(_state, 0)
        + Counter(_row[0] for _row in _pr13_rows(_seq).values()).get(_state, 0)
        for _state in {*_census, *(_row[0] for _row in _pr13_rows(_seq).values())}
    }
    for _seq, _census in EXPECTED_STATE_CENSUS_BY_SEQUENCE.items()
}

# E28A own-shareholding step B adds 2 SUPPORTED_CANDIDATES walks (the boundary
# witnesses, rows derived from `full_capital`) to EVERY sequence.
EXPECTED_STATE_CENSUS_BY_SEQUENCE = {
    _seq: {**_census, "SUPPORTED_CANDIDATES": _census["SUPPORTED_CANDIDATES"] + 2}
    for _seq, _census in EXPECTED_STATE_CENSUS_BY_SEQUENCE.items()
}
# seq-32 adds one SUPPORTED_CANDIDATES walk (`offshore/study/undergraduate/education_sponsor`)
# to EVERY sequence.
EXPECTED_STATE_CENSUS_BY_SEQUENCE = {
    _seq: {**_census, "SUPPORTED_CANDIDATES": _census["SUPPORTED_CANDIDATES"] + 1}
    for _seq, _census in EXPECTED_STATE_CENSUS_BY_SEQUENCE.items()
}
# Without a sponsor, a visitor seeking conversion can have no eligible survey route.
EXPECTED_STATE_CENSUS_BY_SEQUENCE[37] = {
    **EXPECTED_STATE_CENSUS_BY_SEQUENCE[36],
    "NO_SUPPORTED_PATH": EXPECTED_STATE_CENSUS_BY_SEQUENCE[36]["NO_SUPPORTED_PATH"] + 1,
    "SUPPORTED_CANDIDATES": EXPECTED_STATE_CENSUS_BY_SEQUENCE[36]["SUPPORTED_CANDIDATES"] - 1,
}
# The default explorer reports a conflicting guarantor, which seq-20 needs resolved.
EXPECTED_STATE_CENSUS_BY_SEQUENCE[20] = {
    **EXPECTED_STATE_CENSUS_BY_SEQUENCE[20],
    "NEEDS_INPUT": EXPECTED_STATE_CENSUS_BY_SEQUENCE[20]["NEEDS_INPUT"] + 1,
    "SUPPORTED_CANDIDATES": EXPECTED_STATE_CENSUS_BY_SEQUENCE[20]["SUPPORTED_CANDIDATES"] - 1,
}
# The mixed-purpose meeting and unsponsored family visit are supported on each pack.
EXPECTED_STATE_CENSUS_BY_SEQUENCE = {
    seq: {**row, "SUPPORTED_CANDIDATES": row["SUPPORTED_CANDIDATES"] + 2}
    for seq, row in EXPECTED_STATE_CENSUS_BY_SEQUENCE.items()
}

#: Which fact blocks how many walks — the §2.2 table, EMPTY between PR-3 and
#: PR-5. A cure that moves walks between blocking facts instead of removing
#: the block goes red here even if the total happens to stay the same, and so
#: does the first fact that starts blocking again — which is exactly what
#: THIS PR does: 2 age-64 retirement walks (`property`, `undecided`) block on
#: `family.sponsor_confirmed`, the same fact PR-3 retired for 9 OTHER walks by
#: adding the question to the `invest`/`other` branches (see
#: `WALK_DEAD_END_ALLOWLIST` above) — this pack's rules still ask for it, the
#: `retirement` branch just doesn't route these two bases to the question
#: that supplies it.
#: PR-D3: the old `family.sponsor_confirmed: 2` (property/undecided age64)
#: is cured. The twin-base dead ends (below-threshold invest × 2,
#: retirement/property/sponsor_no) are CLOSED (owner ruling 2026-09-13, see
#: WALK_DEAD_END_ALLOWLIST above) rather than allowlisted, so they never
#: reach NEEDS_INPUT and never appear here. Two facts remain, one each.
#: W-VO-Q: one on seq-21, where the E23 sponsor row is cured (see
#: `WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE`). E23V-DEFECT (mission seq-22): the
#: employer_no walk this fold cures was never a dead end on seq-21 either
#: (it was NO_SUPPORTED_PATH, not NEEDS_INPUT), so it drops out of neither
#: table — seq-22 reads identically to seq-21 here.
#: Slice A7-B, 2026-09-21: `person.guardian_consent` joined on all three
#: sequences uniformly, moving the same one walk
#: (`offshore/family/PARENT/spNat=IT/minor`) everywhere. Slice A7-M,
#: 2026-09-22: `tree.ts` now asks the question, so the fact never dead-ends
#: a walk again — it drops from all three sequences.
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE: dict[int, dict[str, int]] = {
    20: {
        "work.indonesian_work_sponsor_confirmed": 1,
        "family.sponsor_confirmed": 1,
    },
    21: {"family.sponsor_confirmed": 1},
    22: {"family.sponsor_confirmed": 1},
    # Slice A9.3: measured on the signed seq-23 tree, identical to seq-22.
    23: {"family.sponsor_confirmed": 1},
    # seq-24: E33F no longer reads the sponsor fact, so the one dead-end walk
    # blocks on the passive-income fact instead. Measured on the candidate
    # replay, reproduced on the signed tree.
    24: {"secondhome.passive_monthly_income_usd": 1},
}
# seq-25 re-stamps the 18 portal sources from the 2026-10-07 read ledger and moves
# no rule and no product — every seq-24 pin is reproduced byte-for-byte.
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[25] = EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[24]
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[26] = EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[25]
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[27] = EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[26]
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[28] = EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[27]
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[29] = EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[28]
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[30] = EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[29]
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[31] = EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[30]
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[32] = EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[31]
# PR-12: the unsure payer / unsure sponsor-confirmation work walks dead-end on the fact
# their own answered question refuses to certify (seq-20 also holds the old
# `offshore/other/paid/sponsor_unsure` row on the sponsor fact).
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[33] = dict(EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[32])
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[34] = dict(EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[33])
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[35] = dict(EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[34])
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[36] = dict(EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[35])
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[37] = dict(EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[36])

EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE = {
    _seq: {
        **_facts,
        "work.employer_is_indonesian_entity": 2 if _seq == 20 else 1,
        "work.indonesian_work_sponsor_confirmed": _facts.get(
            "work.indonesian_work_sponsor_confirmed", 0
        )
        + 1,
        # Both the employment-tile minor and the volunteer omit family sponsorship.
        "family.sponsor_confirmed": _facts.get("family.sponsor_confirmed", 0) + 2,
    }
    for _seq, _facts in EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE.items()
}
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[38] = dict(EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[37])
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[39] = dict(EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[38])
EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[40] = dict(EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[39])
EXPECTED_DEAD_END_FACT_CENSUS: dict[str, int] = EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE.get(
    _SIGNED_SEQUENCE, {}
)

#: Which walks raise which disclosure flags — the OTHER half of the wire
#: request, carried by the corpus since 2026-09-13 (W-VO-H schema half) and
#: pinned here so the layer cannot move without a red.
#:
#: Read the reach of that claim exactly (council round 2, council/journal.jsonl):
#: this table is compared against the COMMITTED FIXTURES, never re-derived from
#: `mapDisclosedReviewFlags`. A mapper regression that stops raising a flag
#: therefore goes red in the FRONTEND lane — `walk-corpus-determinism.test.ts`,
#: which regenerates the corpus and compares bytes — and only reaches this
#: table once someone commits the regenerated fixture. Same shape as
#: `overrides`, which this file has always read the same way.
#:
#: A walk ABSENT from this table must carry no flag at all, and a walk present
#: must carry exactly these: `test_the_corpus_carries_the_disclosure_flag_layer`
#: compares the table against the fixtures in BOTH directions. That is what
#: keeps the fixtures' omit-when-empty encoding honest — a fixture without the
#: key means the empty tuple (mirroring `api_models.py`'s own default), and it
#: is this table, not the absence, that says so.
#:
#: Every row is produced by `mapDisclosedReviewFlags` (fact-mapper.ts) from the
#: walk's own answers, never chosen here:
#:   - ACTIVITY_BOUNDARY on 6 walks: `investment_vehicle` answered `merit` /
#:     `family` / `undecided` (the table in fact-mapper.ts lists only `pt_pma` /
#:     `property` / `bank_deposit` / `capital_market` as answers the pack
#:     decides), and
#:     `other_purpose` answered `medical` (only `transit` is decidable).
#:   - NOT_CERTAIN on 2 walks: the two scenarios that answer a sponsor question
#:     with the literal string `unsure`. The `still_unsure` walks deliberately
#:     use a DIFFERENT literal and therefore cost zero NOT_CERTAIN holds —
#:     which is ALL they cost zero of: `offshore/invest/undecided/
#:     currency_still_unsure` is held anyway, by ACTIVITY_BOUNDARY on its
#:     `investment_vehicle = undecided` answer. Both halves are now MEASURED by
#:     this table rather than asserted in a PR body.
#:   - A4 (mission VISA-ORACLE-DW-20260919) adds three rows that raise every
#:     other `DisclosedReviewFlag` member the interview can reach at all:
#:     `disclosed_conditions` answers `review_gate` with the nine
#:     conditioning items (every mapped, non-holding flag — `REVIEW_FLAG_MAP`,
#:     `fact-mapper.ts:441-456` — plus the three live since #6998), sorted
#:     alphabetically by item key because that is the exact string the
#:     browser persists (`QuestionScreen.tsx::serializeReviewGateAnswer`);
#:     `disclosed_criminal` answers it with `criminal_record` ALONE, since
#:     that flag HOLDS (`HOLDING_DISCLOSED_FLAGS`) and would otherwise hide
#:     the other nine behind an emptied candidate list; `multi_purpose`
#:     answers `trip_scope: "multiple"` for `MULTI_PURPOSE_TRIP`
#:     (`fact-mapper.ts:589`). Measured directly against
#:     `mapDisclosedReviewFlags`'s own output on the regenerated fixtures,
#:     never hand-copied.
EXPECTED_DISCLOSED_REVIEW_FLAGS: dict[str, tuple[str, ...]] = {
    # W-VO-Q: a newly asked company-role question preserves these legacy
    # scenarios' unknown role as an explicit uncertainty. `NOT_CERTAIN` is a
    # non-holding informational flag: the public outcome remains the existing
    # ACTIVITY_BOUNDARY no-path result.
    "offshore/invest/family": ("ACTIVITY_BOUNDARY", "NOT_CERTAIN"),
    "offshore/invest/merit": ("ACTIVITY_BOUNDARY", "NOT_CERTAIN"),
    "offshore/invest/merit/currency_usd": (
        "ACTIVITY_BOUNDARY",
        "NOT_CERTAIN",
    ),
    "offshore/invest/undecided": ("ACTIVITY_BOUNDARY", "NOT_CERTAIN"),
    "offshore/invest/undecided/currency_still_unsure": (
        "ACTIVITY_BOUNDARY",
        "NOT_CERTAIN",
    ),
    "offshore/other/no_paid_activity/medical": ("ACTIVITY_BOUNDARY",),
    "offshore/other/paid/sponsor_unsure": ("NOT_CERTAIN",),
    "offshore/work/sponsor_unsure": ("NOT_CERTAIN",),
    # PR-12: an "unsure" payer or sponsor confirmation on the work tile raises
    # the same flag the sponsor-category and paid-activity "unsure" walks do.
    "offshore/work/payer_unsure": ("NOT_CERTAIN",),
    "offshore/work/no_government_collaboration/payer_unsure": ("NOT_CERTAIN",),
    "offshore/work/no_government_collaboration/sponsor_confirmed_unsure": ("NOT_CERTAIN",),
    # T06: every non-transit `other_purpose` and the two non-meeting business activities
    # are an undecidable purpose, so the interview raises the activity-boundary flag.
    **dict.fromkeys(_T06_FLAGGED_WALKS, ("ACTIVITY_BOUNDARY",)),
    "offshore/tourism/disclosed_conditions": (
        "AMBIGUOUS_SPONSOR",
        "BLACKLIST_ENTRY",
        "DIPLOMATIC_PASSPORT",
        "HEALTH_CONCERN",
        "IMMIGRATION_INVESTIGATION",
        "PAST_OVERSTAY",
        "PEP_OR_SANCTIONS",
        "PRIOR_VISA_REFUSAL",
        "SOURCE_OF_FUNDS_UNCLEAR",
    ),
    "offshore/tourism/disclosed_criminal": ("CRIMINAL_RECORD",),
    # PR-13: the same two flags on the employment tile and the paid `other` walk.
    "offshore/work/disclosed_criminal": ("CRIMINAL_RECORD",),
    "offshore/other/paid/medical": ("ACTIVITY_BOUNDARY",),
    "offshore/tourism/multi_purpose": ("MULTI_PURPOSE_TRIP",),
}

#: The walks held by a PUBLIC adapter that is not the disclosure layer — the
#: minor-privacy control (`evaluate_path._apply_minor_privacy_hold`, Privacy
#: Policy V1). The hold is EARNED by a declared no-guardian
#: (`person.guardian_consent == false`), not by minority alone (Slice A7-B,
#: 2026-09-21, OD-4b re-ruled). Slice A7-M, 2026-09-22: the tree now asks the
#: question, and the corpus's `offshore/family/PARENT/spNat=IT/minor/
#: guardian=no` walk answers it `false` — the hold refills with exactly that
#: one label, re-earned by a real walk instead of only PR 1's persona test.
#:
#: Its own table because the two causes must not be summed: a flag DELETES a
#: proven verdict and is the subject of `EXPECTED_DISCLOSED_REVIEW_FLAGS`,
#: while this hold fires on a declared no-guardian, on BOTH censuses, with
#: or without flags. Counting them together would let a new flag-driven hold
#: hide behind the privacy one, or the reverse.
PRIVACY_HELD_WALKS: set[str] = {
    "offshore/family/PARENT/spNat=IT/minor/guardian=no",
    # PR-13: the employment tile asks the same guardian question of a minor.
    "offshore/work/minor/guardian_no",
}

#: Walks the highest signed pack ITSELF holds — a `REQUIRE_REVIEW` rule in the
#: pack, so neither a disclosure flag nor the minor-privacy adapter. Empty
#: through seq-21. seq-22 (D23 "OPTION B-STUDIO", `review.e33.below-threshold-
#: studio`, see `_SEQ22_OUTCOME_CHANGES`) routes the two below-threshold
#: Second Home walks to the Studio with the one named reason
#: `SECOND_HOME_BELOW_THRESHOLD_STUDIO`. Its own per-sequence table, NAMED
#: like `PRIVACY_HELD_WALKS` rather than counted, for the same reason: a
#: third engine hold, a different walk holding, or one of these two held for
#: another reason must still go red. Landing the signed seq-22 bundle
#: (SAETTA-20260916) moved this pin; no walk's facts moved.
STUDIO_HELD_WALKS_BY_SEQUENCE: dict[int, frozenset[str]] = {
    20: frozenset(),
    21: frozenset(),
    22: frozenset(
        {
            "offshore/invest/bank_deposit/below_threshold",
            "offshore/invest/property/below_threshold",
        }
    ),
    # Slice A9.3: seq-23 carries `review.e33.below-threshold-studio` forward
    # byte-identical, so the same two walks hold — measured on the signed tree.
    23: frozenset(
        {
            "offshore/invest/bank_deposit/below_threshold",
            "offshore/invest/property/below_threshold",
        }
    ),
    # seq-24 carries the Studio rule forward untouched — same two walks,
    # measured on the candidate replay and reproduced on the signed tree (3
    # HUMAN_REVIEW_REQUIRED walks in all).
    24: frozenset(
        {
            "offshore/invest/bank_deposit/below_threshold",
            "offshore/invest/property/below_threshold",
        }
    ),
}
# seq-25 re-stamps the 18 portal sources from the 2026-10-07 read ledger and moves
# no rule and no product — every seq-24 pin is reproduced byte-for-byte.
STUDIO_HELD_WALKS_BY_SEQUENCE[25] = STUDIO_HELD_WALKS_BY_SEQUENCE[24]
STUDIO_HELD_WALKS_BY_SEQUENCE[26] = STUDIO_HELD_WALKS_BY_SEQUENCE[25]
STUDIO_HELD_WALKS_BY_SEQUENCE[27] = STUDIO_HELD_WALKS_BY_SEQUENCE[26]
STUDIO_HELD_WALKS_BY_SEQUENCE[28] = STUDIO_HELD_WALKS_BY_SEQUENCE[27]
STUDIO_HELD_WALKS_BY_SEQUENCE[29] = STUDIO_HELD_WALKS_BY_SEQUENCE[28]
STUDIO_HELD_WALKS_BY_SEQUENCE[30] = STUDIO_HELD_WALKS_BY_SEQUENCE[29]
STUDIO_HELD_WALKS_BY_SEQUENCE[31] = STUDIO_HELD_WALKS_BY_SEQUENCE[30]
STUDIO_HELD_WALKS_BY_SEQUENCE[32] = STUDIO_HELD_WALKS_BY_SEQUENCE[31]
STUDIO_HELD_WALKS_BY_SEQUENCE[33] = STUDIO_HELD_WALKS_BY_SEQUENCE[32]
STUDIO_HELD_WALKS_BY_SEQUENCE[34] = STUDIO_HELD_WALKS_BY_SEQUENCE[33]
STUDIO_HELD_WALKS_BY_SEQUENCE[35] = STUDIO_HELD_WALKS_BY_SEQUENCE[34]
STUDIO_HELD_WALKS_BY_SEQUENCE[36] = STUDIO_HELD_WALKS_BY_SEQUENCE[35]
STUDIO_HELD_WALKS_BY_SEQUENCE[37] = STUDIO_HELD_WALKS_BY_SEQUENCE[36]

# seq-38 moves sources and nothing else (see its EXPECTED_OUTCOME pin): every other pin of 37 holds.
EXPECTED_STATE_CENSUS_BY_SEQUENCE[38] = dict(EXPECTED_STATE_CENSUS_BY_SEQUENCE[37])
STUDIO_HELD_WALKS_BY_SEQUENCE[38] = STUDIO_HELD_WALKS_BY_SEQUENCE[37]

# seq-39: same reading as its EXPECTED_OUTCOME pin; every other pin of 38 holds.
EXPECTED_STATE_CENSUS_BY_SEQUENCE[39] = dict(EXPECTED_STATE_CENSUS_BY_SEQUENCE[38])
STUDIO_HELD_WALKS_BY_SEQUENCE[39] = STUDIO_HELD_WALKS_BY_SEQUENCE[38]

# seq-40: a date renewal of 39 (see its EXPECTED_OUTCOME pin).
EXPECTED_STATE_CENSUS_BY_SEQUENCE[40] = dict(EXPECTED_STATE_CENSUS_BY_SEQUENCE[39])
STUDIO_HELD_WALKS_BY_SEQUENCE[40] = STUDIO_HELD_WALKS_BY_SEQUENCE[39]
STUDIO_HELD_WALKS: frozenset[str] = STUDIO_HELD_WALKS_BY_SEQUENCE.get(_SIGNED_SEQUENCE, frozenset())
STUDIO_REVIEW_REASON = "SECOND_HOME_BELOW_THRESHOLD_STUDIO"

#: The FUNNEL-level state census, DERIVED from the two tables above rather
#: than pinned as a third one — and the derivation is itself the claim under
#: test. Since PLAN VISA-ORACLE-DW-20260919 slice A1 (owner ruling
#: 2026-09-13), `_apply_disclosed_review_flags` is monotone but no longer
#: unconditional: only a flag in `evaluate_path.HOLDING_DISCLOSED_FLAGS`
#: (`CRIMINAL_RECORD`, today) rewrites the decision to a hold — every other
#: flag becomes a named `notices` condition and keeps the pack's own verdict.
#: This corpus raises only `ACTIVITY_BOUNDARY` and `NOT_CERTAIN`, neither
#: holding, so the FUNNEL census below collapses to the ENGINE census
#: exactly: the 8 flagged walks return to their engine state. If that stops
#: being true — a flag starts holding, or a new corpus walk raises
#: `CRIMINAL_RECORD` — `test_the_flagged_census_is_the_funnel_the_applicant_
#: meets` goes red without anyone having to re-pin a number.
#:
#: Re-measured 2026-09-19 (A1, signed seq-22, 111-walk corpus): 94
#: SUPPORTED_CANDIDATES / 14 NO_SUPPORTED_PATH / 1 NEEDS_INPUT / 3
#: HUMAN_REVIEW_REQUIRED on BOTH the ENGINE and the FUNNEL side — FUNNEL
#: HUMAN_REVIEW_REQUIRED moved 11 -> 3 (PRIVACY_HELD_WALKS + STUDIO_HELD_
#: WALKS only; the pre-A1 count also folded in the corpus's 8
#: ACTIVITY_BOUNDARY/NOT_CERTAIN holds, which A1 releases). Before A1: 85 /
#: 16 / 1 / 9 ENGINE, 77 / 16 / 1 / 17 FUNNEL (W-VO-Q's 111-walk corpus,
#: measured 2026-09-14). [A1' (gate vo-gate-a1, OBS-1 HIGH) then put
#: `ACTIVITY_BOUNDARY` back into `HOLDING_DISCLOSED_FLAGS` — the "neither
#: holding" claim two paragraphs up describes pre-A1' behaviour and is
#: superseded by the FUNNEL/ENGINE split `test_the_flagged_census_is_the_
#: funnel_the_applicant_meets` documents directly.]
#:
#: A4 (mission VISA-ORACLE-DW-20260919) adds `offshore/tourism/
#: disclosed_criminal` (`CRIMINAL_RECORD`, holding) plus two non-holding
#: flag walks. Re-measured on the 115-walk corpus, signed seq-22: ENGINE
#: 97 SUPPORTED_CANDIDATES / 14 NO_SUPPORTED_PATH / 1 NEEDS_INPUT / 3
#: HUMAN_REVIEW_REQUIRED (unchanged shape, +3 SUPPORTED_CANDIDATES only —
#: no A4 walk moves the ENGINE state); FUNNEL 90 / 14 / 1 / 10 —
#: HUMAN_REVIEW_REQUIRED moves 9 -> 10, the one new `CRIMINAL_RECORD` hold.
#:
#: Slice A3'-B (PLAN VISA-ORACLE-DW-20260919): `ACTIVITY_BOUNDARY` leaves
#: `HOLDING_DISCLOSED_FLAGS` and becomes the sole member of
#: `evaluate_path.DEAD_END_DISCLOSED_FLAGS` — on a SUPPORTED_CANDIDATES or
#: NEEDS_INPUT engine base it now names `NO_SUPPORTED_PATH`, not
#: `HUMAN_REVIEW_REQUIRED`. Re-measured on seq-23 (Slice A9.3): FUNNEL
#: 91 SUPPORTED_CANDIDATES / 20 NO_SUPPORTED_PATH / 1 NEEDS_INPUT / 4
#: HUMAN_REVIEW_REQUIRED — HUMAN_REVIEW_REQUIRED drops by the six
#: ACTIVITY_BOUNDARY walks (PRIVACY_HELD_WALKS + STUDIO_HELD_WALKS + the
#: one CRIMINAL_RECORD walk only) and NO_SUPPORTED_PATH gains those same six.
_HOLDING_DISCLOSED_FLAG_NAMES: frozenset[str] = frozenset(
    flag.value for flag in evaluate_path.HOLDING_DISCLOSED_FLAGS
)
_DEAD_END_DISCLOSED_FLAG_NAMES: frozenset[str] = frozenset(
    flag.value for flag in evaluate_path.DEAD_END_DISCLOSED_FLAGS
)


def _funnel_state_for_walk(label: str, engine_state: str) -> str:
    """The exact split `evaluate_path._apply_disclosed_review_flags` makes,
    restated here so `EXPECTED_FLAGGED_STATE_CENSUS` is a derivation and not
    a hand-pinned number: a holding flag always wins; a dead-end flag only
    rewrites a SUPPORTED_CANDIDATES/NEEDS_INPUT base (a base already at
    NO_SUPPORTED_PATH or HUMAN_REVIEW_REQUIRED keeps its own state — the
    dead-end reason is appended, not substituted, and cannot be seen from
    the state alone)."""

    flags = set(EXPECTED_DISCLOSED_REVIEW_FLAGS.get(label, ()))
    if flags & _HOLDING_DISCLOSED_FLAG_NAMES:
        return "HUMAN_REVIEW_REQUIRED"
    if flags & _DEAD_END_DISCLOSED_FLAG_NAMES and engine_state in (
        "SUPPORTED_CANDIDATES",
        "NEEDS_INPUT",
    ):
        return "NO_SUPPORTED_PATH"
    return engine_state


EXPECTED_FLAGGED_STATE_CENSUS: dict[str, int] = dict(
    Counter(
        _funnel_state_for_walk(label, state)
        for label, (state, _candidates) in EXPECTED_OUTCOME.items()
    )
)

#: Every flag NAME this corpus actually raises, across every walk — the
#: set `EXPECTED_DISCLOSED_REVIEW_FLAGS`'s values union to. Used below to
#: scope both per-corpus expectation tables (`EXPECTED_CONDITION_REASON_
#: FOR_FLAG` and `EXPECTED_REVIEW_REASON_FOR_HOLDING_FLAG`) to flags this
#: corpus exercises: e.g. `CONFLICTING_IMMIGRATION_STATUS` is in
#: `_DISCLOSED_CONDITION_REASON_CODES` too, but no walk can raise it (§2.3
#: of DRAFT-SPEC-A4-1.v2.md — the allowlist row exists for exactly this),
#: so it must not appear in a per-corpus expectation table.
_CORPUS_DISCLOSED_FLAG_NAMES: frozenset[str] = frozenset(
    flag for flags in EXPECTED_DISCLOSED_REVIEW_FLAGS.values() for flag in flags
)

#: The condition reason code `_apply_disclosed_review_flags` emits per
#: NON-holding flag this corpus raises (`_DISCLOSED_CONDITION_REASON_CODES`,
#: evaluate_path.py, PLAN slice A1') — restated here so the census names the
#: CAUSE and not just the count. Checked against `notice_codes`, not
#: `review_reason_codes`: these flags no longer force a review, they name a
#: kept candidate's condition. DERIVED from
#: `evaluate_path._DISCLOSED_CONDITION_REASON_CODES`, never hand-copied
#: (A4, mission VISA-ORACLE-DW-20260919) — two of the eleven codes do not
#: echo their flag name: `NOT_CERTAIN` -> `DISCLOSED_UNCERTAINTY_CONDITION`
#: and `SOURCE_OF_FUNDS_UNCLEAR` -> `DISCLOSED_SOURCE_OF_FUNDS_CONDITION`.
#: `ACTIVITY_BOUNDARY` is absent from the source map itself (gate
#: vo-gate-a1, OBS-1 HIGH: it moved back to `HOLDING_DISCLOSED_FLAGS` in
#: A1', so it holds, it never conditions — see
#: `EXPECTED_REVIEW_REASON_FOR_HOLDING_FLAG` below for its review code), and
#: `CONFLICTING_IMMIGRATION_STATUS` is excluded here by
#: `_CORPUS_DISCLOSED_FLAG_NAMES` because no walk raises it. A flag that
#: starts firing without a row here fails
#: `test_every_disclosure_flag_reports_the_walks_it_rewrites` loudly rather
#: than being silently summed into the total.
EXPECTED_CONDITION_REASON_FOR_FLAG: dict[str, str] = {
    flag.value: code
    for flag, code in evaluate_path._DISCLOSED_CONDITION_REASON_CODES.items()
    if flag.value in _CORPUS_DISCLOSED_FLAG_NAMES
}

#: The review reason code `_apply_disclosed_review_flags` emits per HOLDING
#: flag this corpus raises (`_DISCLOSED_REVIEW_REASON_CODES`,
#: evaluate_path.py) — the mirror of `EXPECTED_CONDITION_REASON_FOR_FLAG`
#: above, for the flags that still force `HUMAN_REVIEW_REQUIRED`. Derived
#: from `evaluate_path._DISCLOSED_REVIEW_REASON_CODES`, never hand-copied,
#: so a code renamed there cannot drift silently from what this census
#: expects.
EXPECTED_REVIEW_REASON_FOR_HOLDING_FLAG: dict[str, str] = {
    flag.value: code
    for flag, code in evaluate_path._DISCLOSED_REVIEW_REASON_CODES.items()
    if flag.value in _HOLDING_DISCLOSED_FLAG_NAMES and flag.value in _CORPUS_DISCLOSED_FLAG_NAMES
}

#: The no-path reason code `_apply_disclosed_review_flags` emits per
#: DEAD-END flag this corpus raises (`_DISCLOSED_NO_PATH_REASON_CODES`,
#: evaluate_path.py, Slice A3'-B) — the third mirror of
#: `EXPECTED_CONDITION_REASON_FOR_FLAG`/`EXPECTED_REVIEW_REASON_FOR_HOLDING_
#: FLAG` above, for the flag that names `NO_SUPPORTED_PATH` instead of
#: either holding or conditioning. Derived from
#: `evaluate_path._DISCLOSED_NO_PATH_REASON_CODES`, never hand-copied.
EXPECTED_NO_PATH_REASON_FOR_DEAD_END_FLAG: dict[str, str] = {
    flag.value: code
    for flag, code in evaluate_path._DISCLOSED_NO_PATH_REASON_CODES.items()
    if flag.value in _DEAD_END_DISCLOSED_FLAG_NAMES and flag.value in _CORPUS_DISCLOSED_FLAG_NAMES
}

#: A4 (mission VISA-ORACLE-DW-20260919, §2.3 of DRAFT-SPEC-A4-1.v2.md). The
#: allowlist for `test_every_disclosure_flag_is_raised_by_at_least_one_walk`
#: below: every `DisclosedReviewFlag` member this table names is permitted
#: to be raised by NO corpus walk, PROVIDED it is covered elsewhere. Exactly
#: one row today.
#:
#: `CONFLICTING_IMMIGRATION_STATUS` is DERIVED, never sent on the wire
#: (`effective_review_flags()`, `api_models.py:130-143`), predicate
#: `currently_in_indonesia == KNOWN false AND overstay_days == KNOWN > 0`.
#: It is impossible from the interview by construction, not merely unasked:
#: every offshore route goes from `trip_scope` straight to `nationalities`,
#: never to `overstay_days` (`flow.ts:555-581`), and even a stale answer
#: cannot leak because `mapViolationHistory` hard-codes
#: `immigration.overstay_days = KNOWN 0` whenever `in_indonesia == "no"`
#: (`fact-mapper.ts:934-937`) — every corpus walk's `overstay_days` is
#: `KNOWN 0` (measured, 115/115). `mapDisclosedReviewFlags` has no branch
#: that can emit this name at all. Its coverage already exists outside the
#: corpus: `test_evaluate_endpoint.py:2641` (parametrised, asserts
#: `effective_review_flags()`) and `:2727` (end-to-end) — this allowlist row
#: is a POINTER to that existing coverage, not a gap.
NOT_RAISED_BY_ANY_INTERVIEW_WALK: frozenset[str] = frozenset({"CONFLICTING_IMMIGRATION_STATUS"})


def _load_walks() -> dict[str, dict[str, Any]]:
    """Read the walk corpus, keyed by label (which must match the file stem
    modulo the ``/``→``_`` filename encoding, so a renamed file cannot smuggle
    another walk's expectations in)."""

    walks: dict[str, dict[str, Any]] = {}
    for path in sorted(CORPUS_DIR.glob("*.json")):
        spec = json.loads(path.read_text(encoding="utf-8"))
        label = str(spec["label"])
        assert label.replace("/", "_").replace("=", "_") == path.stem.replace("=", "_"), (
            f"{path.name}: file name does not encode its own label {label!r}"
        )
        walks[label] = spec
    return walks


def test_unsponsored_visit_shortcut_matches_the_signed_stay_boundary(
    walks: dict[str, dict[str, Any]],
) -> None:
    """Probe what the engine needs if the UI skips the family questions."""
    label = "offshore/family/visit_without_sponsor"
    facts = walks[label]["overrides"]
    for days in (180, 181):
        stay = {**facts["intent.stay_days"], "value": days}
        result = _evaluate({**facts, "intent.stay_days": stay}, label, as_of=_AS_OF)["actual"]
        if days == 180:
            assert result["candidates"] == ["C1"]
        else:
            assert result["state"] == "NEEDS_INPUT"
            assert set(result["missing_facts"]) == {
                "family.relation_to_sponsor",
                "family.sponsor_nationalities",
            }


def _evaluate_walks(walks: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Evaluate every walk through ``gold_coverage_eval._evaluate`` — the same
    verify → compile → evaluate → apply_public_policy_adapters path the gold
    replay and the coverage floor use. Never re-implemented here, so this
    census and those gates cannot drift on what "evaluate" means."""

    return {
        label: _evaluate(spec["overrides"], label, as_of=_AS_OF)["actual"]
        for label, spec in sorted(walks.items())
    }


def _walk_flags(spec: dict[str, Any]) -> tuple[str, ...]:
    """The disclosure flags one fixture carries, as a SET in tuple clothing.

    Order is not meaningful and is not asserted anywhere: both
    ``mapDisclosedReviewFlags`` (fact-mapper.ts) and
    ``VisaOracleEvaluateRequest``'s own ``_canonical_review_flags`` validator
    sort the list, and ``_flag_table_violations`` compares sorted tuples.

    An absent key is the EMPTY tuple and nothing else — the same default
    ``api_models.py::VisaOracleEvaluateRequest`` gives the field on the wire, so
    a fixture without it encodes a walk that raises nothing, not a walk whose
    flags are unknown. ``EXPECTED_DISCLOSED_REVIEW_FLAGS`` pins which walks may
    be in which group, so the default can never quietly absorb a lost flag.
    """

    return tuple(str(flag) for flag in spec.get("disclosed_review_flags", ()))


def _evaluate_walks_with_flags(walks: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The FUNNEL-level census: every walk replayed with the flags its own
    fixture carries, through the same ``_evaluate`` path as above.

    This is the half the applicant lives in. ``_evaluate`` validates the flags
    through ``VisaOracleEvaluateRequest`` before they reach
    ``apply_public_policy_adapters``, so a fixture carrying a name the engine
    does not know is a ValidationError here, never an ignored string.
    """

    return {
        label: _evaluate(
            spec["overrides"],
            label,
            as_of=_AS_OF,
            disclosed_review_flags=_walk_flags(spec),
        )["actual"]
        for label, spec in sorted(walks.items())
    }


def _outcome_violations(
    outcomes: dict[str, dict[str, Any]],
    expected: dict[str, tuple[str, tuple[str, ...]]] | None = None,
) -> list[str]:
    """Every walk whose (state, candidates) differ from the pinned pair."""

    pins = EXPECTED_OUTCOME if expected is None else expected
    violations: list[str] = []
    for label in sorted(set(outcomes) | set(pins)):
        actual = outcomes.get(label)
        if actual is None:
            violations.append(f"{label}: pinned but absent from the corpus")
            continue
        if label not in pins:
            violations.append(f"{label}: evaluated but not pinned in EXPECTED_OUTCOME")
            continue
        want_state, want_candidates = pins[label]
        got = (actual["state"], tuple(actual["candidates"]))
        if got != (want_state, want_candidates):
            violations.append(
                f"{label}: expected {want_state} {list(want_candidates)}, got {got[0]} {list(got[1])}"
            )
    return violations


def _reason_violations(
    outcomes: dict[str, dict[str, Any]],
    expected: dict[str, ReasonPin],
) -> list[str]:
    """Every walk whose (no_path_reason_codes, review_reason_codes) differ from
    the pinned pair, in order. A SUPPORTED walk has no row and must carry no
    reason; a non-SUPPORTED walk must have a row; a row must match a
    non-SUPPORTED walk that still exists."""

    violations: list[str] = []
    for label in sorted(set(outcomes) | set(expected)):
        actual = outcomes.get(label)
        if actual is None:
            violations.append(f"{label}: reason-pinned but absent from the corpus")
            continue
        got: ReasonPin = (
            tuple(actual.get("no_path_reason_codes", ())),
            tuple(actual.get("review_reason_codes", ())),
        )
        if actual["state"] == "SUPPORTED_CANDIDATES":
            if label in expected:
                violations.append(f"{label}: reason-pinned but now SUPPORTED_CANDIDATES")
            elif got != ((), ()):
                violations.append(f"{label}: SUPPORTED_CANDIDATES but carries reasons {got}")
            continue
        if label not in expected:
            violations.append(
                f"{label}: {actual['state']} but its reasons {got} are not pinned in EXPECTED_REASONS"
            )
        elif got != expected[label]:
            violations.append(f"{label}: expected reasons {expected[label]}, got {got}")
    return violations


def _candidate_reason_violations(
    sequence: int,
    replayed: dict[str, dict[str, Any]],
) -> list[str]:
    """The reason half of the candidate-pack replay: an UNSIGNED fold is graded
    against its own sequence's reason table before signing, and a candidate with
    no table is a violation by name (never graded against another sequence's)."""

    if sequence not in EXPECTED_REASONS_BY_SEQUENCE:
        return [
            f"candidate seq-{sequence:03d} has no REASON pins: add the no-path / review "
            "reason codes of every non-SUPPORTED walk to `EXPECTED_REASONS_BY_SEQUENCE`"
        ]
    return _reason_violations(replayed, EXPECTED_REASONS_BY_SEQUENCE[sequence])


def _dead_end_violations(
    outcomes: dict[str, dict[str, Any]],
    allowlist: dict[str, tuple[DeadEnd, ...]] | None = None,
) -> list[str]:
    """The invariant, both ways.

    A NEEDS_INPUT walk must be allowlisted and must block on EXACTLY the
    allowlisted facts (a new blocking fact is a new dead end, not a variant of
    an old one), and an allowlisted walk that no longer dead-ends is a STALE
    row that the curing PR must delete — otherwise the allowlist would outlive
    the defect and quietly re-authorise it.
    """

    rows = WALK_DEAD_END_ALLOWLIST if allowlist is None else allowlist
    violations: list[str] = []
    for label in sorted(outcomes):
        actual = outcomes[label]
        allowed = tuple(sorted(dead_end.fact for dead_end in rows.get(label, ())))
        missing = tuple(actual["missing_facts"])
        if actual["state"] == "NEEDS_INPUT":
            if not allowed:
                violations.append(
                    f"{label}: NEEDS_INPUT on {list(missing)} with no allowlist row — "
                    "the interview cannot ask for a fact it has no reachable question for"
                )
            elif missing != allowed:
                violations.append(
                    f"{label}: dead-ends on {list(missing)}, allowlist says {list(allowed)}"
                )
        elif allowed:
            violations.append(
                f"{label}: allowlisted for {list(allowed)} but now ends {actual['state']} — "
                "stale allowlist row, delete it in the PR that cured it"
            )
    for label in sorted(set(rows) - set(outcomes)):
        violations.append(f"{label}: allowlisted but absent from the corpus")
    return violations


def _decide(
    overrides: dict[str, Any], label: str, pack: PackUnderTest | None = None
) -> tuple[Any, Any, Any]:
    """``(raw_decision, compiled, request)``.

    ``_evaluate`` returns the flattened ``actual`` view (codes only), which
    cannot witness ``rule_ids``/``source_refs``. This reuses that module's own
    verified-pack loader and identity provider so the two never diverge on
    which pack, or which instant, is under test.
    """

    pack = _signed_pack() if pack is None else pack
    compiled = pack.compiled
    persona = Persona(
        id=0, label=label, overrides=overrides, expected_state=DecisionState.NEEDS_INPUT
    )
    request = build_persona_request(persona)
    decision = evaluator.evaluate(
        request.applicant_facts(),
        compiled,
        effective_at=pack.as_of,
        observed_at=pack.as_of,
        identity_provider=gold_coverage_eval._offline_identity_provider,
    )
    return decision, compiled, request


def _engine_decision(
    overrides: dict[str, Any], label: str, pack: PackUnderTest | None = None
) -> Any:
    """The RAW ``Decision`` — ``evaluator.evaluate``, no public shaping."""

    decision, _compiled, _request = _decide(overrides, label, pack)
    return decision


def _public_decision(overrides: dict[str, Any], label: str) -> Any:
    """The applicant-facing ``Decision`` — the same verify → compile →
    evaluate → ``apply_public_policy_adapters`` path ``_evaluate`` walks."""

    decision, compiled, request = _decide(overrides, label)
    return evaluate_path.apply_public_policy_adapters(
        decision,
        request.applicant_facts(),
        compiled,
        disclosed_review_flags=request.effective_review_flags(),
    )


def _flag_table_violations(
    walks: dict[str, dict[str, Any]],
    expected: dict[str, tuple[str, ...]] | None = None,
) -> list[str]:
    """The disclosure-flag table, both ways — the shape guard family #3 asks
    for: a pin that only catches a MISSING flag is an UNDER-match, and one
    that only catches an EXTRA flag is an OVER-match.

    A walk carrying flags must be pinned with exactly those flags, and a
    pinned walk that stopped carrying them is a STALE row the curing PR must
    delete — otherwise the table would outlive the layer it describes and go
    on claiming a hold nobody suffers.
    """

    pins = EXPECTED_DISCLOSED_REVIEW_FLAGS if expected is None else expected
    violations: list[str] = []
    for label in sorted(walks):
        carried = _walk_flags(walks[label])
        pinned = pins.get(label, ())
        if tuple(sorted(carried)) != tuple(sorted(pinned)):
            violations.append(
                f"{label}: fixture carries {list(carried)}, table pins {list(pinned)}"
            )
    for label in sorted(set(pins) - set(walks)):
        violations.append(f"{label}: pinned for flags but absent from the corpus")
    return violations


def _scoped_flag_table(*labels: str) -> dict[str, tuple[str, ...]]:
    """``EXPECTED_DISCLOSED_REVIEW_FLAGS`` restricted to ``labels`` — see
    ``_scoped_allowlist`` for why a single-walk assertion must be graded
    against a scoped table and never against the whole one."""

    return {
        label: EXPECTED_DISCLOSED_REVIEW_FLAGS[label]
        for label in labels
        if label in EXPECTED_DISCLOSED_REVIEW_FLAGS
    }


def _scoped_allowlist(*labels: str) -> dict[str, tuple[DeadEnd, ...]]:
    """``WALK_DEAD_END_ALLOWLIST`` restricted to ``labels`` — what a
    single-walk assertion MUST be graded against.

    PR-0 gate finding, 2026-09-06: grading one mutated walk against the whole
    table made ``_dead_end_violations``' trailing "allowlisted but absent from
    the corpus" loop fire once per OTHER row, unconditionally, so the guilt
    assertions below were non-empty no matter what the mutation did — they
    would have passed against an engine that ignored the mutation entirely.
    Same shape for ``_outcome_violations`` and its "pinned but absent" loop.
    Scoping is what restores the guilt: with it, the ONLY thing that can put a
    violation in the list is the walk under test.
    """

    return {
        label: WALK_DEAD_END_ALLOWLIST[label]
        for label in labels
        if label in WALK_DEAD_END_ALLOWLIST
    }


def _scoped_expectation(*labels: str) -> dict[str, tuple[str, tuple[str, ...]]]:
    """``EXPECTED_OUTCOME`` restricted to ``labels`` — see ``_scoped_allowlist``."""

    return {label: EXPECTED_OUTCOME[label] for label in labels if label in EXPECTED_OUTCOME}


def _support_rules_by_product(pack: PackUnderTest | None = None) -> dict[str, tuple[Any, ...]]:
    """``product_code -> the compiled SUPPORT rules that can fire for it``,
    read from the COMPILED highest signed pack at ``_AS_OF``.

    Read from the pack and never from a list in this file on purpose: the
    day a new pack is signed, this set moves by itself and the guard below
    starts demanding a walk for whatever the pack just made supportable.
    A hand-kept list would have to be remembered, and the gap this guard
    exists to close is precisely the one nobody remembered to look for.

    Compiled and effective-filtered rather than read off the raw JSON, on
    the first council round's finding (council round 1, 2026-09-13
    (council/journal.jsonl)). Scanning ``product_version_ids`` in the
    payload gets BOTH directions wrong the moment a pack stops looking like
    today's:

    * a GLOBAL-scope SUPPORT rule carries ``product_version_ids: null`` and
      applies to EVERY product (``compiler.rules_for``), so a payload scan
      would miss it and the guard would stay green over the exact class it
      exists to catch. seq-20 has 6 GLOBAL rules and none of them is a
      SUPPORT — the false green is latent, not present.
    * a payload scan also counts rules and products the evaluator itself
      would skip at ``_AS_OF`` — a rule outside its ``valid_period``, a
      product that is not ACTIVE or outside its own period — which is a
      false RED: the guard would demand a walk naming a product the engine
      cannot emit. Every product in seq-20 is ACTIVE with an open period, so
      this half is latent too.

    Mirroring ``evaluator.evaluate``'s own product selection and
    ``CompiledRulePack.rules_for`` keeps the guard's universe equal to the
    engine's by construction instead of by coincidence.
    """

    pack = _signed_pack() if pack is None else pack
    compiled = pack.compiled
    by_product: dict[str, tuple[Any, ...]] = {}
    for compiled_product in compiled.products:
        if compiled_product.product.status is not VisaProductStatus.ACTIVE:
            continue
        if not evaluator._period_contains(compiled_product.product.valid_period, pack.as_of):
            continue
        support = tuple(
            rule
            for rule in compiled.rules_for(compiled_product, effective_at=pack.as_of)
            # `==`, not `is`: `RuleEffect.type` is the plain string
            # discriminator, and `RuleEffectType` is a `str` Enum, so equality
            # holds for both shapes while identity holds for neither today.
            if rule.effect.type == RuleEffectType.SUPPORT
        )
        if support:
            by_product[compiled_product.product_code] = support
    return by_product


def _support_bearing_product_codes(pack: PackUnderTest | None = None) -> set[str]:
    """The product codes ``_support_rules_by_product`` finds a SUPPORT rule for."""

    return set(_support_rules_by_product(pack))


def _engine_named_products(
    walks: dict[str, dict[str, Any]],
    pack: PackUnderTest | None = None,
) -> dict[str, tuple[str, ...]]:
    """``product_code -> the walks whose ENGINE decision names it``.

    The ENGINE decision, not ``EXPECTED_OUTCOME``'s public one, because the
    question this answers is "can an interview produce facts under which the
    pack supports this product" — a public policy adapter that later abstains
    (the minor privacy hold) is a different layer with a different owner, and
    grading reachability through it would report a product as unreachable
    when the interview reaches it perfectly well.
    """

    named: dict[str, list[str]] = {}
    for label, spec in sorted(walks.items()):
        for candidate in _engine_decision(spec["overrides"], label, pack).candidates:
            named.setdefault(candidate.product_code, []).append(label)
    return {code: tuple(labels) for code, labels in sorted(named.items())}


def _funnel_named_products(
    walks: dict[str, dict[str, Any]],
    pack: PackUnderTest | None = None,
) -> dict[str, tuple[str, ...]]:
    """``product_code -> the walks whose FUNNEL decision names it``.

    The engine decision passed through ``apply_public_policy_adapters`` with
    the disclosure flags the walk's own fixture carries — what the applicant
    is shown. The flagged request is rebuilt field by field exactly as
    ``gold_coverage_eval._evaluate`` rebuilds it (same field-set tripwire), so
    this and the FUNNEL census cannot disagree on what a flag does; unlike
    ``_evaluate`` it takes the pack under test, which is what lets the
    candidate mode ask the applicant-level question at all.
    """

    named: dict[str, list[str]] = {}
    for label, spec in sorted(walks.items()):
        decision, compiled, request = _decide(spec["overrides"], label, pack)
        flags = _walk_flags(spec)
        if flags:
            assert (
                set(VisaOracleEvaluateRequest.model_fields)
                == gold_coverage_eval._REBUILT_REQUEST_FIELDS
            )
            request = VisaOracleEvaluateRequest(
                schema_version=request.schema_version,
                assessment_id=request.assessment_id,
                collected_at=request.collected_at,
                facts=request.facts,
                disclosed_review_flags=flags,  # type: ignore[arg-type]
            )
        public = evaluate_path.apply_public_policy_adapters(
            decision,
            request.applicant_facts(),
            compiled,
            disclosed_review_flags=request.effective_review_flags(),
        )
        for candidate in public.candidates:
            named.setdefault(candidate.product_code, []).append(label)
    return {code: tuple(labels) for code, labels in sorted(named.items())}


ROUTE_NOT_ASSESSED_SUFFIX = "_ROUTE_NOT_ASSESSED"


def _route_not_assessed_codes(pack: PackUnderTest | None = None) -> dict[str, str]:
    """``product_code -> reason code`` for every product the pack parks behind a
    ``*_ROUTE_NOT_ASSESSED`` HARD_FILTER that fires on the STUDY purpose alone.

    Seq-32: E30E and E30F have no interview fact that distinguishes them and their Law cards
    are NOT_FOUND, so the pack excludes them for every student on purpose
    (``hf.e30e-route-not-assessed`` / ``hf.e30f-route-not-assessed``).  They keep their SUPPORT
    rules, so "supported but named by no walk" is the DESIGNED state, not a coverage gap.  The
    set is DERIVED from the pack under test (never hand-written), so it empties itself the day
    the pack drops the filter; ``test_the_route_not_assessed_products_are_exactly_e30e_and_e30f``
    pins what it may contain and ``..._are_named_by_no_walk`` keeps the excuse honest.
    """

    pack = _signed_pack() if pack is None else pack
    compiled = pack.compiled
    found: dict[str, str] = {}
    for compiled_product in compiled.products:
        for rule in compiled.rules_for(compiled_product, effective_at=pack.as_of):
            if rule.stage is not RuleStage.HARD_FILTER:
                continue
            if rule.effect.type != RuleEffectType.EXCLUDE:
                continue
            reason = getattr(rule.effect, "reason_code", None) or ""
            when = rule.when
            fact = getattr(getattr(when, "fact", None), "value", getattr(when, "fact", None))
            values = [getattr(v, "value", v) for v in getattr(when, "values", ())]
            if (
                reason.endswith(ROUTE_NOT_ASSESSED_SUFFIX)
                and getattr(when, "op", None) == "intersects"
                and fact == "intent.purposes"
                and values == ["STUDY"]
            ):
                found[compiled_product.product_code] = reason
    return found


def _unreached_support_products(
    named: dict[str, tuple[str, ...]],
    *,
    excused: dict[str, RuledUnreachable] | None = None,
    pack: PackUnderTest | None = None,
) -> list[str]:
    """SUPPORT-bearing products no walk names, minus the ruling rows and the products the
    pack itself parks behind a ROUTE_NOT_ASSESSED filter."""

    excused = UNREACHABLE_BY_RULING if excused is None else excused
    parked = set(_route_not_assessed_codes(pack))
    return sorted(_support_bearing_product_codes(pack) - set(named) - set(excused) - parked)


def _stale_ruling_rows(
    named: dict[str, tuple[str, ...]],
    *,
    excused: dict[str, RuledUnreachable] | None = None,
) -> list[str]:
    """Ruling rows whose product a walk DOES name — cure the row away."""

    excused = UNREACHABLE_BY_RULING if excused is None else excused
    return sorted(set(excused) & set(named))


def _proves_it_cannot_fire_without(condition: Any, fact: str) -> bool:
    """Whether ``condition`` is PROVABLY unable to evaluate TRUE while ``fact``
    is UNKNOWN.

    One-directional on purpose, and the name says which direction: ``True``
    means proven, ``False`` means NOT PROVEN by this analysis — never "proven
    reachable". Council round 3 (council/journal.jsonl) rejected the earlier name
    (``_condition_cannot_fire_without``) for exactly that confusion: it read
    as a decision procedure, and the caller then turned "my conservative
    analysis could not prove it" into "this route is reachable, delete the
    ruling". The conservative direction is the safe one — an unproven row
    demands re-justification, not a silent pass — but it must not be reported
    as a proof of the opposite.

    Council round 2 (council/journal.jsonl) showed
    why membership in ``CompiledRule.required_facts`` is not this property:
    that set is SYNTACTIC — every fact the AST mentions — so a rule shaped
    ``any(eq(requested_product_code, "BRIDGING"), intersects(purposes, OTHER))``
    lists the forbidden fact and still evaluates TRUE with the fact UNKNOWN.
    The seat reproduced exactly that. A ruling row justified by such a rule
    would be an excuse for a route the funnel can already walk.

    So the test is structural and sound rather than syntactic: under Kleene
    semantics (``ast.py``) an ``all`` node is FALSE if any child is FALSE and
    UNKNOWN if any child is UNKNOWN, so it can never be TRUE when a child is
    not TRUE. A scalar/set leaf on an UNKNOWN fact is UNKNOWN; ``known(fact)``
    on an UNKNOWN fact is FALSE. Either way, a leaf reading the fact anywhere
    on the AND-spine keeps the whole condition away from TRUE.

    ``unknown(fact)`` is the one leaf that is TRUE *because* the fact is
    missing, and is excluded explicitly — a rule that fires ON the absence is
    the opposite of a rule that depends on the presence. Its negation,
    ``not(unknown(fact))``, is accepted: it is ``known(fact)`` spelled the long
    way, FALSE whenever the fact is missing (round 3's own counterexample).
    ``any`` is accepted only when EVERY branch is itself proven — a
    disjunction cannot be TRUE unless some branch is, so if no branch can be,
    neither can it. Anything else returns False, which is not a claim that the
    rule fires without the fact, only that this analysis did not prove it did
    not.
    """

    op = getattr(condition, "op", None)
    if op == "all":
        return any(_proves_it_cannot_fire_without(arg, fact) for arg in condition.args)
    if op == "any":
        return bool(condition.args) and all(
            _proves_it_cannot_fire_without(arg, fact) for arg in condition.args
        )
    if op == "not":
        inner = condition.arg
        return (
            getattr(inner, "op", None) == "unknown"
            and getattr(getattr(inner, "fact", None), "value", None) == fact
        )
    if op == "unknown":
        return False
    referenced = getattr(condition, "fact", None)
    if referenced is None:
        return False
    return getattr(referenced, "value", referenced) == fact


def _ruling_rows_without_a_proven_dependency(
    *,
    excused: dict[str, RuledUnreachable] | None = None,
    pack: PackUnderTest | None = None,
) -> list[str]:
    """Ruling rows carrying a SUPPORT route whose dependency on the forbidden
    fact this analysis cannot prove — either because the route genuinely no
    longer needs the fact, or because it is written in a shape
    ``_proves_it_cannot_fire_without`` does not reason about.

    Both readings demand the same gesture (re-justify the row against the new
    pack, or give the product a walk and delete the row), which is why they
    share a return value — but they are NOT the same claim, and the assertion
    that consumes this says so. This is the half a "does a walk name it?"
    check cannot see: the product is still named by no walk, so the guard and
    the staleness mirror both stay green, while the reason the row was granted
    may have evaporated.
    """

    excused = UNREACHABLE_BY_RULING if excused is None else excused
    support_rules = _support_rules_by_product(pack)
    offenders: list[str] = []
    for code, row in excused.items():
        rules = support_rules.get(code, ())
        if any(not _proves_it_cannot_fire_without(rule.when, row.forbidden_fact) for rule in rules):
            offenders.append(code)
    return sorted(offenders)


@pytest.fixture(scope="module")
def walks() -> dict[str, dict[str, Any]]:
    return _load_walks()


@pytest.fixture(scope="module")
def outcomes(walks: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return _evaluate_walks(walks)


@pytest.fixture(scope="module")
def flagged_outcomes(walks: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return _evaluate_walks_with_flags(walks)


@pytest.fixture(scope="module")
def engine_named(walks: dict[str, dict[str, Any]]) -> dict[str, tuple[str, ...]]:
    return _engine_named_products(walks)


@pytest.fixture(scope="module")
def funnel_named(walks: dict[str, dict[str, Any]]) -> dict[str, tuple[str, ...]]:
    return _funnel_named_products(walks)


@pytest.fixture(scope="module")
def candidate_pack() -> PackUnderTest:
    pack = _candidate_pack()
    if pack is None:
        pytest.skip("no unsigned production source pack sits above the highest signed one")
    return pack


@pytest.fixture(scope="module")
def candidate_engine_named(
    walks: dict[str, dict[str, Any]], candidate_pack: PackUnderTest
) -> dict[str, tuple[str, ...]]:
    return _engine_named_products(walks, candidate_pack)


@pytest.fixture(scope="module")
def candidate_funnel_named(
    walks: dict[str, dict[str, Any]], candidate_pack: PackUnderTest
) -> dict[str, tuple[str, ...]]:
    return _funnel_named_products(walks, candidate_pack)


def test_r2_retirement_walks_below_55_visit_the_age_notice_and_the_rest_do_not(
    walks: dict[str, dict[str, Any]],
) -> None:
    """R2 (2026-10-11): the interview shows ``retirement_age_notice`` right
    after ``trip_scope`` to a retirement visitor below 55 on the corpus clock
    (the generator takes its one option, Continue, so every outcome pin above
    is unchanged). The age-64 walks never see it. Derived from each walk's own
    birth date, so a walk added later is judged by the same rule.
    """

    retirement = {
        label: spec for label, spec in walks.items() if "retirement_basis" in spec["asked"]
    }
    assert retirement, "no retirement walk in the corpus: the check below would be vacuous"
    visited = {k for k, v in retirement.items() if "retirement_age_notice" in v["asked"]}
    below_55 = set()
    for label, spec in retirement.items():
        born = date.fromisoformat(str(spec["overrides"]["person.birth_date"]["value"]))
        today = date(2026, 9, 6)
        age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
        if age < 55:
            below_55.add(label)
    assert below_55, "no retirement walk below 55: the notice is never visited"
    assert visited == below_55
    for label in visited:
        asked = walks[label]["asked"]
        assert asked.index("retirement_age_notice") == asked.index("trip_scope") + 1
        assert asked.index("retirement_age_notice") + 1 == asked.index("retirement_basis")


def test_corpus_has_the_expected_real_interview_walks(walks: dict[str, dict[str, Any]]) -> None:
    """An empty or shrunken corpus fails loudly: a census that passes because
    nobody fed it any walks is the green-but-dead shape (cicatrix #2).

    43 before PR-3, 61 before PR-5, 67 before PR-D3, 78 before D4a, 76 before
    PR-D4d, 82 before PR-D4c-2. PR-5's 6 new walks are the 5 offshore `retirement` bases plus the
    onshore neutral `retirement` walk, each replayed with `birth_date`
    overridden to `RETIREMENT_AGE_64_BIRTH_DATE` (age 64 on `CORPUS_TODAY`)
    instead of the corpus-wide default 25 — the generator's own age
    dimension, not a new tree branch. PR-D3's 11 new walks are real new
    branches: the two invest-vehicle below-threshold routes, the three
    declared-paid-activity branches, the retirement
    property/bank_deposit/undecided branches that used to dead-end, and the
    two STEPCHILD sponsor-permit answers — see `generate-walk-corpus.ts`.
    D4a REMOVES those same two STEPCHILD sponsor-permit walks: the D3-4 hold
    and the question they exercised had no pack requirement behind them for
    E31D (fresh grader review) and were retired, so the corpus shrinks
    78 -> 76. PR-D4d (THIS PR) adds 6: one walk per seq-21 product with the
    `sponsor.type` value that product's rule requires (`offshore/work/
    sponsor_government` covers E33A/E33B/E23V at once — identical
    condition; `offshore/work/sponsor_individual` covers E23U;
    `offshore/invest/pt_pma/sponsor_government` covers E33C, INVESTMENT
    purpose), one proving work item 1's new `other`+paid question end to
    end (`offshore/other/paid/sponsor_government`), one proving an
    unresolved answer is silence not a hold (`offshore/work/
    sponsor_unsure`), and the C6 regression walk
    (`offshore/other/no_paid_activity/medical`, coordinator-authorised scope
    addition) — corpus grows 76 -> 82. Every OTHER walk in the corpus is
    unchanged, byte-for-byte, EXCEPT the four `other`-tile walks whose
    `other_paid_activity` already resolves (`offshore/other`,
    `onshore/other`, `offshore/other/paid/employer_no`, `offshore/other/
    paid/sponsor_unsure`): work item 1 makes their branch ask
    `sponsor_category` for the first time, so their wire `sponsor.type`
    moves UNKNOWN(NOT_ASKED) -> KNOWN(NONE) — a byte change with no state
    change, verified by `test_every_walk_ends_in_its_pinned_outcome` staying
    green on their unmoved EXPECTED_OUTCOME entries.

    PR-D4c-2 (THIS PR, owner ruling SHWEB-20260911) adds 2: an explicit USD
    answer (`offshore/invest/merit/currency_usd`) and the explicit "I can't
    say yet" answer (`offshore/invest/undecided/currency_still_unsure`) for
    the new currency-bound `investment.investment_amount_usd` fact — corpus
    grows 82 -> 84. Three more walks change BYTES only, not count or state:
    `offshore/invest/merit`/`family`/`undecided` (unmodified) now also ask
    `investment_currency` as their branch's new first question, and its
    first OPTION is `idr` (tree.ts), so the untouched default answers it and
    the now-reachable `investment_capital_idr` too — that fact moves
    UNKNOWN(NOT_ASKED) -> KNOWN(1000000000) on all three, verified by
    `test_every_walk_ends_in_its_pinned_outcome` staying green on their
    unmoved EXPECTED_OUTCOME entries. `pt_pma`/`property`/`bank_deposit` are
    untouched, byte-for-byte — that branch, and the E28A rules that read it,
    are deliberately out of this PR's scope.

    W-VO-E (THIS PR) adds 10, corpus 84 -> 94, and changes NO existing
    fixture by a single byte (no tree/mapper edit: `git status` showed ten
    new files and no modified one). Every one of the ten answers a question
    the interview ALREADY asks with something other than its FIRST option —
    a visa-free nationality and a 21-day stay, a 45-day stay, MULTIPLE
    entry, business pay from abroad, an offshore investment application,
    that application with the capital figures E28A's rule reads, an
    education sponsor, a vocational level, a remote worker with no
    Indonesian employer/clients/pay/company, and a minor joining a parent.
    Eleven products that carried a SUPPORT rule in the signed pack and were
    named on zero walks are now named; the twelfth (BRIDGING) is
    unreachable by owner ruling — see `UNREACHABLE_BY_RULING` below.

    W-VO-Q (mission SAETTA-VO3) adds 17, corpus 94 -> 111, and DOES change
    existing fixtures: the tree now asks the ten seq-21 qualification facts,
    whose first option is "yes", so every default walk on the `work`,
    INVESTMENT-purpose `invest` and paid-`other` branches gains the new
    questions in `asked` and the facts KNOWN in `overrides`. No existing
    walk's (state, candidates) moves on signed seq-20 — it reads none of the
    ten — which `test_every_walk_ends_in_its_pinned_outcome` proves; on signed
    seq-21 the moves are `_SEQ21_OUTCOME_CHANGES`, every one an added product.
    The new walks are the `capital_market` vehicle's default walk, one seq-21
    product per walk, the honest "no" on each question, and four business
    explorers (item 7: the D12 walk, with and without a sponsor, the default
    and the named dead end).

    E23V-DEFECT (mission seq-22) adds 1, corpus 111 -> 112:
    `offshore/work/sponsor_government/trade_office_only/employer_no`, the
    `trade_office_only` branch's own `work_payer` answered "no" instead of
    the corpus-wide default "yes". No existing fixture changes — `work_payer`
    was already asked on this branch (`FIXED_CATEGORY_QUESTIONS.work`), only
    never answered anything but the default. On signed seq-20 this walk
    dead-ends on the generic cause (`el.e23-employment-support` already
    requires `work.employer_is_indonesian_entity == true`); on the seq-21
    candidate it dead-ends on `PAID_ACTIVITY_WITHOUT_INDONESIAN_SPONSOR`
    instead (`hf.employment-without-indonesian-sponsor` sweeps E23V in) —
    same (state, candidates) pin both sides, see the comment on this walk's
    `EXPECTED_OUTCOME` row for what moved and what did not.

    A4 (mission VISA-ORACLE-DW-20260919) adds 3, corpus 112 -> 115:
    `offshore/tourism/disclosed_conditions` (the nine conditioning
    `review_gate` items in one walk — `review_gate` is a comma-joined SET,
    `fact-mapper.ts:406`), `offshore/tourism/disclosed_criminal`
    (`criminal_record` ALONE, a `HUMAN_REVIEW_REQUIRED` fixture by design
    since it HOLDS and empties candidates), and
    `offshore/tourism/multi_purpose` (`trip_scope: "multiple"`, otherwise
    byte-identical to `offshore/tourism`). These close twelve of the
    fourteen `DisclosedReviewFlag` members that no corpus walk had ever
    raised — see `test_every_disclosure_flag_is_raised_by_at_least_one_walk`
    below. The fourteenth, `CONFLICTING_IMMIGRATION_STATUS`, is impossible
    from the interview by construction (every walk's
    `immigration.overstay_days` is `KNOWN 0`) and is covered by an
    allowlist row instead. No existing fixture changes a byte.

    Slice A7-M, 2026-09-22: adds 1, corpus 115 -> 116:
    `offshore/family/PARENT/spNat=IT/minor/guardian=no` — the same facts as
    the sibling `offshore/family/PARENT/spNat=IT/minor` walk, only
    `guardian_consent: "no"` differs, exercising the earned privacy hold's
    `false` arm by a real walk. One existing fixture changes one byte:
    `offshore/family/PARENT/spNat=IT/minor`'s `person.guardian_consent`
    moves from `UNKNOWN NOT_ASKED` to `KNOWN true` (the tree now asks the
    question and this walk takes its first option).

    PR-11 (Visa Oracle retirement audit, 2026-10-11): adds 13, corpus 116 ->
    129, and changes NO existing fixture by a byte. All 13 are age-64
    retirement walks that answer the money questions with explicit values on
    either side of the pack's bounds (deposit 49,999 / 50,000, state bank,
    own name, income 2,999 / 3,000) instead of the corpus-wide 1,000,000,000
    default — see `_PR11_RETIREMENT_OUTCOMES`.

    Seq-28 Step B (2026-10-11): adds 2, corpus 129 -> 131:
    `offshore/remote/foreign_only/income_59999` and `income_60000`. Both are
    E33G under seq-20..27 because those packs do not read the new fact.

    Seq-29 (2026-10-12): adds 1, corpus 131 -> 132: `offshore/family/SIBLING/spNat=IT/
    minor`, the one minor sibling that keeps E31J named once the pack excludes adults.

    PR-12 (2026-10-13): adds 12, corpus 132 -> 144: the E23-family work-tile
    variants (payer, sponsor confirmation and sponsor category answered away
    from the default; see `_PR12_WORK_OUTCOMES`).

    T06 (2026-10-14): adds 27, corpus 144 -> 171: the visit stay bounds, entry
    patterns, business activities and other purposes (see `_T06_VISIT_OUTCOMES`).

    PR-13 (2026-10-15): adds 9, corpus 171 -> 180: the global filters on the
    employment tile (see `_PR13_GLOBAL_FILTER_ROWS`).

    E28A own-shareholding step B (2026-10-17): adds 2, corpus 180 -> 182:
    `offshore/invest/pt_pma/own_shareholding_9999999999` and `..._10000000000`.
    Both answer like `full_capital` on every pack up to seq-30, which does not
    read the fact.

    seq-32 (E30 level bands, 2026-10-22): adds 1, corpus 182 -> 183:
    `offshore/study/undergraduate/education_sponsor`, the walk that keeps E30B reachable
    once VOCATIONAL leaves its level band.  It answers like the vocational walk up to seq-31."""

    assert len(walks) == 185, f"expected 185 interview walks, found {len(walks)}"
    assert sorted(walks) == sorted(EXPECTED_OUTCOME), "corpus and EXPECTED_OUTCOME disagree"
    for label, spec in walks.items():
        assert spec["asked"], f"{label}: walk carries no asked-question history"
        assert spec["overrides"], f"{label}: walk carries no wire facts"


def test_every_walk_ends_in_its_pinned_outcome(outcomes: dict[str, dict[str, Any]]) -> None:
    violations = _outcome_violations(outcomes)
    assert not violations, "interview-walk outcomes moved:\n  " + "\n  ".join(violations)


def test_volunteer_institution_does_not_establish_a_family_sponsor(
    outcomes: dict[str, dict[str, Any]], flagged_outcomes: dict[str, dict[str, Any]],
) -> None:
    label = "offshore/other/volunteer"
    assert outcomes[label]["missing_facts"] == ["family.sponsor_confirmed"]
    public = flagged_outcomes[label]
    assert public["state"] == "NO_SUPPORTED_PATH"
    assert public["candidates"] == []
    assert public["no_path_reason_codes"] == ["DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH"]


def test_every_non_supported_walk_ends_in_its_pinned_reasons(
    outcomes: dict[str, dict[str, Any]],
) -> None:
    """The CAUSE half of the census: (state, candidates) says WHERE a walk
    ends, this says WHY. A walk whose reason drifts to another code (a swapped
    cause, a Second Home reason, a dropped one) stays green on
    ``test_every_walk_ends_in_its_pinned_outcome`` and prints a different
    sentence to a real person; here it is red, by label and by code."""

    violations = _reason_violations(outcomes, EXPECTED_REASONS)
    assert not violations, "interview-walk reason codes moved:\n  " + "\n  ".join(violations)


def test_every_flagged_walk_ends_in_its_pinned_reasons(
    flagged_outcomes: dict[str, dict[str, Any]],
) -> None:
    """The same pin at FUNNEL level — the sheet the applicant meets, with the
    walk's own disclosure flags applied. The engine pins, overridden by the
    seven rows a flag rewrites (``FUNNEL_REASON_CHANGES``), and nothing else."""

    violations = _reason_violations(flagged_outcomes, FUNNEL_EXPECTED_REASONS)
    assert not violations, "funnel reason codes moved:\n  " + "\n  ".join(violations)


def test_the_reason_pins_name_the_causes_this_audit_found_unpinned() -> None:
    """Visit-family F125 / work-family F56: the four visit causes and the
    paid-activity pair were the unpinned rows. Stated in code, per sequence, so
    the pin table cannot be emptied to green without a reviewer seeing the label
    go. The business row differs by sequence (seq-27 names AGE_BELOW_55 beside
    it, seq-28 does not), so each table is asserted on its own."""

    seq27 = EXPECTED_REASONS_BY_SEQUENCE[27]
    seq28 = EXPECTED_REASONS_BY_SEQUENCE[28]
    assert seq27["offshore/business"] == (
        ("BUSINESS_LOCAL_COMPENSATION_NOT_ALLOWED", "AGE_BELOW_55"),
        (),
    )
    assert seq28["offshore/business"] == (("BUSINESS_LOCAL_COMPENSATION_NOT_ALLOWED",), ())
    for table in (seq27, seq28):
        assert table["onshore/business"] == table["offshore/business"]
        assert table["offshore/other/no_paid_activity"] == (("BVK_NATIONALITY_ONLY",), ())
        assert table["offshore/business/exploring/sponsor_no/no_route"] == (
            ("D12_NOT_CONVERTIBLE",),
            (),
        )
        assert table["offshore/other/paid/employer_no"] == (
            ("PAID_ACTIVITY_WITHOUT_INDONESIAN_SPONSOR", "E33A_SPONSOR_NOT_GOVERNMENT"),
            (),
        )
    assert _SEQ28_E33G_59999_WALK not in seq27
    assert seq28[_SEQ28_E33G_59999_WALK] == (("E33G_INCOME_BELOW_THRESHOLD",), ())


def test_guilt_a_swapped_cause_is_caught(outcomes: dict[str, dict[str, Any]]) -> None:
    label = "offshore/other/paid/employer_no"
    swapped = {
        **outcomes,
        label: {**outcomes[label], "no_path_reason_codes": ["BVK_NATIONALITY_ONLY"]},
    }
    violations = _reason_violations(swapped, EXPECTED_REASONS)
    assert len(violations) == 1 and violations[0].startswith(label), violations


def test_guilt_a_dropped_or_added_cause_is_caught(outcomes: dict[str, dict[str, Any]]) -> None:
    # A walk with >= 2 codes on seq-28 (the business rows carry one there, so
    # dropping/reordering needs the paid-activity pair).
    label = "offshore/other/paid/employer_no"
    assert len(EXPECTED_REASONS_BY_SEQUENCE[28][label][0]) >= 2
    # Graded against the table of the sequence the `outcomes` fixture replays.
    pinned_codes = EXPECTED_REASONS[label][0]
    assert len(pinned_codes) >= 2, pinned_codes
    signed_table = EXPECTED_REASONS
    dropped = {
        **outcomes,
        label: {**outcomes[label], "no_path_reason_codes": [pinned_codes[0]]},
    }
    assert [v.split(":")[0] for v in _reason_violations(dropped, signed_table)] == [label]
    added = {
        **outcomes,
        label: {**outcomes[label], "no_path_reason_codes": [*pinned_codes, "AGE_BELOW_55"]},
    }
    assert [v.split(":")[0] for v in _reason_violations(added, signed_table)] == [label]
    reordered = {
        **outcomes,
        label: {**outcomes[label], "no_path_reason_codes": list(reversed(pinned_codes))},
    }
    assert [v.split(":")[0] for v in _reason_violations(reordered, EXPECTED_REASONS)] == [label]
    moved_to_review = {
        **outcomes,
        label: {**outcomes[label], "no_path_reason_codes": [], "review_reason_codes": ["X"]},
    }
    assert [v.split(":")[0] for v in _reason_violations(moved_to_review, EXPECTED_REASONS)] == [
        label
    ]


def test_guilt_a_supported_walk_that_gains_a_reason_is_caught(
    outcomes: dict[str, dict[str, Any]],
) -> None:
    supported = next(
        label
        for label, actual in sorted(outcomes.items())
        if actual["state"] == "SUPPORTED_CANDIDATES"
    )
    gained = {**outcomes, supported: {**outcomes[supported], "review_reason_codes": ["SOMETHING"]}}
    assert [v.split(":")[0] for v in _reason_violations(gained, EXPECTED_REASONS)] == [supported]


def test_guilt_a_walk_that_leaves_supported_without_a_pin_is_caught(
    outcomes: dict[str, dict[str, Any]],
) -> None:
    supported = next(
        label
        for label, actual in sorted(outcomes.items())
        if actual["state"] == "SUPPORTED_CANDIDATES"
    )
    fallen = {
        **outcomes,
        supported: {
            **outcomes[supported],
            "state": "NO_SUPPORTED_PATH",
            "no_path_reason_codes": ["NEW_CAUSE"],
        },
    }
    violations = _reason_violations(fallen, EXPECTED_REASONS)
    assert len(violations) == 1 and "not pinned" in violations[0], violations


def test_guilt_a_pinned_walk_that_vanishes_or_turns_supported_is_caught(
    outcomes: dict[str, dict[str, Any]],
) -> None:
    label = "onshore/retirement"
    gone = {k: v for k, v in outcomes.items() if k != label}
    assert [v.split(":")[0] for v in _reason_violations(gone, EXPECTED_REASONS)] == [label]
    cured = {
        **outcomes,
        label: {**outcomes[label], "state": "SUPPORTED_CANDIDATES", "no_path_reason_codes": []},
    }
    assert [v.split(":")[0] for v in _reason_violations(cured, EXPECTED_REASONS)] == [label]


def test_guilt_a_candidate_sequence_without_a_reason_table_is_caught(
    outcomes: dict[str, dict[str, Any]],
) -> None:
    """Red-team T04 round 1 (MEDIUM): the candidate-pack replay graded outcomes,
    dead ends and the state census but never reasons, so an UNSIGNED fold could
    reorder or swap a client-visible reason code and stay green until the
    signing PR. A candidate sequence with no reason table must fail by name."""

    unpinned = max(EXPECTED_REASONS_BY_SEQUENCE) + 1
    violations = _candidate_reason_violations(unpinned, outcomes)
    assert len(violations) == 1 and f"seq-{unpinned:03d}" in violations[0], violations
    assert "EXPECTED_REASONS_BY_SEQUENCE" in violations[0], violations


def test_guilt_a_candidate_sequence_that_moves_a_reason_is_caught(
    outcomes: dict[str, dict[str, Any]],
) -> None:
    label = "offshore/other/paid/employer_no"
    reordered = {
        **outcomes,
        label: {
            **outcomes[label],
            "no_path_reason_codes": list(reversed(outcomes[label]["no_path_reason_codes"])),
        },
    }
    violations = _candidate_reason_violations(_SIGNED_SEQUENCE, reordered)
    assert len(violations) == 1 and violations[0].startswith(label), violations


def test_innocence_a_candidate_sequence_with_its_table_replays_clean(
    walks: dict[str, dict[str, Any]],
) -> None:
    """The candidate path itself (`_outcomes_on` over a source pack), not the
    signed-pack fixture: seq-27's own source replays clean against its table."""

    path = PACKS_DIR / f"rulepack-prod-{_SIGNED_SEQUENCE:03d}.source.json"
    replayed = _outcomes_on(walks, _pack_from_source(path))
    assert _candidate_reason_violations(_SIGNED_SEQUENCE, replayed) == []


def test_innocence_the_pinned_reasons_are_exactly_the_non_supported_walks(
    outcomes: dict[str, dict[str, Any]],
) -> None:
    assert sorted(EXPECTED_REASONS) == sorted(
        label for label, actual in outcomes.items() if actual["state"] != "SUPPORTED_CANDIDATES"
    )
    assert not _reason_violations(outcomes, EXPECTED_REASONS)


def test_the_census_pins_the_signed_sequence() -> None:
    """A newly signed pack with no pins must fail HERE, by name — not as a
    wall of "evaluated but not pinned" rows, and never by quietly grading the
    corpus against the previous sequence's answers."""

    assert _SIGNED_SEQUENCE in EXPECTED_OUTCOME_BY_SEQUENCE, (
        f"rulepack-prod-{_SIGNED_SEQUENCE:03d} is the highest signed pack and the "
        "census has no outcome pins for it: add its changes next to "
        "`_SEQ21_OUTCOME_CHANGES`, and its rows to the per-sequence allowlist and "
        "dead-end tables"
    )
    assert _SIGNED_SEQUENCE in WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE
    assert _SIGNED_SEQUENCE in EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE
    assert _SIGNED_SEQUENCE in EXPECTED_REASONS_BY_SEQUENCE, (
        f"rulepack-prod-{_SIGNED_SEQUENCE:03d} is the highest signed pack and the "
        "census has no REASON pins for it: add the no-path / review reason codes of "
        "every non-SUPPORTED walk to `EXPECTED_REASONS_BY_SEQUENCE`"
    )
    # The sequences share one corpus, so they must pin the same walks.
    common_labels = (
        set(_EXPECTED_OUTCOME_ON_SEQ20)
        | set(_PR11_RETIREMENT_OUTCOMES)
        | set(_PR12_WORK_OUTCOMES)
        | set(_T06_VISIT_OUTCOMES)
        | set(_PR13_GLOBAL_FILTER_ROWS)
        | {"offshore/business/exploring_meetings/single", "offshore/family/visit_without_sponsor"}
    )
    for sequence, pins in EXPECTED_OUTCOME_BY_SEQUENCE.items():
        expected_labels = common_labels | ({_SEQ28_E33G_59999_WALK} if sequence >= 28 else set())
        assert set(pins) == expected_labels, sequence
    # Every seq-21 change is an ADDITION: no walk loses a candidate the
    # seq-20 table gave it (the one state change keeps no candidate to lose).
    for label, (_state, candidates) in _SEQ21_OUTCOME_CHANGES.items():
        assert set(_EXPECTED_OUTCOME_ON_SEQ20[label][1]) <= set(candidates), label
    # Same check for seq-22: the employer_no row goes from () to (E23V,),
    # still an addition (it had nothing to lose).
    for label, (_state, candidates) in _SEQ22_OUTCOME_CHANGES.items():
        assert set(_EXPECTED_OUTCOME_ON_SEQ20[label][1]) <= set(candidates), label


def _outcomes_on(
    walks: dict[str, dict[str, Any]], pack: PackUnderTest
) -> dict[str, dict[str, Any]]:
    """``_evaluate_walks`` for a pack handed in rather than selected from disk:
    the same evaluate → ``apply_public_policy_adapters`` path with no flags,
    flattened by the same ``_decision_actual``. The innocence test below
    proves the two paths agree on the signed pack."""

    out: dict[str, dict[str, Any]] = {}
    for label, spec in sorted(walks.items()):
        decision, compiled, request = _decide(spec["overrides"], label, pack)
        public = evaluate_path.apply_public_policy_adapters(
            decision,
            request.applicant_facts(),
            compiled,
            disclosed_review_flags=request.effective_review_flags(),
        )
        out[label] = _decision_actual(public)
    return out


def test_innocence_the_pack_handed_in_replay_is_the_census_replay(
    walks: dict[str, dict[str, Any]],
    outcomes: dict[str, dict[str, Any]],
) -> None:
    """``_outcomes_on`` is only a witness for the candidate if it IS the
    census's own evaluation: on the signed pack the two agree walk by walk."""

    assert _outcomes_on(walks, _signed_pack()) == outcomes


def test_every_walk_ends_in_its_pinned_outcome_on_the_candidate_pack(
    walks: dict[str, dict[str, Any]],
    candidate_pack: PackUnderTest,
) -> None:
    """The next sequence's pins, exercised BEFORE its signature: while an
    unsigned source sits above signed seq-20, the corpus is graded against
    it with that sequence's own table, so those pins are proven on main
    today and not first in the PR that lands the bundle. The candidate is
    the HIGHEST such source — seq-22 today (``_candidate_source_pack_path``);
    when this test was written it was seq-21, which was signed but stopped
    before activation and never entered this repo (``fold_pack_seq22.py``),
    so seq-22 took its place with no code change here. Once the current candidate is
    signed this skips and ``test_every_walk_ends_in_its_pinned_outcome``
    grades the same table against the verified bytes."""

    sequence = candidate_pack.compiled.sequence
    assert sequence in EXPECTED_OUTCOME_BY_SEQUENCE, f"no pins for candidate seq-{sequence}"
    replayed = _outcomes_on(walks, candidate_pack)
    violations = _outcome_violations(replayed, EXPECTED_OUTCOME_BY_SEQUENCE[sequence])
    assert not violations, "candidate-pack outcomes moved:\n  " + "\n  ".join(violations)
    dead_ends = _dead_end_violations(replayed, WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[sequence])
    assert not dead_ends, "candidate-pack dead ends:\n  " + "\n  ".join(dead_ends)
    unaskable = _unaskable_violations(walks, WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[sequence])
    assert not unaskable, "candidate-pack allowlist reasons are false:\n  " + "\n  ".join(unaskable)
    reasons = _candidate_reason_violations(sequence, replayed)
    assert not reasons, "candidate-pack reasons moved:\n  " + "\n  ".join(reasons)
    census = dict(Counter(outcome["state"] for outcome in replayed.values()))
    assert census == EXPECTED_STATE_CENSUS_BY_SEQUENCE[sequence]
    fact_census = Counter(
        fact
        for outcome in replayed.values()
        if outcome["state"] == "NEEDS_INPUT"
        for fact in outcome["missing_facts"]
    )
    assert dict(fact_census) == EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE[sequence]
    held = {
        label for label, outcome in replayed.items() if outcome["state"] == "HUMAN_REVIEW_REQUIRED"
    }
    assert held == PRIVACY_HELD_WALKS | STUDIO_HELD_WALKS_BY_SEQUENCE[sequence]


@pytest.mark.parametrize(
    "sequence",
    [
        sequence
        for sequence in sorted(EXPECTED_OUTCOME_BY_SEQUENCE)
        if (PACKS_DIR / f"rulepack-prod-{sequence:03d}.source.json").is_file()
    ],
)
def test_retirement_walks_replay_to_their_pins_on_every_pinned_sequence(
    walks: dict[str, dict[str, Any]], sequence: int
) -> None:
    """The 13 PR-11 pins are replayed, not asserted by copy: each pinned
    sequence's own source pack evaluates the whole corpus, and both the
    (state, candidates) table and the state census must equal that sequence's
    literals exactly."""

    path = PACKS_DIR / f"rulepack-prod-{sequence:03d}.source.json"
    assert path.is_file(), f"no source pack on disk for pinned seq-{sequence}"
    replayed = _outcomes_on(walks, _pack_from_source(path))
    retirement = {k: v for k, v in replayed.items() if k in _PR11_RETIREMENT_OUTCOMES}
    assert len(retirement) == 13
    violations = _outcome_violations(retirement, _PR11_RETIREMENT_OUTCOMES)
    assert not violations, "\n  ".join(violations)
    census = dict(Counter(o["state"] for o in replayed.values()))
    assert census == EXPECTED_STATE_CENSUS_BY_SEQUENCE[sequence]


@pytest.mark.parametrize(
    "sequence",
    [
        sequence
        for sequence in sorted(EXPECTED_OUTCOME_BY_SEQUENCE)
        if (PACKS_DIR / f"rulepack-prod-{sequence:03d}.source.json").is_file()
    ],
)
def test_the_e23_work_walks_replay_to_their_pins_on_every_pinned_sequence(
    walks: dict[str, dict[str, Any]], sequence: int
) -> None:
    """PR-12: the 12 work-tile walks are replayed on each pinned sequence's
    own source pack (seq-20..29), never trusted from the signed sequence's
    table alone: seq-20 reads none of the sponsor qualification facts, so its
    table differs from seq-21..29's."""

    path = PACKS_DIR / f"rulepack-prod-{sequence:03d}.source.json"
    replayed = _outcomes_on(walks, _pack_from_source(path))
    pins = _PR12_WORK_OUTCOMES_SEQ20 if sequence == 20 else _PR12_WORK_OUTCOMES
    work = {k: v for k, v in replayed.items() if k in pins}
    assert len(work) == 12
    violations = _outcome_violations(work, pins)
    assert not violations, "\n  ".join(violations)
    # The causes, not only the states (red team, 2026-10-13): every no-path walk
    # names the seq-27 reasons from seq-21 on and the generic sentence on seq-20,
    # and every NEEDS_INPUT walk blocks on exactly the fact its allowlist row names.
    for label, (state, _candidates) in pins.items():
        actual = work[label]
        if state == "NO_SUPPORTED_PATH":
            expected_codes = (
                ["OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_PURPOSES"]
                if sequence == 20
                else list(_EXPECTED_REASONS_ON_SEQ27[label][0])
            )
            assert actual["no_path_reason_codes"] == expected_codes, (sequence, label)
        if state == "NEEDS_INPUT":
            rows = WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[sequence][label]
            assert actual["missing_facts"] == [row.fact for row in rows], (sequence, label)


def test_the_pr13_global_filter_walks_carry_the_answer_they_are_named_for(
    walks: dict[str, dict[str, Any]],
) -> None:
    """PR-13: the facts a walk's name promises are read from the committed fixture
    (the label never decides): the nationality, the overstay days, the birth date of a
    minor, the guardian answer and the criminal-record gate item."""

    assert set(_PR13_GLOBAL_FILTER_ROWS) <= set(walks)
    facts = {label: walks[label]["overrides"] for label in _PR13_GLOBAL_FILTER_ROWS}
    assert facts["offshore/work/nationality_id"]["person.nationalities"]["value"] == ["ID"]
    assert facts["offshore/work/nationality_calling_visa"]["person.nationalities"]["value"] == [
        "AF"
    ]
    for label, days in (
        ("onshore/work/overstay_30", 30),
        ("onshore/work/overstay_61", 61),
        ("onshore/work/sponsor_government/trade_office_only/overstay_61", 61),
    ):
        assert facts[label]["immigration.overstay_days"] == {"status": "KNOWN", "value": days}
    for label in ("offshore/work/minor", "offshore/work/minor/guardian_no"):
        assert facts[label]["person.birth_date"]["value"] == "2012-11-11", label
    assert facts["offshore/work/minor"]["person.guardian_consent"]["value"] is True
    assert facts["offshore/work/minor/guardian_no"]["person.guardian_consent"]["value"] is False
    assert walks["offshore/work/disclosed_criminal"]["disclosed_review_flags"] == [
        "CRIMINAL_RECORD"
    ]
    assert walks["offshore/other/paid/medical"]["disclosed_review_flags"] == ["ACTIVITY_BOUNDARY"]


@pytest.mark.parametrize(
    "sequence",
    [
        sequence
        for sequence in sorted(EXPECTED_OUTCOME_BY_SEQUENCE)
        if (PACKS_DIR / f"rulepack-prod-{sequence:03d}.source.json").is_file()
    ],
)
def test_the_pr13_global_filter_walks_replay_to_their_pins_on_every_pinned_sequence(
    walks: dict[str, dict[str, Any]], sequence: int
) -> None:
    """PR-13: the nine walks are replayed on each pinned sequence's own source pack
    (seq-20..29) and graded on state, candidates, no-path reasons and review reasons
    together, so a global filter that changes its cause, or stops naming one, on any
    sequence goes red. `OVERSTAY_EXCEEDS_60_DAYS` is pinned on both walks past 60 days."""

    path = PACKS_DIR / f"rulepack-prod-{sequence:03d}.source.json"
    replayed = _outcomes_on(walks, _pack_from_source(path))
    rows = _pr13_rows(sequence)
    assert len(rows) == 9
    for label, (state, candidates, no_path, review) in rows.items():
        actual = replayed[label]
        assert actual["state"] == state, (sequence, label)
        assert tuple(actual["candidates"]) == candidates, (sequence, label)
        assert tuple(actual["no_path_reason_codes"]) == no_path, (sequence, label)
        assert tuple(actual["review_reason_codes"]) == review, (sequence, label)
    if sequence >= 23:
        for label in (
            "onshore/work/overstay_61",
            "onshore/work/sponsor_government/trade_office_only/overstay_61",
        ):
            assert "OVERSTAY_EXCEEDS_60_DAYS" in replayed[label]["no_path_reason_codes"], label
        assert (
            "OVERSTAY_EXCEEDS_60_DAYS"
            not in replayed["onshore/work/overstay_30"]["no_path_reason_codes"]
        )


def test_the_t06_boundary_walks_sit_on_the_bound_they_are_named_for(
    walks: dict[str, dict[str, Any]],
) -> None:
    """T06: every boundary walk carries the exact stay and nationality of its
    name, and the `MULTIPLE` walks carry the entry pattern (the fixtures hold the
    wire facts, so the bound is read from the corpus, never from the label)."""

    assert set(_T06_BOUNDS) <= set(walks)
    for label, (stay, nationalities) in _T06_BOUNDS.items():
        facts = walks[label]["overrides"]
        assert facts["intent.stay_days"] == {"status": "KNOWN", "value": stay}, label
        assert facts["person.nationalities"]["value"] == list(nationalities), label
    for label in walks:
        if label.endswith("/multiple") and label in _T06_VISIT_OUTCOMES:
            assert walks[label]["overrides"]["intent.entry_pattern"]["value"] == "MULTIPLE", label
    assert (
        walks["offshore/other/transit/multiple"]["overrides"]["intent.entry_pattern"]["value"]
        == "MULTIPLE"
    )


@pytest.mark.parametrize(
    "sequence",
    [
        sequence
        for sequence in sorted(EXPECTED_OUTCOME_BY_SEQUENCE)
        if (PACKS_DIR / f"rulepack-prod-{sequence:03d}.source.json").is_file()
    ],
)
def test_the_t06_visit_walks_replay_to_their_pins_on_every_pinned_sequence(
    walks: dict[str, dict[str, Any]], sequence: int
) -> None:
    """T06: the 27 visit walks are replayed on each pinned sequence's own source
    pack (seq-20..29), never trusted from the signed sequence's table alone, and
    every no-path walk must name its measured cause on EVERY sequence: seq-20..27
    share the seq-27 table (measured, not assumed), seq-28..29 their own, and the
    stay-361 explorer on seq-20 names the two E28A capital causes."""

    path = PACKS_DIR / f"rulepack-prod-{sequence:03d}.source.json"
    replayed = _outcomes_on(walks, _pack_from_source(path))
    pins = _t06_visit_outcomes(sequence)
    visit = {k: v for k, v in replayed.items() if k in pins}
    assert len(visit) == 27
    violations = _outcome_violations(visit, pins)
    assert not violations, "\n  ".join(violations)
    reasons = EXPECTED_REASONS_BY_SEQUENCE[28 if sequence >= 28 else 27]
    for label, (state, _candidates) in pins.items():
        if state == "NO_SUPPORTED_PATH":
            expected = (
                list(_T06_EXPLORER_361_SEQ20_REASONS)
                if sequence == 20 and label == _T06_EXPLORER_361
                else list(reasons[label][0])
            )
            assert visit[label]["no_path_reason_codes"] == expected, (sequence, label)
        if state == "SUPPORTED_CANDIDATES":
            assert not visit[label]["no_path_reason_codes"], (sequence, label)


#: The three dead ends are NAMED, not just empty: the visitor copy keys off
#: this code, so a rule that swapped it for another would pass the
#: (state, candidates) pins above unnoticed. The hf.*.retirement-income-
#: below-minimum rules first appear in seq-23; seq-20..22 still end these walks
#: on the generic sentence (seq-21's own census pins that).
_PR11_INCOME_DEAD_ENDS = (
    "offshore/retirement/bank_deposit/age64/income_2999",
    "offshore/retirement/family_sponsor/age64/income_2999",
    "offshore/retirement/passive_income/age64/income_2999",
)


@pytest.mark.parametrize(
    "sequence",
    [
        sequence
        for sequence in sorted(EXPECTED_OUTCOME_BY_SEQUENCE)
        if sequence >= 23 and (PACKS_DIR / f"rulepack-prod-{sequence:03d}.source.json").is_file()
    ],
)
def test_retirement_income_dead_ends_name_their_cause_on_every_sequence_that_has_the_rule(
    walks: dict[str, dict[str, Any]], sequence: int
) -> None:
    path = PACKS_DIR / f"rulepack-prod-{sequence:03d}.source.json"
    replayed = _outcomes_on(walks, _pack_from_source(path))
    dead_ends = sorted(
        label
        for label in _PR11_RETIREMENT_OUTCOMES
        if _PR11_RETIREMENT_OUTCOMES[label][0] == "NO_SUPPORTED_PATH"
    )
    assert dead_ends == sorted(_PR11_INCOME_DEAD_ENDS)
    for label in dead_ends:
        assert "RETIREMENT_INCOME_BELOW_THRESHOLD" in replayed[label]["no_path_reason_codes"], label
    for label, (state, _) in _PR11_RETIREMENT_OUTCOMES.items():
        if state == "SUPPORTED_CANDIDATES":
            codes = replayed[label]["no_path_reason_codes"]
            assert "RETIREMENT_INCOME_BELOW_THRESHOLD" not in codes, label


def test_walk_state_census_is_the_pinned_census_of_the_signed_sequence(
    outcomes: dict[str, dict[str, Any]],
) -> None:
    """The headline number of the decisiveness wave. Every PR that changes it
    updates this literal and says which walks moved, in its own body.

    36/0/7 on seq-19; 21/0/22 once the signed seq-20 bundle's stay-day
    widening landed; 11/10/22 with PR-2's reorder on top; 0/10/51 over a
    43 → 61 corpus with PR-3's interview; 2/10/55 over a 61 → 67 corpus with
    PR-5's age dimension on top; 2/14/62 over a 67 → 78 corpus with PR-D3
    (module docstring); 2/15/59 over a 78 → 76 corpus with D4a. PR-D4d adds 6
    new walks, all SUPPORTED_CANDIDATES on the pack signed TODAY
    (rulepack-prod-020 — none of them exercise a rule that reads
    `sponsor.type` yet; that is seq-21, unsigned): 2/15/59 -> 2/15/65 over a
    76 -> 82 corpus. No existing walk's STATE moves — the four `other`-tile
    walks whose wire `sponsor.type` changes bytes (see the corpus-count
    test above) keep their pinned (state, candidates) exactly, which is
    what `test_every_walk_ends_in_its_pinned_outcome` proves.

    PR-D4c-2 (THIS PR) adds 2, both SUPPORTED_CANDIDATES [C2] on the pack
    signed today (no seq-22 rule reads `investment.investment_amount_usd`
    yet — the activation dependency stated in this PR's body): the explicit
    USD answer and the explicit "I can't say yet" answer, both decided by
    `family.sponsor_confirmed == true` alone, unaffected: 2/15/65 -> 2/15/67
    over an 82 -> 84 corpus. No existing walk's STATE moves here either —
    the three `offshore/invest/merit`/`family`/`undecided` walks whose wire
    `investment.investment_capital_idr` changes bytes (see the corpus-count
    test above) keep their pinned (state, candidates) exactly. D4a (owner
    ruling SHWEB-20260911) had two parts:

    1. The sponsor-status fix: one walk's STATE moves —
       `offshore/other/no_paid_activity` was SUPPORTED_CANDIDATES [C6]
       because `other_purpose = "transit"` was mapped to the OTHER purpose;
       it now correctly maps to TRANSIT (`el.a1.tourism`/`el.d1-*`), and
       this synthetic identity clears neither rule's other conditions
       (nationality for A1, MULTIPLE entry for D1), so it becomes
       NO_SUPPORTED_PATH — an honest answer, not a defect (see
       EXPECTED_OUTCOME's own comment on this walk). Eight more SUPPORTED_
       CANDIDATES walks gain an extra named product (E31B/E31H/E31J —
       `family_sponsor_status_code` is now a real FACT) but keep their
       STATE. Over the unchanged 78-walk corpus this alone would move
       2/14/62 → 2/15/61.
    2. The STEPCHILD/E31D hold removal: no pack requirement for the
       sponsor's own permit exists for E31D (fresh grader review), so
       `generate-walk-corpus.ts`'s two `sponsor_permit_no`/
       `sponsor_permit_unsure` walks — both SUPPORTED_CANDIDATES
       [C1, E31D] — are retired along with the question and hold they
       exercised. Corpus 78 → 76, SUPPORTED_CANDIDATES 61 → 59.

    D4a net over both parts: 2/14/62 → 2/15/59. PR-D4d adds 6: 2/15/59 →
    2/15/65. PR-D4c-2 adds 2: 2/15/65 → 2/15/67.

    W-VO-E (THIS PR) adds 10 walks over an 84 → 94 corpus: 9 of them
    SUPPORTED_CANDIDATES (2/15/67 → 2/15/76) and one — the minor walk —
    HUMAN_REVIEW_REQUIRED, the FIRST review-ending walk this census has ever
    pinned. Its cause is named and asserted below: `MINOR_GUARDIAN_PRIVACY_
    REVIEW`, raised by `_apply_minor_privacy_hold` on `derived.is_minor`
    alone. No existing walk moves state OR bytes.

    W-VO-Q (THIS PR) adds 17 walks over a 94 -> 111 corpus. On signed
    seq-20 (1/2/15/76 -> 1/2/16/92) sixteen answer — seq-20 reads none of
    the ten qualification facts — and the seventeenth, the business explorer
    who converts onshore with no investor route, ends NO_SUPPORTED_PATH on
    ``D12_NOT_CONVERTIBLE``. No existing walk moves state. On signed seq-21
    the census is 1/1/16/93: ``offshore/other/paid/sponsor_unsure`` is
    answered by E33B (see ``_SEQ21_OUTCOME_CHANGES``). The literal is kept
    per signed sequence, so the PR that lands the seq-21 bundle moves no pin
    here.

    E23V-DEFECT (mission seq-22) adds 1 walk over a 111 -> 112 corpus:
    ``offshore/work/sponsor_government/trade_office_only/employer_no``. On
    BOTH signed seq-20 and the seq-21 candidate it ends NO_SUPPORTED_PATH
    (16 -> 17), with two different reason codes (see the walk's own
    ``EXPECTED_OUTCOME`` comment) — the (state, candidates) pin does not
    move, so it needs no ``_SEQ21_OUTCOME_CHANGES`` row. No existing walk
    moves.

    THE SEQ-22 FOLD (a previous PR) added no walk — the corpus stayed 112 —
    and cured the defect the walk above is named for:
    ``fold_pack_seq22.py`` scopes ``hf.employment-without-indonesian-
    sponsor`` to ``("E23", "E33B")`` only, so the employer_no walk's pin
    finally MOVED, against the seq-22 candidate (the highest candidate
    source above signed seq-20 today — seq-21 was signed but stopped before
    activation and never entered this repo): SUPPORTED_CANDIDATES [E23V],
    1/1/17/93 -> 1/1/16/94 over the same 112-walk corpus. No other walk
    moved then.

    D23 "OPTION B-STUDIO" (THIS PR, 2026-09-16) redesigns DEFECT 3: the
    HARD_FILTER/EXCLUDE seq-21 added and the first seq-22 fold deleted comes
    back as ``review.e33.below-threshold-studio``, a REQUIRE_REVIEW on the
    SAME two thresholds (see ``fold_pack_seq22.py``'s DEFECT 3 and
    ``_SEQ22_OUTCOME_CHANGES``). The two walks that used to prove the
    deletion cost nothing — ``offshore/invest/{property,bank_deposit}/
    below_threshold`` — now hold on ``SECOND_HOME_BELOW_THRESHOLD_STUDIO``
    instead of answering ``NO_SUPPORTED_PATH``: 1/1/16/94 -> 3/1/14/94 over
    the same 112-walk corpus. No other walk moves; SUPPORTED_CANDIDATES is
    unaffected because neither walk ever named a candidate."""

    census = dict(Counter(outcome["state"] for outcome in outcomes.values()))
    # A4 (mission VISA-ORACLE-DW-20260919) adds three ENGINE-side
    # SUPPORTED_CANDIDATES walks (all three A4 fixtures answer C1 with an
    # unheld engine verdict — the hold on `disclosed_criminal` is a
    # FUNNEL-only adapter effect, never an engine one), +3 to every
    # sequence's SUPPORTED_CANDIDATES row alike, since none of the three
    # new `_EXPECTED_OUTCOME_ON_SEQ20` rows is overridden by
    # `_SEQ21_OUTCOME_CHANGES` / `_SEQ22_OUTCOME_CHANGES`. No other row
    # moves on any sequence.
    # Slice A7-B, 2026-09-21 (OD-4b re-ruled): `offshore/family/PARENT/
    # spNat=IT/minor` moved HUMAN_REVIEW_REQUIRED -> NEEDS_INPUT on every
    # sequence uniformly (the fact is contract/adapter-layer, not rule-pack
    # sequence — see `EXPECTED_DEAD_END_FACT_CENSUS_BY_SEQUENCE`'s own
    # comment): -1 HUMAN_REVIEW_REQUIRED / +1 NEEDS_INPUT on each of 20/21/22.
    # Slice A7-M, 2026-09-22: `tree.ts` now asks the question. That same
    # walk does not override the answer, so it takes the FIRST option
    # (`"yes"`) and moves NEEDS_INPUT -> SUPPORTED_CANDIDATES (MEASURED on
    # the active signed sequence, never assumed): -1 NEEDS_INPUT / +1
    # SUPPORTED_CANDIDATES. The new sibling walk
    # (`offshore/family/PARENT/spNat=IT/minor/guardian=no`) answers `false`
    # and is what now exercises the earned hold: +1 HUMAN_REVIEW_REQUIRED.
    # Applied uniformly to 20/21/22 by the same contract/adapter-layer
    # reasoning A7-B used (this fact is not rule-pack-sequence-dependent);
    # only 22 is the active `_SIGNED_SEQUENCE` this test actually runs
    # against, and that row is the one re-measured directly.
    by_sequence = EXPECTED_STATE_CENSUS_BY_SEQUENCE
    assert census == EXPECTED_STATE_CENSUS == by_sequence[_SIGNED_SEQUENCE]
    assert census["NEEDS_INPUT"] == len(WALK_DEAD_END_ALLOWLIST)
    # NOT a claim about production, and no longer a claim the corpus cannot
    # check. This fixture evaluates every walk WITHOUT its flags, so what it
    # reports is the PACK's own verdict — the ENGINE half. The disclosure arm
    # of `apply_public_policy_adapters` is exercised by the `flagged_outcomes`
    # fixture instead, where the same walks produce 8 holds; the comment that
    # used to stand here said "a regression that adds a disclosure flag passes
    # it invisibly", and `test_the_flagged_census_is_the_funnel_the_applicant_
    # meets` is what stopped that being true.
    #
    # W-VO-E / Slice A7-B (2026-09-21, OD-4b re-ruled): the minor walk no
    # longer carries an unconditional hold — the hold is EARNED by a
    # declared no-guardian, not by minority alone. Slice A7-M, 2026-09-22:
    # `tree.ts` now asks the question, and the corpus's own
    # `offshore/family/PARENT/spNat=IT/minor/guardian=no` walk answers it
    # `false`, so `PRIVACY_HELD_WALKS` refills with exactly that label (see
    # its own module-level comment) — the hold is now earned by a REAL walk,
    # not only by a scratch copy. The scratch copy below stays as a second,
    # narrower proof: the same invariant on a hand-built no-guardian fact
    # set, independent of the corpus's own generator.
    held = {
        label for label, outcome in outcomes.items() if outcome["state"] == "HUMAN_REVIEW_REQUIRED"
    }
    assert held == PRIVACY_HELD_WALKS | STUDIO_HELD_WALKS
    walks = _load_walks()
    minor_walk = walks["offshore/family/PARENT/spNat=IT/minor"]
    minor_walk_no_guardian = copy.deepcopy(minor_walk["overrides"])
    minor_walk_no_guardian["person.guardian_consent"] = {"status": "KNOWN", "value": False}
    public = _public_decision(minor_walk_no_guardian, "offshore/family/PARENT/spNat=IT/minor")
    assert [reason.code for reason in public.review_reasons] == ["MINOR_GUARDIAN_PRIVACY_REVIEW"]
    # The Studio holds are named by CAUSE too: on seq-22 each of the two walks
    # is held on exactly the one Studio reason, never on a second one.
    for label in sorted(STUDIO_HELD_WALKS):
        studio = _public_decision(walks[label]["overrides"], label)
        assert [reason.code for reason in studio.review_reasons] == [STUDIO_REVIEW_REASON], label
    assert census["NO_SUPPORTED_PATH"] == by_sequence[_SIGNED_SEQUENCE]["NO_SUPPORTED_PATH"]


def test_dead_end_fact_census_matches_the_blocking_fact_table(
    outcomes: dict[str, dict[str, Any]],
) -> None:
    census = Counter(
        fact
        for outcome in outcomes.values()
        if outcome["state"] == "NEEDS_INPUT"
        for fact in outcome["missing_facts"]
    )
    assert dict(census) == EXPECTED_DEAD_END_FACT_CENSUS


def test_no_walk_renders_the_same_reason_code_twice(
    outcomes: dict[str, dict[str, Any]],
) -> None:
    """A NO_SUPPORTED_PATH sheet must not print one sentence twice.

    ``engine-adapter.ts`` maps ``no_path_reasons`` 1:1 and looks the copy up by
    CODE alone (``SUPPORT_REASON_COPY``), so two entries sharing a code are two
    identical paragraphs in front of a real person. This PR is what makes that
    reachable — before the reorder ZERO walks reached NO_SUPPORTED_PATH — so
    the guard ships with it.

    Measured 2026-09-07 on seq-20 BEFORE ``_merge_reasons_by_code``: six walks
    (the five ``offshore/retirement/*`` and ``onshore/retirement``) rendered
    ``['AGE_BELOW_55', 'AGE_BELOW_55']``, one entry for
    ``hf.e33e.age-below-55`` and one for ``hf.e33f.age-below-55``. Reverting
    that helper to ``_dedupe_reasons`` turns this test red on all six.

    Stated over EVERY walk and every reason list rather than over the six
    known ones: a new pack that gives two products one code anywhere is the
    same defect, and this catches it without being re-pinned.
    """

    violations = []
    for label, actual in sorted(outcomes.items()):
        for field in ("no_path_reason_codes", "review_reason_codes"):
            codes = list(actual.get(field, ()))
            repeated = sorted({code for code in codes if codes.count(code) > 1})
            if repeated:
                violations.append(f"{label}: {field} repeats {repeated} — rendered as {codes}")
    assert not violations, "a reason code is rendered more than once:\n  " + "\n  ".join(violations)


def test_the_retirement_walk_merges_age_below_55_keeping_both_rules_and_both_refs(
    walks: dict[str, dict[str, Any]],
) -> None:
    """The real-pack witness for the merge, on the walk it was measured on.

    ``offshore/retirement/property`` is excluded by TWO products for the same
    legal reason — E33E and E33F both say the applicant is under 55 — and
    before ``_collapse_reader_reasons`` the sheet carried the code twice.

    All three assertions matter, and the last two are the ones that forbid the
    WRONG fix. A naive dedupe on the code would satisfy the first and fail
    these: ``_dedupe_reasons`` uses ``setdefault``, so it would have kept
    ``hf.e33e``'s entry and silently dropped both ``hf.e33f`` and the source
    record only ``hf.e33f`` cites. Measured 2026-09-07 on
    ``rulepack-prod-020.signed.json``:

        [0] AGE_BELOW_55  ('hf.e33e.age-below-55',)  (9248b1d7,)
        [1] AGE_BELOW_55  ('hf.e33f.age-below-55',)  (6f5135f2, 9248b1d7)

    One ref set happens to be a subset of the other in THIS pair; nothing in
    the contract guarantees that for the next one, which is why the union is
    asserted as a union rather than as 'the longer entry wins'.
    """

    label = "offshore/retirement/property"
    decision = _public_decision(walks[label]["overrides"], label)
    assert decision.state.value == "NO_SUPPORTED_PATH"

    age_reasons = [reason for reason in decision.no_path_reasons if reason.code == "AGE_BELOW_55"]
    assert len(age_reasons) == 1, (
        f"AGE_BELOW_55 must render exactly once, got {len(age_reasons)} entries — "
        f"{[list(reason.rule_ids) for reason in age_reasons]}"
    )

    merged = age_reasons[0]
    assert set(merged.rule_ids) == {"hf.e33e.age-below-55", "hf.e33f.age-below-55"}, (
        "the merge dropped a rule id — both excluding rules must survive the collapse"
    )

    raw = _engine_decision(walks[label]["overrides"], label)
    every_ref = {
        ref
        for reason in raw.no_path_reasons
        if reason.code == "AGE_BELOW_55"
        for ref in reason.source_refs
    }
    assert len(every_ref) == 2, f"expected two distinct citations upstream, got {every_ref}"
    assert set(merged.source_refs) == every_ref, (
        "the merge dropped a citation — the union of every AGE_BELOW_55 source_ref "
        "the ENGINE produced must survive onto the single merged reason"
    )


def test_no_walk_dead_ends_outside_the_allowlist(outcomes: dict[str, dict[str, Any]]) -> None:
    violations = _dead_end_violations(outcomes)
    assert not violations, "walk-census invariant broken:\n  " + "\n  ".join(violations)


def test_allowlist_has_exactly_the_two_pr_d3_rows() -> None:
    """PR-3's deliverable — ``len(...) == 0`` — held for exactly one wave;
    PR-5 reopened it with 2 rows; THIS PR (PR-D3) CURES both of PR-5's rows
    (both retirement age64 walks now answer). A first pass opened it again
    with 5 new rows; owner ruling 2026-09-13 CLOSED 3 of them (the
    below-threshold twin-base pattern) rather than allowlist them — see
    `WALK_DEAD_END_ALLOWLIST`'s module-level comment. 2 rows remain, neither
    a re-hash of PR-5's shape.

    An equality against a named dict is still not a loosened count in
    the sense PR-3 warned about: it names every row explicitly, and any
    additional row — however well argued — still has to move this literal in
    the PR that adds it.

    W-VO-Q: named per signed sequence — the two rows on seq-20, and on seq-21
    only the retirement row, because the tree's new government-collaboration
    question cures the other (see `WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE`).
    E23V-DEFECT (mission seq-22): unchanged from seq-21 — the walk this fold
    cures answers instead of dead-ending, so it was never a row here to
    remove.

    Slice A7-B, 2026-09-21: a THIRD row joined all three sequences —
    `offshore/family/PARENT/spNat=IT/minor` on `person.guardian_consent`
    (`NO_QUESTION_IN_TREE`). Slice A7-M, 2026-09-22: `tree.ts` now asks the
    question, so that row is CURED the same way PR-D3 cured PR-5's two — the
    walk answers instead of dead-ending, and the count returns to the
    original two.

    PR-12 (2026-10-13): the two honest-non-answer work walks join every
    sequence and `offshore/work/payer_unsure` joins seq-20 only (it names E33B
    from seq-21) — `_PR12_UNSURE_PAYER_ROW` / `_PR12_UNSURE_SPONSOR_ROW`."""

    pr12 = {
        "offshore/work/no_government_collaboration/payer_unsure",
        "offshore/work/no_government_collaboration/sponsor_confirmed_unsure",
    }
    pr12 = pr12 | {"offshore/work/minor", "offshore/other/volunteer"}
    assert set(WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[20]) == pr12 | {
        "offshore/work/payer_unsure",
        "offshore/other/paid/sponsor_unsure",
        "offshore/retirement/undecided/age64/still_unsure",
    }
    assert set(WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[21]) == pr12 | {
        "offshore/retirement/undecided/age64/still_unsure",
    }
    assert set(WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[22]) == pr12 | {
        "offshore/retirement/undecided/age64/still_unsure",
    }
    assert WALK_DEAD_END_ALLOWLIST is WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[_SIGNED_SEQUENCE]
    assert len(WALK_DEAD_END_ALLOWLIST_BY_SEQUENCE[20]) == 7


def _unaskable_violations(
    walks: dict[str, dict[str, Any]],
    rows: dict[str, tuple[DeadEnd, ...]],
) -> list[str]:
    """Every allowlist row whose stated REASON is contradicted by the walk's
    own ``asked`` history — the claim checked, not taken on trust.

    Returns violations instead of asserting so the guilt test below can drive
    it with a fabricated row. That indirection is what keeps this machinery
    honest now that ``WALK_DEAD_END_ALLOWLIST`` is empty: iterating an empty
    table proves nothing, and a validator nobody exercises is a validator that
    has quietly stopped working by the time the next row needs it.
    """

    violations: list[str] = []
    for label, dead_ends in sorted(rows.items()):
        asked = set(walks[label]["asked"])
        for dead_end in dead_ends:
            if dead_end.why_unaskable == NO_QUESTION_IN_TREE:
                if dead_end.source_question is not None:
                    violations.append(
                        f"{label}: {dead_end.fact} claims no question emits it, "
                        f"yet names {dead_end.source_question!r}"
                    )
            elif dead_end.why_unaskable == QUESTION_NOT_IN_THIS_WALK:
                if dead_end.source_question in asked:
                    violations.append(
                        f"{label}: {dead_end.source_question!r} IS asked in this walk — "
                        f"{dead_end.fact} is no longer unaskable here"
                    )
            elif dead_end.why_unaskable == ANSWER_NEVER_CERTIFIED:
                if dead_end.source_question not in asked:
                    violations.append(
                        f"{label}: {dead_end.source_question!r} is not asked in this walk, "
                        "so the mapper never gets an answer to refuse"
                    )
            else:
                violations.append(f"{label}: unknown reason {dead_end.why_unaskable!r}")
    return violations


def test_every_allowlisted_dead_end_is_genuinely_unaskable_in_its_own_walk(
    walks: dict[str, dict[str, Any]],
) -> None:
    """The allowlist's REASON, checked against the walk's own history."""

    violations = _unaskable_violations(walks, WALK_DEAD_END_ALLOWLIST)
    assert not violations, "an allowlist row's reason is false:\n  " + "\n  ".join(violations)


def test_guilt_a_row_whose_question_this_walk_now_asks_is_caught(
    walks: dict[str, dict[str, Any]],
) -> None:
    """GUILT, and PR-3's own cure is the witness.

    Re-anchored: this test used to be the assertion loop above, and that loop
    is vacuous now that the allowlist is empty. What it claimed — "the moment
    the invest branch starts asking ``family_sponsor_confirmed``, that row's
    ``QUESTION_NOT_IN_THIS_WALK`` reason is false" — is exactly what happened,
    so it is restated here as a fabricated row over the REAL corpus rather
    than deleted with the row it graded.

    Both branches of the reason vocabulary are driven, in the two directions
    this PR moved: ``offshore/invest/pt_pma`` now DOES ask
    ``family_sponsor_confirmed`` (so a ``QUESTION_NOT_IN_THIS_WALK`` claim is
    a lie), and ``offshore/tourism`` does NOT ask it (so an
    ``ANSWER_NEVER_CERTIFIED`` claim, which asserts the mapper refused an
    answer it was given, is equally a lie).
    """

    asks_it = "offshore/invest/pt_pma"
    assert "family_sponsor_confirmed" in walks[asks_it]["asked"], (
        "the cure this test is anchored on is gone — re-anchor it onto a walk "
        "that DOES ask the question"
    )
    stale_row = DeadEnd(
        "family.sponsor_confirmed", "family_sponsor_confirmed", QUESTION_NOT_IN_THIS_WALK
    )
    violations = _unaskable_violations(walks, {asks_it: (stale_row,)})
    assert violations and "IS asked in this walk" in violations[0]

    never_asks_it = "offshore/tourism"
    assert "family_sponsor_confirmed" not in walks[never_asks_it]["asked"]
    fabricated_row = DeadEnd(
        "family.sponsor_confirmed", "family_sponsor_confirmed", ANSWER_NEVER_CERTIFIED
    )
    assert _unaskable_violations(walks, {never_asks_it: (fabricated_row,)})

    # A row that names a source question while claiming NO question emits the
    # fact contradicts itself, and a typo in the reason string must not pass
    # silently either.
    assert _unaskable_violations(
        walks,
        {
            asks_it: (
                DeadEnd(
                    "family.sponsor_confirmed", "family_sponsor_confirmed", NO_QUESTION_IN_TREE
                ),
            )
        },
    )
    assert _unaskable_violations(walks, {asks_it: (DeadEnd("x", None, "typo"),)})


def test_guilt_withdrawing_the_newly_asked_fact_restores_the_dead_end(
    walks: dict[str, dict[str, Any]],
) -> None:
    """GUILT, on the real engine, and the direct witness that PR-3's cure is
    the QUESTION and not a pack edit or a corpus artefact.

    Re-anchored a third time. Seq-19's anchor (``onshore/tourism``) answers on
    seq-20; seq-20's (``onshore/business``) ends NO_SUPPORTED_PATH under PR-2;
    and PR-2's shape — hand ``offshore/invest/pt_pma`` its blocking fact and
    watch the block MOVE to ``process.wants_onshore_conversion`` rather than
    lift — cannot be reproduced here either, because this PR asks BOTH facts:
    there is nothing left for the block to move onto. So the mutation is
    inverted. Instead of supplying the fact, WITHDRAW it, and the walk falls
    straight back into the dead end this PR cured.

    Measured 2026-09-07 on ``rulepack-prod-020.signed.json``:

    - ``family.sponsor_confirmed`` UNKNOWN → NEEDS_INPUT on exactly
      ``['family.sponsor_confirmed']`` — byte for byte the pre-PR row.
    - the same fact KNOWN ``false`` → NO_SUPPORTED_PATH, an ANSWER. Denying
      C2's sponsor premise is decisive now precisely because
      ``wants_onshore_conversion`` is answered too, so D12 has no missing fact
      left to bid with.

    With the allowlist empty, the first mutation is graded against ``{}`` —
    the permanent form of the invariant, with no excuse available.

    Re-anchored a fourth time, by W-VO-Q, onto ``offshore/invest/pt_pma/
    no_route``, because on signed seq-21 the old anchor's premise is false:
    the default ``offshore/invest/pt_pma`` walk now answers the seq-21 route
    questions with their first option ("yes"), so ``el.e28b/d/f.*`` name
    E28B/E28D/E28F without reading ``family.sponsor_confirmed`` at all —
    withdrawing the sponsor answer leaves an answer standing, not a dead end
    (measured: SUPPORTED_CANDIDATES [E28B, E28D, E28F] withdrawn or denied).
    ``no_route`` is the same investor who answers "no" to every route, so the
    route rules are decided FALSE and C2's sponsor premise is again the only
    thing between the walk and a dead end. Measured on seq-20 AND seq-21: the
    withdrawn fact gives NEEDS_INPUT on exactly ``['family.sponsor_confirmed']``,
    the denied fact NO_SUPPORTED_PATH — the shapes above, on both packs.

    Re-anchored a fifth time, by seq-32, onto ``offshore/other/other``: seq-32's
    "C2 without a sponsor" removes C2's sponsor premise, so withdrawing
    ``family.sponsor_confirmed`` from ``offshore/invest/pt_pma/no_route`` leaves
    SUPPORTED_CANDIDATES [C2] (measured on signed seq-32) — an answer standing, not a
    dead end.  C6 still rests on the sponsor premise: on seq-32 the withdrawn fact
    gives NEEDS_INPUT on exactly ``['family.sponsor_confirmed']`` and the denied fact
    NO_SUPPORTED_PATH, the shapes above."""

    label = "offshore/other/other"
    assert "family_sponsor_confirmed" in walks[label]["asked"], (
        "this walk no longer asks the fact the test withdraws — re-anchor"
    )

    withdrawn = dict(walks[label]["overrides"])
    withdrawn["family.sponsor_confirmed"] = {"status": "UNKNOWN", "reason": "NOT_ASKED"}
    actual = _evaluate(withdrawn, label, as_of=_AS_OF)["actual"]
    assert actual["state"] == "NEEDS_INPUT", (
        "withdrawing the fact no longer dead-ends this walk — the cure is no "
        "longer attributable to the question and this test proves nothing"
    )
    assert actual["missing_facts"] == ["family.sponsor_confirmed"]
    assert _dead_end_violations({label: actual}, allowlist=_scoped_allowlist(label))

    denied = dict(walks[label]["overrides"])
    denied["family.sponsor_confirmed"] = {"status": "KNOWN", "value": False}
    denied_actual = _evaluate(denied, label, as_of=_AS_OF)["actual"]
    assert denied_actual["state"] == "NO_SUPPORTED_PATH"
    assert not _dead_end_violations({label: denied_actual}, allowlist=_scoped_allowlist(label))


def test_guilt_a_walk_that_loses_its_answer_is_caught(
    walks: dict[str, dict[str, Any]],
) -> None:
    """GUILT: ``offshore/work`` is one of the 55 walks that DO answer (E23).
    Take its ``work.indonesian_work_sponsor_confirmed`` away and the outcome
    pin must fire.

    Measured 2026-09-07 on seq-20 with PR-2's reorder, and RE-MEASURED under
    this PR's corpus — ``work_role`` left the walk, so its fixture changed —
    with the same result. The mutated walk
    lands on NO_SUPPORTED_PATH, not NEEDS_INPUT — E23 is the only product whose
    ELIGIBILITY rules cover EMPLOYMENT, and denying its sponsor gate leaves
    nothing that could ever cover the purpose. Without the reorder this same
    mutation produced a dead end, which is why the seq-20 version of this test
    also asserted ``_dead_end_violations``. It no longer can: a
    NO_SUPPORTED_PATH walk is an ANSWER, and the invariant deliberately says
    nothing about it. That second assertion is therefore not dropped but
    REPLACED by the two things this mutation actually witnesses — the exact
    state and the invariant's silence — rather than kept as an assertion that
    only passed because it was graded against the whole table (the PR-0 gate's
    vacuity finding).

    Re-anchored by W-VO-Q onto ``offshore/work/no_government_collaboration``,
    because on signed seq-21 "E23 is the only product whose ELIGIBILITY rules
    cover EMPLOYMENT" is false: E23U, E23V, E33A and E33B cover it too, and
    ``offshore/work`` (sponsor NONE) now answers the government-collaboration
    question "yes", so denying E23's sponsor leaves SUPPORTED_CANDIDATES [E33B]
    — the applicant keeps an answer, exactly as the pack intends. The new
    anchor is the same NONE-sponsored worker answering "no" to that question,
    which is the premise the old sentence stated; measured on seq-20 AND
    seq-21, denying the sponsor lands it on NO_SUPPORTED_PATH with no
    candidate."""

    label = "offshore/work/no_government_collaboration"
    assert walks[label]["overrides"]["sponsor.government_collaboration"] == {
        "status": "KNOWN",
        "value": False,
    }, "the anchor no longer answers the collaboration question 'no' — re-anchor"
    mutated = dict(walks[label]["overrides"])
    mutated["work.indonesian_work_sponsor_confirmed"] = {"status": "KNOWN", "value": False}
    actual = _evaluate(mutated, label, as_of=_AS_OF)["actual"]

    assert actual["state"] == "NO_SUPPORTED_PATH"
    assert actual["candidates"] == []
    assert _outcome_violations({label: actual}, expected=_scoped_expectation(label))
    # ...and the invariant stays SILENT, because losing an answer this way is
    # not a dead end. Scoped, so the silence is about this walk only.
    assert not _dead_end_violations({label: actual}, allowlist=_scoped_allowlist(label))


def test_guilt_a_dead_end_on_an_unlisted_fact_is_caught() -> None:
    """GUILT: a NEEDS_INPUT on a fact nobody allowlisted — the shape a new
    signed rule with ``on_unknown: NEEDS_INPUT`` on an unaskable fact would
    produce — is a violation, and stays one when the allowlist is EMPTY, which
    is no longer a hypothetical: it is the live table this PR ships."""

    # `offshore/work` is one of the 55 ANSWERING walks, so it carries no
    # allowlist row — which is exactly the branch under test here.
    fabricated = {
        "offshore/work": {
            "state": "NEEDS_INPUT",
            "candidates": [],
            "missing_facts": ["work.employer_is_indonesian_entity"],
        }
    }
    assert _dead_end_violations(fabricated, allowlist=_scoped_allowlist("offshore/work"))
    assert _dead_end_violations(
        {"offshore/work": {"state": "NEEDS_INPUT", "candidates": [], "missing_facts": []}},
        allowlist={},
    )


def test_guilt_an_allowlisted_walk_that_blocks_on_a_DIFFERENT_fact_is_caught() -> None:
    """GUILT for ``_dead_end_violations``' ``elif missing != allowed`` branch —
    the one that compares FACTS instead of counting states.

    Independent review 2026-09-06 (codex, MEDIUM) measured the hole this
    fills: with ``WALK_DEAD_END_ALLOWLIST`` empty, that branch is unreachable
    from the live table, so deleting it left all 14 tests in this file green.
    An empty allowlist cannot exercise a rule about what a row PERMITS, so the
    row is fabricated — but the rule is the load-bearing one: it is what stops
    a "cure" that merely moves the block from reading as a no-op.

    Both directions, because the equality has to bite both ways: a walk
    blocking on a fact its row does not name is a violation, and the same walk
    blocking on exactly the named fact is not.
    """

    label = "offshore/invest/pt_pma"
    row = DeadEnd("family.sponsor_confirmed", "family_sponsor_confirmed", QUESTION_NOT_IN_THIS_WALK)
    allowlist = {label: (row,)}

    moved = {
        label: {
            "state": "NEEDS_INPUT",
            "candidates": [],
            "missing_facts": ["process.wants_onshore_conversion"],
        }
    }
    violations = _dead_end_violations(moved, allowlist=allowlist)
    assert violations and "allowlist says" in violations[0]
    assert len(violations) == 1, f"only the moved block may be reported here: {violations}"

    unmoved = {
        label: {
            "state": "NEEDS_INPUT",
            "candidates": [],
            "missing_facts": ["family.sponsor_confirmed"],
        }
    }
    assert not _dead_end_violations(unmoved, allowlist=allowlist)


def test_guilt_a_stale_allowlist_row_is_caught() -> None:
    """GUILT: the cure lands, the walk answers, and the allowlist row stays —
    the way an allowlist normally outlives its defect. Must be red.

    Re-anchored onto a FABRICATED row, and it had to be: this test was graded
    against the live ``offshore/invest/pt_pma`` row, and PR-3 deleted that row
    by curing the walk — which is precisely the transition the previous
    docstring said would turn it red. There is no live row left to anchor on
    (``WALK_DEAD_END_ALLOWLIST`` is empty and the test above pins that), so
    the choice is a fabricated row or no coverage at all for the branch of
    ``_dead_end_violations`` that reports a row outliving its defect. The
    branch is what a FUTURE row will depend on, so it keeps its test.

    The anchor is still the real cure: the state and candidate list fed in are
    the ones ``offshore/invest/pt_pma`` actually reaches now (pinned in
    ``EXPECTED_OUTCOME``), so if that walk ever stops answering C2 this test's
    premise is visibly stale rather than quietly fictional.

    W-VO-Q moved the anchor to ``offshore/invest/pt_pma/no_route``: on signed
    seq-21 the default ``pt_pma`` walk also names E28B/E28D/F off the route
    questions it now answers "yes", so its pinned outcome is no longer the
    bare C2 this row is built on. ``no_route`` answers every route "no" and
    pins SUPPORTED_CANDIDATES [C2] on both sequences."""

    label = "offshore/invest/pt_pma/no_route"
    assert EXPECTED_OUTCOME[label] == ("SUPPORTED_CANDIDATES", ("C2",)), (
        "the cured outcome this fabricated row is built on moved — re-anchor"
    )
    stale_row = DeadEnd(
        "family.sponsor_confirmed", "family_sponsor_confirmed", QUESTION_NOT_IN_THIS_WALK
    )
    cured = {
        label: {
            "state": "SUPPORTED_CANDIDATES",
            "candidates": ["C2"],
            "missing_facts": [],
        }
    }
    violations = _dead_end_violations(cured, allowlist={label: (stale_row,)})
    assert violations and "stale allowlist row" in violations[0]
    assert len(violations) == 1, f"only the stale row may be reported here: {violations}"


def test_d4a_e31e_minor_named_at_engine_level_privacy_held_at_public_level(
    walks: dict[str, dict[str, Any]],
) -> None:
    """D4a (owner ruling SHWEB-20260911) proof for E31E specifically.

    No corpus walk exercised a minor identity when this test was written, and
    the ad-hoc override below is how it proved the point; W-VO-E later added
    `offshore/family/PARENT/spNat=IT/minor`, a real walk on the same facts,
    which is why this test now has a corpus sibling rather than being the only
    witness. Every OTHER family/diaspora
    walk still uses the corpus's default 25-year-old birth date, so
    `el.e31e-child-itas-support`'s `derived.age_years < 18` gate fails
    regardless of this PR's fix. This test overrides ONLY `person.birth_date`
    on the real `offshore/family/PARENT/spNat=IT` walk — relation PARENT,
    foreign sponsor, `family.sponsor_status_code` already KNOWN via this PR's
    `mapFamilySponsorStatus` fix, `person.marital_status` already SINGLE —
    every OTHER E31E condition already holds in that walk's own answers.

    Proves both halves the brief required in one measurement:
      * ENGINE level: E31E is now NAMED (this fix's entire point).
      * PUBLIC level: `evaluate_path._apply_minor_privacy_hold` still empties
        candidates and forces HUMAN_REVIEW_REQUIRED for a minor who declares
        no guardian — the privacy protection is not lost, only NARROWED and
        EARNED (Slice A7-B, OD-4b re-ruled 2026-09-21): it no longer fires
        on `derived.is_minor` alone, so this test overrides
        `person.guardian_consent` to `false` to keep exercising the held
        branch (the UNKNOWN default now asks the question instead — see
        `TestGuardianConsentArms` in test_evaluate_endpoint.py for that arm).
    """
    overrides = copy.deepcopy(walks["offshore/family/PARENT/spNat=IT"]["overrides"])
    overrides["person.birth_date"] = {"status": "KNOWN", "value": "2015-01-01"}
    overrides["person.guardian_consent"] = {"status": "KNOWN", "value": False}

    engine = _engine_decision(overrides, "adhoc/d4a-e31e-minor")
    assert engine.state is DecisionState.SUPPORTED_CANDIDATES
    assert "E31E" in [c.product_code for c in engine.candidates]

    public = _public_decision(overrides, "adhoc/d4a-e31e-minor")
    assert public.state is DecisionState.HUMAN_REVIEW_REQUIRED
    assert public.candidates == ()
    assert [r.code for r in public.review_reasons] == ["MINOR_GUARDIAN_PRIVACY_REVIEW"]


def test_d4a_transit_purpose_positively_reaches_d1(
    walks: dict[str, dict[str, Any]],
) -> None:
    """D4a: `EXPECTED_OUTCOME["offshore/other/no_paid_activity"]` proves the
    ROUTE changed (`other_purpose = "transit"` now maps to TRANSIT, not
    OTHER) but, on that walk's own answers (SINGLE entry, non-ASEAN
    nationality), the result is an honest NO_SUPPORTED_PATH — neither
    `el.a1.tourism` nor `el.d1-multi-entry-support` fires for THIS identity.

    This proves the route is positively reachable, not merely re-labelled:
    overriding only `intent.entry_pattern` to MULTIPLE — D1's own gate,
    `el.d1-multi-entry-support`, needs nothing else this walk doesn't already
    have (TRANSIT purpose, 121 stay days, under the 180-day cap) — is enough
    for D1 to answer SUPPORTED.
    """
    overrides = copy.deepcopy(walks["offshore/other/no_paid_activity"]["overrides"])
    overrides["intent.entry_pattern"] = {"status": "KNOWN", "value": "MULTIPLE"}

    engine = _engine_decision(overrides, "adhoc/d4a-transit-positive")
    assert engine.state is DecisionState.SUPPORTED_CANDIDATES
    assert "D1" in [c.product_code for c in engine.candidates]


# ---------------------------------------------------------------------------
# The disclosure-flag layer (W-VO-H schema half, 2026-09-13)
#
# Until this section landed, every walk was evaluated with
# `disclosed_review_flags = ()` and the census reported 0 HUMAN_REVIEW_REQUIRED
# over a funnel that produces 8 of them. That is cicatrix #2 in its exact
# shape: a green census standing in front of a layer nobody measured.
# ---------------------------------------------------------------------------


def test_the_corpus_carries_the_disclosure_flag_layer(
    walks: dict[str, dict[str, Any]],
) -> None:
    """Every fixture's flags match the pinned table, in both directions.

    The first assertion is the one that makes the omit-when-empty encoding
    safe: if the generator ever stops emitting the field, EVERY walk reads as
    unflagged and the table's 8 rows all go red at once — a loud failure, not
    a census that silently returns to measuring half a request.
    """

    carrying = {label for label, spec in walks.items() if _walk_flags(spec)}
    assert carrying, (
        "no fixture carries `disclosed_review_flags` at all — the generator "
        "stopped emitting the layer; regenerate with "
        "`npm run visa-oracle:walk-corpus -w apps/mouth`"
    )
    assert _flag_table_violations(walks) == []
    assert carrying == set(EXPECTED_DISCLOSED_REVIEW_FLAGS)


def test_guilt_a_walk_that_loses_its_flag_is_caught(
    walks: dict[str, dict[str, Any]],
) -> None:
    """UNDER-match guilt: strip the flag from a fixture and the table must say
    so. Without this, a regression that quietly stops raising a hold — the
    `work_role` shape, which the old census admitted it could not see — would
    pass."""

    label = "offshore/work/sponsor_unsure"
    stripped = copy.deepcopy(walks[label])
    stripped.pop("disclosed_review_flags")

    violations = _flag_table_violations({label: stripped}, _scoped_flag_table(label))
    assert violations == [f"{label}: fixture carries [], table pins ['NOT_CERTAIN']"]


def test_guilt_a_walk_that_gains_a_flag_is_caught(
    walks: dict[str, dict[str, Any]],
) -> None:
    """OVER-match guilt, the symmetric half: a fixture that starts carrying a
    flag nobody pinned must fail too. A new hold is exactly as much of a
    product change as a lost one — it deletes a verdict the pack proved."""

    label = "offshore/tourism"
    fabricated = copy.deepcopy(walks[label])
    fabricated["disclosed_review_flags"] = ["MULTI_PURPOSE_TRIP"]

    violations = _flag_table_violations({label: fabricated}, _scoped_flag_table(label))
    assert violations == [f"{label}: fixture carries ['MULTI_PURPOSE_TRIP'], table pins []"]


def test_the_flagged_census_is_the_funnel_the_applicant_meets(
    outcomes: dict[str, dict[str, Any]],
    flagged_outcomes: dict[str, dict[str, Any]],
) -> None:
    """The two censuses, side by side — and Slice A3'-B's headline: the 6
    `ACTIVITY_BOUNDARY` walks that gate vo-gate-a1's OBS-1 HIGH put back in
    `HOLDING_DISCLOSED_FLAGS` (A1') now leave the hold a second time, but to
    a named dead end (`NO_SUPPORTED_PATH`) instead of the pre-A1 release to
    a condition — PLAN's own OD-2/OD-3 default. The funnel's 4 holds are
    the engine's 3 (1 minor-privacy + 2 Studio) plus the one
    `CRIMINAL_RECORD` walk, `offshore/tourism/disclosed_criminal` (A4). The
    funnel's NO_SUPPORTED_PATH count is the engine's own plus those same 6.
    `NOT_CERTAIN`'s two walks and the nine A4 conditioning flags still
    condition, not hold or dead-end.

    `EXPECTED_FLAGGED_STATE_CENSUS` is derived, not pinned, so this asserts
    the split property itself: a flagged walk ends HUMAN_REVIEW_REQUIRED only
    if one of its flags is in `evaluate_path.HOLDING_DISCLOSED_FLAGS`, ends
    NO_SUPPORTED_PATH if one is in `evaluate_path.DEAD_END_DISCLOSED_FLAGS`
    and its engine base was SUPPORTED_CANDIDATES/NEEDS_INPUT, otherwise it
    keeps its engine state exactly (state AND candidates — see
    `test_innocence_an_unflagged_walk_keeps_its_whole_engine_outcome`'s
    sibling assertion inside `test_every_disclosure_flag_reports_the_walks_
    it_rewrites` for the flagged half of that same claim).

    W-VO-E / Slice A7-B (2026-09-21, OD-4b re-ruled): `offshore/family/
    PARENT/spNat=IT/minor` raises NO disclosure flag, and it is no longer
    held unconditionally either — the hold is EARNED by a declared
    no-guardian. Slice A7-M, 2026-09-22: `tree.ts` now asks the question,
    and `offshore/family/PARENT/spNat=IT/minor/guardian=no` answers it
    `false`, so `PRIVACY_HELD_WALKS` refills with exactly that one label.
    """

    engine_census = dict(Counter(actual["state"] for actual in outcomes.values()))
    funnel_census = dict(Counter(actual["state"] for actual in flagged_outcomes.values()))

    print("\nstate                      ENGINE  FUNNEL")
    for state in sorted(set(engine_census) | set(funnel_census)):
        print(f"{state:<26} {engine_census.get(state, 0):>6}  {funnel_census.get(state, 0):>6}")

    assert engine_census == EXPECTED_STATE_CENSUS
    assert funnel_census == EXPECTED_FLAGGED_STATE_CENSUS
    # The minor-privacy hold is named, not counted away: it is the ONLY hold
    # either census may carry that no disclosure flag produced, and it must be
    # the same walk on both sides (the adapter reads `derived.is_minor`, which
    # no flag can change).
    for census in (outcomes, flagged_outcomes):
        held_without_a_flag = {
            label
            for label, actual in census.items()
            if actual["state"] == "HUMAN_REVIEW_REQUIRED"
            and label not in EXPECTED_DISCLOSED_REVIEW_FLAGS
        }
        assert held_without_a_flag == PRIVACY_HELD_WALKS | STUDIO_HELD_WALKS
    # The Studio walks raise no disclosure flag either, or the sum below would
    # count them twice.
    assert not (STUDIO_HELD_WALKS & set(EXPECTED_DISCLOSED_REVIEW_FLAGS))
    # The walks whose OWN flags intersect HOLDING_DISCLOSED_FLAGS — the
    # disclosure layer's live contribution to the funnel's holds, walk by
    # walk rather than assumed. Since Slice A3'-B that is the one
    # `offshore/tourism/disclosed_criminal` walk (CRIMINAL_RECORD, A4) only
    # — the 6 ACTIVITY_BOUNDARY walks moved to `disclosure_dead_ended`
    # below. A future PR widening or narrowing HOLDING_DISCLOSED_FLAGS moves
    # this set, and the sum below, in the same PR that re-pins
    # EXPECTED_FLAGGED_STATE_CENSUS.
    disclosure_held = {
        label
        for label, flags in EXPECTED_DISCLOSED_REVIEW_FLAGS.items()
        if set(flags) & _HOLDING_DISCLOSED_FLAG_NAMES
    }
    assert disclosure_held == {
        "offshore/tourism/disclosed_conditions",
        "offshore/tourism/disclosed_criminal",
        "offshore/work/disclosed_criminal",  # PR-13
    }
    assert funnel_census["HUMAN_REVIEW_REQUIRED"] == (
        len(PRIVACY_HELD_WALKS) + len(STUDIO_HELD_WALKS) + len(disclosure_held)
    )
    # The walks whose OWN flags intersect DEAD_END_DISCLOSED_FLAGS — Slice
    # A3'-B's carve-out. Every one of these six is SUPPORTED_CANDIDATES at
    # engine level, so all six move to NO_SUPPORTED_PATH at funnel level;
    # a future walk whose engine base is NEEDS_INPUT or already
    # NO_SUPPORTED_PATH would still be in this set but would NOT move the
    # funnel's NO_SUPPORTED_PATH count by one (NEEDS_INPUT moves it; an
    # already-NO_SUPPORTED_PATH base does not, since the state does not
    # change), so the count below is scoped to the walks it actually moves.
    disclosure_dead_ended = {
        label
        for label, flags in EXPECTED_DISCLOSED_REVIEW_FLAGS.items()
        if set(flags) & _DEAD_END_DISCLOSED_FLAG_NAMES
    }
    assert disclosure_dead_ended == {
        "offshore/invest/family",
        "offshore/invest/merit",
        "offshore/invest/merit/currency_usd",
        "offshore/invest/undecided",
        "offshore/invest/undecided/currency_still_unsure",
        "offshore/other/no_paid_activity/medical",
        # T06: the six `other_purpose` and two `business_activity` walks whose answer is an
        # undecidable purpose, and the C6 stay-181 walk that is already a no-path.
        *_T06_FLAGGED_WALKS,
        # PR-13: the paid `other` walk that answers medical (engine SUPPORTED, funnel dead end).
        "offshore/other/paid/medical",
    }
    dead_ended_from_a_supported_or_needs_input_base = {
        label
        for label in disclosure_dead_ended
        if outcomes[label]["state"] in ("SUPPORTED_CANDIDATES", "NEEDS_INPUT")
    }
    # A base already at NO_SUPPORTED_PATH keeps its state (the flag's cause is appended), so
    # only that one T06 walk is outside the supported-base set.
    assert disclosure_dead_ended - dead_ended_from_a_supported_or_needs_input_base == {
        "offshore/other/medical/stay_181"
    }
    assert funnel_census["NO_SUPPORTED_PATH"] == engine_census.get("NO_SUPPORTED_PATH", 0) + len(
        dead_ended_from_a_supported_or_needs_input_base
    )


def test_innocence_an_unflagged_walk_keeps_its_whole_engine_outcome(
    outcomes: dict[str, dict[str, Any]],
    flagged_outcomes: dict[str, dict[str, Any]],
) -> None:
    """The 103 walks that raise nothing are byte-for-byte the same decision in
    both censuses — not merely the same state, the same candidates, missing
    facts, reason codes and notices. (103 = 111 - 8 since W-VO-Q; 86 = 94 - 8
    before it; it said 76 until council round 4, which is the 84-walk figure
    W-VO-E superseded.)

    This is the innocence half of the guard: supplying flags must change
    NOTHING for a walk that raises none, or the flagged census would be
    measuring the act of passing flags rather than the flags themselves.
    """

    unflagged = sorted(set(outcomes) - set(EXPECTED_DISCLOSED_REVIEW_FLAGS))
    assert len(unflagged) == len(outcomes) - len(EXPECTED_DISCLOSED_REVIEW_FLAGS)
    differences = [label for label in unflagged if flagged_outcomes[label] != outcomes[label]]
    assert differences == []


def test_every_disclosure_flag_reports_the_walks_it_rewrites(
    outcomes: dict[str, dict[str, Any]],
    flagged_outcomes: dict[str, dict[str, Any]],
) -> None:
    """The table Zero needs to rule on `MULTI_PURPOSE_TRIP` and the rest:
    per flag, how many walks it touches, and whether it holds, dead-ends or
    conditions.

    Since Slice A3'-B, one of the two flags this corpus raises names a dead
    end (`ACTIVITY_BOUNDARY`, per `evaluate_path.DEAD_END_DISCLOSED_FLAGS`)
    and the other still only conditions (`NOT_CERTAIN`): the guilt/innocence
    split below asserts each half by its own rule instead of one rule for
    all flags. Printed on every run (`pytest -s`) and asserted, so the
    number in a PR body is the number the test measured.
    """

    per_flag: dict[str, list[tuple[str, str, str]]] = {}
    for label, flags in EXPECTED_DISCLOSED_REVIEW_FLAGS.items():
        for flag in flags:
            per_flag.setdefault(flag, []).append(
                (label, outcomes[label]["state"], flagged_outcomes[label]["state"])
            )

    print("\nflag | walks touched | engine-state -> funnel-state")
    for flag in sorted(per_flag):
        rows = per_flag[flag]
        transitions = Counter((before, after) for _label, before, after in rows)
        rendered = "; ".join(
            f"{before} -> {after} (x{count})"
            for (before, after), count in sorted(transitions.items())
        )
        print(f"{flag} | {len(rows)} | {rendered}")

    for flag, rows in sorted(per_flag.items()):
        holds = flag in _HOLDING_DISCLOSED_FLAG_NAMES
        dead_ends = flag in _DEAD_END_DISCLOSED_FLAG_NAMES
        for label, before, after in rows:
            walk_flags = EXPECTED_DISCLOSED_REVIEW_FLAGS[label]
            co_held = bool(set(walk_flags) & _HOLDING_DISCLOSED_FLAG_NAMES)
            # A conditioning flag can coexist with a dead-end flag. The
            # latter, not the conditioning flag, rewrites the candidate set.
            co_dead_end = bool(set(walk_flags) & _DEAD_END_DISCLOSED_FLAG_NAMES)
            assert (
                outcomes[label]["candidates"] == flagged_outcomes[label]["candidates"]
                or holds
                or dead_ends
                or co_held
                or co_dead_end
            ), (
                f"{label}: {flag} changed the candidate set without a holding "
                "or dead-end co-flag"
            )
            if holds:
                review_code = EXPECTED_REVIEW_REASON_FOR_HOLDING_FLAG[flag]
                expected_holding_codes = [
                    EXPECTED_REVIEW_REASON_FOR_HOLDING_FLAG[f]
                    for f in walk_flags
                    if f in _HOLDING_DISCLOSED_FLAG_NAMES
                ]
                assert after == "HUMAN_REVIEW_REQUIRED", (
                    f"{label}: raises {flag}, a holding flag, but the funnel "
                    f"state ({after}) never moved to HUMAN_REVIEW_REQUIRED"
                )
                assert flagged_outcomes[label]["candidates"] == [], (
                    f"{label}: {flag} holds but candidates were not emptied"
                )
                assert review_code in flagged_outcomes[label]["review_reason_codes"]
                assert flagged_outcomes[label]["review_reason_codes"] == expected_holding_codes, (
                    f"{label}: {flag} holds but review_reason_codes does not match {expected_holding_codes}"
                )
            elif dead_ends:
                no_path_code = EXPECTED_NO_PATH_REASON_FOR_DEAD_END_FLAG[flag]
                assert after == "NO_SUPPORTED_PATH", (
                    f"{label}: raises {flag}, a dead-end flag, but the funnel "
                    f"state ({after}) never moved to NO_SUPPORTED_PATH — before={before}"
                )
                assert flagged_outcomes[label]["candidates"] == [], (
                    f"{label}: {flag} dead-ends but candidates were not emptied"
                )
                assert flagged_outcomes[label]["review_reason_codes"] == [], (
                    f"{label}: {flag} dead-ends but review_reason_codes was populated — "
                    "a dead end is not a hold"
                )
                assert no_path_code in flagged_outcomes[label]["no_path_reason_codes"], (
                    f"{label}: rewritten by {flag} without emitting {no_path_code}"
                )
            else:
                condition_code = EXPECTED_CONDITION_REASON_FOR_FLAG[flag]
                if co_held:
                    assert after == "HUMAN_REVIEW_REQUIRED", (
                        f"{label}: co-discloses a holding flag alongside {flag}, "
                        f"but funnel state is {after}"
                    )
                elif co_dead_end:
                    assert after == "NO_SUPPORTED_PATH", (
                        f"{label}: co-discloses a dead-end flag alongside {flag}, "
                        f"but funnel state is {after}"
                    )
                else:
                    assert after == before, (
                        f"{label}: raises {flag}, a non-holding flag, but the funnel "
                        f"state ({after}) diverged from the engine state ({before}) — "
                        "a conditioning flag may only ADD a notice"
                    )
                    assert flagged_outcomes[label]["review_reason_codes"] == [], (
                        f"{label}: {flag} is not in HOLDING_DISCLOSED_FLAGS but still "
                        "populated review_reason_codes"
                    )
                assert condition_code in flagged_outcomes[label]["notice_codes"], (
                    f"{label}: rewritten by {flag} without emitting {condition_code}"
                )

    assert {flag: len(rows) for flag, rows in per_flag.items()} == {
        # T06: +10 undecidable-purpose walks; PR-13: +1 (the paid `other` medical walk)
        "ACTIVITY_BOUNDARY": 6 + len(_T06_FLAGGED_WALKS) + 1,
        # W-VO-Q: +5 legacy investment walks now state their newly asked role
        # is uncertain; ACTIVITY_BOUNDARY, not NOT_CERTAIN, supplies their
        # no-path rewrite.
        "NOT_CERTAIN": 10,
        # A4 (mission VISA-ORACLE-DW-20260919): one walk each, the nine
        # conditioning items on `offshore/tourism/disclosed_conditions` plus
        # the two single-item walks.
        "AMBIGUOUS_SPONSOR": 1,
        "BLACKLIST_ENTRY": 1,
        "DIPLOMATIC_PASSPORT": 1,
        "HEALTH_CONCERN": 1,
        "IMMIGRATION_INVESTIGATION": 1,
        "PAST_OVERSTAY": 1,
        "PEP_OR_SANCTIONS": 1,
        "PRIOR_VISA_REFUSAL": 1,
        "SOURCE_OF_FUNDS_UNCLEAR": 1,
        "CRIMINAL_RECORD": 2,  # PR-13: +1 on the employment tile
        "MULTI_PURPOSE_TRIP": 1,
    }
    assert sorted(
        set(EXPECTED_CONDITION_REASON_FOR_FLAG)
        | set(EXPECTED_REVIEW_REASON_FOR_HOLDING_FLAG)
        | set(EXPECTED_NO_PATH_REASON_FOR_DEAD_END_FLAG)
    ) == sorted(set(per_flag)), (
        "a flag started (or stopped) firing on this corpus — add or remove its "
        "row in EXPECTED_CONDITION_REASON_FOR_FLAG, "
        "EXPECTED_REVIEW_REASON_FOR_HOLDING_FLAG or "
        "EXPECTED_NO_PATH_REASON_FOR_DEAD_END_FLAG in the same PR"
    )


def test_every_disclosure_flag_is_raised_by_at_least_one_walk(
    walks: dict[str, dict[str, Any]],
) -> None:
    """The keystone (A4, mission VISA-ORACLE-DW-20260919): the census
    iterates the ENUM, not the corpus.

    Every other flag test in this file iterates
    ``EXPECTED_DISCLOSED_REVIEW_FLAGS`` — the corpus's own pinned table — so
    a fifteenth ``DisclosedReviewFlag`` member with no walk would cost this
    file nothing: every existing assertion is scoped to flags the corpus
    already raises, by construction. This test is the one exception: it
    starts from ``DisclosedReviewFlag`` itself and asks which members NO
    fixture raises at all, so a debt like the one A4 closes cannot reopen
    silently.

    ``raised`` unions the fixtures' OWN ``disclosed_review_flags`` (never
    ``EXPECTED_DISCLOSED_REVIEW_FLAGS``, which is a pinned expectation, not
    a measurement) — the same ground truth
    ``test_the_corpus_carries_the_disclosure_flag_layer`` reads.

    Measured RED on main before A4 (§1.1 of DRAFT-SPEC-A4-1.v2.md):

        len(DisclosedReviewFlag): 14
        corpus files: 112
        raised today: ['ACTIVITY_BOUNDARY', 'NOT_CERTAIN']
        AssertionError: 12 of 14 DisclosedReviewFlag members are raised by no
        corpus walk: ['AMBIGUOUS_SPONSOR', 'BLACKLIST_ENTRY',
        'CONFLICTING_IMMIGRATION_STATUS', 'CRIMINAL_RECORD',
        'DIPLOMATIC_PASSPORT', 'HEALTH_CONCERN', 'IMMIGRATION_INVESTIGATION',
        'MULTI_PURPOSE_TRIP', 'PAST_OVERSTAY', 'PEP_OR_SANCTIONS',
        'PRIOR_VISA_REFUSAL', 'SOURCE_OF_FUNDS_UNCLEAR']

    The message names the full ``missing`` set, including the allowlisted
    flag (12) — but the ACTIONABLE set, ``missing - NOT_RAISED_BY_ANY_
    INTERVIEW_WALK`` (11), is printed alongside, or a reader of the red
    thinks A4 owes a fourteenth walk it does not.
    """

    all_flags = {flag.value for flag in DisclosedReviewFlag}
    raised = {flag for spec in walks.values() for flag in _walk_flags(spec)}
    missing = all_flags - raised
    actionable = missing - NOT_RAISED_BY_ANY_INTERVIEW_WALK

    assert actionable == set(), (
        f"{len(missing)} of {len(all_flags)} DisclosedReviewFlag members are "
        f"raised by no corpus walk: {sorted(missing)}\n"
        f"actionable (missing minus the allowlist): {sorted(actionable)}"
    )
    assert missing <= NOT_RAISED_BY_ANY_INTERVIEW_WALK, (
        f"missing set {sorted(missing)} is not a subset of the allowlist "
        f"{sorted(NOT_RAISED_BY_ANY_INTERVIEW_WALK)}"
    )


def test_guilt_a_bogus_allowlist_name_is_caught_by_the_allowlist_pin(
    walks: dict[str, dict[str, Any]],
) -> None:
    """Second guilt of A4-4: the allowlist's own CONTENTS need their own pin.

    Adding a bogus name to ``NOT_RAISED_BY_ANY_INTERVIEW_WALK`` widens the
    allowed set, so the missing-flag assertion in
    ``test_every_disclosure_flag_is_raised_by_at_least_one_walk`` stays
    GREEN under that mutation — that assertion alone cannot catch a
    fabricated allowlist entry. Only a companion pin on the allowlist's
    exact contents closes that hole.
    """

    assert NOT_RAISED_BY_ANY_INTERVIEW_WALK == frozenset({"CONFLICTING_IMMIGRATION_STATUS"})


def test_innocence_a_fabricated_flag_keeps_a_proven_verdict(
    walks: dict[str, dict[str, Any]],
    outcomes: dict[str, dict[str, Any]],
) -> None:
    """PLAN VISA-ORACLE-DW-20260919 slice A1: a walk the pack answers cleanly
    KEEPS every candidate the moment a non-holding flag is supplied — only a
    named condition is added.

    `offshore/tourism` is SUPPORTED on C1 with no flag. Supply
    `MULTI_PURPOSE_TRIP` — the ordinary answer "my trip has two purposes" —
    and C1 survives. Before A1 this deleted the verdict; the corpus itself
    raises this flag on zero walks, so nothing else in this file would show
    the split. See `test_guilt_the_holding_env_var_restores_a_deleted_verdict`
    for the companion case: the same flag, killswitched back to a hold.
    """

    label = "offshore/tourism"
    assert outcomes[label]["state"] == "SUPPORTED_CANDIDATES"
    assert outcomes[label]["candidates"] == ["C1"]

    conditioned = _evaluate(
        walks[label]["overrides"],
        label,
        as_of=_AS_OF,
        disclosed_review_flags=("MULTI_PURPOSE_TRIP",),
    )["actual"]

    assert conditioned["state"] == "SUPPORTED_CANDIDATES"
    assert conditioned["candidates"] == ["C1"]
    assert conditioned["review_reason_codes"] == []
    assert "DISCLOSED_MULTI_PURPOSE_TRIP_CONDITION" in conditioned["notice_codes"]


def test_guilt_the_holding_env_var_restores_a_deleted_verdict(
    walks: dict[str, dict[str, Any]],
    outcomes: dict[str, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The fleet-wide kill switch, exercised against a real corpus walk:
    listing `MULTI_PURPOSE_TRIP` in `VISA_ORACLE_HOLDING_FLAGS` restores the
    pre-A1 hold with no code change — `fly secrets set`, a restart not a
    redeploy."""

    label = "offshore/tourism"
    assert outcomes[label]["state"] == "SUPPORTED_CANDIDATES"
    monkeypatch.setenv(evaluate_path._HOLDING_FLAGS_ENV_VAR, "MULTI_PURPOSE_TRIP")

    held = _evaluate(
        walks[label]["overrides"],
        label,
        as_of=_AS_OF,
        disclosed_review_flags=("MULTI_PURPOSE_TRIP",),
    )["actual"]

    assert held["state"] == "HUMAN_REVIEW_REQUIRED"
    assert held["candidates"] == []
    assert held["review_reason_codes"] == ["DISCLOSED_MULTI_PURPOSE_TRIP_REVIEW"]


def test_the_flagged_rebuild_names_every_field_of_the_wire_model() -> None:
    """The FUNNEL census's one new code path rebuilds ``VisaOracleEvaluateRequest``
    BY HAND, and nothing in the rebuild itself ties it to the model.

    Council round 5 (council/journal.jsonl): a sixth field added to the request model
    would be dropped from every flagged evaluation, and would stay invisible —
    ``test_innocence_an_unflagged_walk_keeps_its_whole_engine_outcome`` cannot
    see it (unflagged walks never enter the rebuild) and the flagged
    assertions cannot either, because ``_apply_disclosed_review_flags``
    overwrites candidates, missing facts, no-path reasons and quotes whatever
    the facts were. So the binding is asserted here, where the red names the
    cause, as well as raised at the rebuild site.
    """

    assert set(VisaOracleEvaluateRequest.model_fields) == set(
        gold_coverage_eval._REBUILT_REQUEST_FIELDS
    )


def test_the_products_the_applicant_is_never_shown_are_pinned_by_cause(
    engine_named: dict[str, tuple[str, ...]],
    funnel_named: dict[str, tuple[str, ...]],
) -> None:
    """The funnel half of the reachability guard, on the SIGNED pack.

    ``test_every_product_the_candidate_pack_adds_is_named_to_the_applicant``
    proves the nine seq-21 products reach the applicant only while seq-21 is
    a candidate, and skips once it is signed. This keeps that property after
    the signature: a product the engine names on some walk but the applicant
    is never shown may only be C6 (its one witness,
    ``offshore/other/no_paid_activity/medical``, raises
    ``ACTIVITY_BOUNDARY``). PLAN slice A1 (owner ruling 2026-09-13) briefly
    released ACTIVITY_BOUNDARY to a named condition, letting C6 survive at
    funnel level — but gate vo-gate-a1's OBS-1 HIGH (PR #6839) named that a
    legal-exposure release contra PLAN OD-2's own default (a named dead end,
    not a condition, for exactly this undecidable-purpose case): slice A1'
    put ACTIVITY_BOUNDARY back in ``HOLDING_DISCLOSED_FLAGS``, so C6 is back
    in the gap this test guards, same as pre-A1. Measured 2026-09-19 (A1')
    on signed seq-22.

    Slice A7-B, 2026-09-21: E31E joined this "never shown" set — the mouth
    sent ``person.guardian_consent`` as UNKNOWN (no question existed yet),
    so ``offshore/family/PARENT/spNat=IT/minor`` engine-named E31E but never
    showed it, held by ``_apply_minor_privacy_hold``'s UnknownFact arm
    (NEEDS_INPUT, empty candidates) — the exact gate observation the A7-B
    gate report recorded as ``FACTS_WITHOUT_A_REACHABLE_QUESTION_YET`` and
    told A7-M's gate to demand emptied.

    Slice A7-M, 2026-09-22: `tree.ts` now asks the question. That same walk
    does not override the answer, so it takes the FIRST option (`"yes"`) and
    is UNTOUCHED by the hold — E31E is now genuinely SHOWN on that walk, so
    it drops out of this test's set entirely (this IS the observable proof
    that the A7-B residual window is closed). The sibling walk that declares
    `guardian_consent: "no"` still engine-names E31E and still never shows
    it — same product, same underlying facts, held now by the EARNED arm
    (`PRIVACY_HELD_WALKS`) instead of the UnknownFact one."""

    assert sorted(set(engine_named) - set(funnel_named)) == ["C6"]
    assert set(engine_named["C6"]) == {"offshore/other/no_paid_activity/medical", *_T06_C6_WALKS}
    assert "C6" not in funnel_named
    assert set(engine_named["E31E"]) == {
        "offshore/family/PARENT/spNat=IT/minor",
        "offshore/family/PARENT/spNat=IT/minor/guardian=no",
    }
    assert set(funnel_named["E31E"]) == {"offshore/family/PARENT/spNat=IT/minor"}
    # PR-13: the employment-tile minor with no guardian is privacy-held too, but the engine
    # names no E31E on a work walk, so it is not one of this product's held walks.
    assert set(engine_named["E31E"]) - set(funnel_named["E31E"]) == (
        PRIVACY_HELD_WALKS - {"offshore/work/minor/guardian_no"}
    )


def test_every_support_bearing_product_is_named_by_some_walk(
    engine_named: dict[str, tuple[str, ...]],
) -> None:
    """W-VO-E's binding: a product the signed pack SUPPORTS, that no
    interview walk can name, is a coverage gap no other test in this
    repository can see.

    ``test_gold_coverage_floor.py`` proves the pack can support a product
    when every fact arrives. This file's census proves what the funnel
    answers. NEITHER notices a product that simply never appears: a walk
    cannot lose a candidate it could never gain, so a product unreachable
    through the interview is invisible in every count above — it looks
    exactly like a product nobody happened to qualify for. Measured
    2026-09-13 before this test existed: 12 of the pack's 29 SUPPORT-bearing
    products were in that state, including the digital-nomad and Investor
    KITAS products, and had been for the whole life of the corpus.

    The two halves are read from DIFFERENT sources on purpose — the
    supported set from the signed pack, COMPILED and effective-filtered, the named set by
    replaying the corpus — so neither can be edited into agreement with the
    other. Curing a red here means giving the product a WALK (an applicant
    who answers the questions its rules read), never widening this test.
    """

    unreached = _unreached_support_products(engine_named)
    assert not unreached, (
        "the signed pack supports these products and no interview walk "
        f"names any of them: {unreached}. Add a walk to "
        "`generate-walk-corpus.ts` that answers the facts their rules read, "
        "or — only if an owner ruling forbids collecting one of those facts "
        "— add a row to UNREACHABLE_BY_RULING quoting the ruling."
    )


#: Sequence 37 adds the single-entry C12 to the 38 products in signed sequence 36.
CANDIDATE_CATALOGUE_SIZE = 39


def test_every_support_bearing_product_of_the_candidate_pack_is_named_by_some_walk(
    candidate_pack: PackUnderTest,
    candidate_engine_named: dict[str, tuple[str, ...]],
) -> None:
    """W-VO-Q's acceptance, measured rather than asserted: against the
    UNSIGNED candidate — the highest unsigned source above the highest
    signed pack, seq-22 today (seq-21 when this test was written; seq-21 was
    signed but stopped before activation and never entered this repo, see
    `fold_pack_seq22.py`) — every product in the catalogue carries a SUPPORT
    rule, and every one of them is named by at least one interview walk —
    except the one product an owner ruling forbids the funnel to reach
    (``UNREACHABLE_BY_RULING``), which is still accounted for by name.

    The signed default above cannot see this: the candidate's nine new
    SUPPORT rules exist in no signed pack, so a tree that stopped asking
    their facts would stay green there. This mode grades the same corpus
    against the pack that will be signed, which is the only place the ten
    new questions can fail.
    """

    catalogue = {product.product_code for product in candidate_pack.compiled.products}
    assert len(catalogue) == CANDIDATE_CATALOGUE_SIZE
    assert _support_bearing_product_codes(candidate_pack) == catalogue, (
        "the candidate pack no longer gives every catalogue product a SUPPORT rule"
    )
    unreached = _unreached_support_products(candidate_engine_named, pack=candidate_pack)
    assert not unreached, (
        "the candidate pack supports these products and no interview walk names "
        f"any of them: {unreached}. Ask the fact their rule reads (tree.ts/flow.ts) "
        "and give them a walk in `generate-walk-corpus.ts`."
    )
    assert _stale_ruling_rows(candidate_engine_named) == []
    assert (
        set(candidate_engine_named)
        | set(UNREACHABLE_BY_RULING)
        | set(_route_not_assessed_codes(candidate_pack))
        == catalogue
    )
    assert not set(_route_not_assessed_codes(candidate_pack)) & set(candidate_engine_named)


def test_the_route_not_assessed_products_are_exactly_e30e_and_e30f(
    candidate_pack: PackUnderTest,
) -> None:
    """Seq-32's designed parking: only E30E and E30F, each under its own reason code."""

    assert _route_not_assessed_codes(candidate_pack) == {
        "E30E": "E30E_ROUTE_NOT_ASSESSED",
        "E30F": "E30F_ROUTE_NOT_ASSESSED",
    }


def test_the_route_not_assessed_products_are_named_by_no_walk(
    engine_named: dict[str, tuple[str, ...]],
) -> None:
    """The excuse is honest: a parked product that some walk DOES name is a stale excuse."""

    assert set(_route_not_assessed_codes()) <= {"E30E", "E30F"}
    assert not set(_route_not_assessed_codes()) & set(engine_named)


def test_the_candidate_ruling_row_still_depends_on_its_forbidden_fact(
    candidate_pack: PackUnderTest,
) -> None:
    """The BRIDGING excuse re-derived from the candidate, not carried over from
    the signed pack: a new sequence is exactly where a free route could appear."""

    assert _ruling_rows_without_a_proven_dependency(pack=candidate_pack) == []
    assert set(UNREACHABLE_BY_RULING) <= _support_bearing_product_codes(candidate_pack)


#: The nine products seq-21 first made supportable, as the census measures
#: them: named at engine level against the candidate (seq-22 today, seq-21
#: when first measured — the same nine products, unaffected by seq-22's two
#: cures). Originally a delta against the SIGNED pack (#6489: signed was
#: seq-20, so the nine were named by no walk there); seq-22's own activation
#: (since #6489) put all nine in the signed pack's own engine-named set too,
#: so the guard below asserts reachability directly rather than as a delta —
#: the invariant it protects (seq-21's nine products stay reachable and
#: visible) does not depend on which sequence happens to be signed.
SEQ21_ADDED_PRODUCTS = ("E23U", "E23V", "E28B", "E28C", "E28D", "E28F", "E33A", "E33B", "E33C")


def test_every_product_the_candidate_pack_adds_is_named_to_the_applicant(
    candidate_engine_named: dict[str, tuple[str, ...]],
    candidate_funnel_named: dict[str, tuple[str, ...]],
) -> None:
    """The engine-level guard above answers "can an interview produce the
    facts"; this answers "does an applicant who gives them SEE the product".
    A walk whose answers also raise a disclosure flag is rewritten to
    HUMAN_REVIEW_REQUIRED with no candidates, so a product whose only witness
    is flagged is reachable on paper and named to nobody.

    That is not hypothetical: E28C's first walk answered the `undecided`
    vehicle, was held by ACTIVITY_BOUNDARY, and passed the engine-level guard
    (council round 1 (council/journal.jsonl)). Scoped to the products seq-21 adds,
    because the signed products' public reach is already pinned walk by walk
    in EXPECTED_OUTCOME and E31E's minor-privacy hold is by design."""

    assert "offshore/business/exploring/offshore_application" in candidate_funnel_named["C12"]
    assert set(SEQ21_ADDED_PRODUCTS) <= set(candidate_engine_named)
    unseen = sorted(set(SEQ21_ADDED_PRODUCTS) - set(candidate_funnel_named))
    assert not unseen, (
        f"the candidate pack supports {unseen} on some walk, but every such walk "
        "raises a disclosure flag, so no applicant is ever shown them"
    )


def test_guilt_a_seq21_product_whose_only_walk_is_flagged_is_caught(
    walks: dict[str, dict[str, Any]],
    candidate_pack: PackUnderTest,
    candidate_engine_named: dict[str, tuple[str, ...]],
) -> None:
    """Guilt for the test above: give E28C's single witness the
    ACTIVITY_BOUNDARY flag its old `undecided` vehicle raised, and the funnel
    stops naming E28C while the engine still does."""

    (label,) = candidate_engine_named["E28C"]
    held = copy.deepcopy(walks[label])
    held["disclosed_review_flags"] = ["ACTIVITY_BOUNDARY"]
    assert "E28C" in _funnel_named_products({label: walks[label]}, candidate_pack)
    assert "E28C" not in _funnel_named_products({label: held}, candidate_pack)
    assert "E28C" in _engine_named_products({label: held}, candidate_pack)


#: The one qualification fact each seq-21 product's SUPPORT rule adds
#: (FACTS-FOR-THE-TREE.md) — the fact a tree that stopped asking would leave
#: UNKNOWN(NOT_ASKED) on the wire.
SEQ21_QUALIFYING_FACT = {
    "E23U": "sponsor.diplomatic_household",
    "E23V": "sponsor.trade_office",
    "E28B": "investment.establishes_indonesian_company",
    "E28C": "investment.capital_market_only",
    "E28D": "investment.foreign_branch_or_subsidiary",
    "E28F": "investment.ikn_subsidiary",
    "E33A": "sponsor.government_invitation",
    "E33B": "sponsor.government_collaboration",
    "E33C": "sponsor.world_figure_invitation",
}


#: seq-29: `el.e28f.ikn-subsidiary` now also reads `investment.foreign_branch_or_subsidiary`,
#: the E28D qualifying fact, so a tree that stopped asking it leaves E28F unreached too.
SEQ29_CO_UNREACHED: dict[str, tuple[str, ...]] = {"E28D": ("E28F",)}


@pytest.mark.parametrize("product", SEQ21_ADDED_PRODUCTS)
def test_guilt_the_candidate_guard_catches_a_seq21_product_losing_its_walks(
    walks: dict[str, dict[str, Any]],
    candidate_pack: PackUnderTest,
    candidate_engine_named: dict[str, tuple[str, ...]],
    product: str,
) -> None:
    """Guilt, once per product seq-21 made supportable, on the WALKS and not
    on the derived map: every walk that names the product has its qualifying
    fact reset to UNKNOWN(NOT_ASKED) — the wire a tree that stopped asking
    the question would send — and is re-evaluated against the candidate.
    The candidate guard then names exactly that product.

    Originally (#6489, signed = seq-20) the guard also asserted the SIGNED
    pack's own reachability check stayed silent on the same mutated map,
    since seq-20 did not yet define these nine products as support-bearing
    at all. Seq-22's own activation (since #6489) put them in the signed
    pack's support-bearing set too — with the identical qualifying fact — so
    that second assertion no longer isolates anything the `pack=candidate_pack`
    check above does not already prove; dropped rather than kept red for a
    reason unrelated to this fold."""

    assert sorted(SEQ21_QUALIFYING_FACT) == sorted(SEQ21_ADDED_PRODUCTS)
    witnesses = candidate_engine_named.get(product, ())
    assert witnesses, f"fixture drift: {product} must be named"
    fact = SEQ21_QUALIFYING_FACT[product]
    unasked: dict[str, dict[str, Any]] = {}
    for label in witnesses:
        spec = copy.deepcopy(walks[label])
        assert fact in spec["overrides"], f"{label}: no {fact} on the wire"
        spec["overrides"][fact] = {"status": "UNKNOWN", "reason": "NOT_ASKED"}
        unasked[label] = spec
    renamed = _engine_named_products(unasked, candidate_pack)
    assert product not in renamed
    mutated: dict[str, list[str]] = {
        code: [label for label in labels if label not in unasked]
        for code, labels in candidate_engine_named.items()
    }
    for code, labels in renamed.items():
        mutated.setdefault(code, []).extend(labels)
    named = {code: tuple(labels) for code, labels in mutated.items() if labels}
    expected = [product]
    if candidate_pack.compiled.sequence >= 29:
        expected = sorted([product, *SEQ29_CO_UNREACHED.get(product, ())])
    assert _unreached_support_products(named, pack=candidate_pack) == expected


def test_unreachable_by_ruling_holds_only_the_bridging_row() -> None:
    """One row, and it is a ruling. This table is the single place a product
    may be excused from the guard above, so its CONTENTS are pinned: a row
    added without touching this test is not possible."""

    assert set(UNREACHABLE_BY_RULING) == {"BRIDGING"}
    assert UNREACHABLE_BY_RULING["BRIDGING"].forbidden_fact == "intent.requested_product_code"
    assert "never asks which visa" in UNREACHABLE_BY_RULING["BRIDGING"].ruling


def test_every_ruled_unreachable_product_still_depends_on_its_forbidden_fact() -> None:
    """The excuse is re-derived from the pack, not trusted.

    A row says "no walk can name this product because its SUPPORT rules need a
    fact an owner ruling forbids the funnel to collect". That claim is only
    true while EVERY effective SUPPORT route for the product provably cannot
    fire without the fact. The day a signed pack adds a BRIDGING route keyed
    on something the interview does collect, the product becomes reachable —
    and the guard above would stay green anyway, because the excuse subtracts
    the code unconditionally. This test is what turns that into a red (council
    round 1 (council/journal.jsonl)).

    The analysis is conservative (council round 3): it proves dependency, it
    never proves the absence of one, so a red here means "re-justify", not
    "the route is reachable" — the message says which.
    """

    offenders = _ruling_rows_without_a_proven_dependency()
    assert not offenders, (
        "these UNREACHABLE_BY_RULING rows carry a SUPPORT route whose "
        f"dependency on their forbidden fact is no longer provable: {offenders}. "
        "Either the pack gave the product a route that does not need the fact "
        "— give it a walk and delete the row — or the route is written in a "
        "shape this conservative check cannot reason about, in which case "
        "extend the check and say so. Do not widen the excuse."
    )
    # ...and an excuse for a product the pack does not support at all is a
    # typo, not a ruling.
    assert set(UNREACHABLE_BY_RULING) <= _support_bearing_product_codes()


def test_no_unreachable_by_ruling_row_is_stale(
    engine_named: dict[str, tuple[str, ...]],
) -> None:
    """The mirror of the guard: a row whose product a walk DOES name is a
    stale excuse, and stale excuses are how an allowlist outlives the thing
    it was written for. Delete the row instead of leaving it to cover a gap
    that closed."""

    stale = _stale_ruling_rows(engine_named)
    assert not stale, f"UNREACHABLE_BY_RULING rows now reached by a walk: {stale}"


def test_guilt_a_support_bearing_product_no_walk_names_is_caught(
    engine_named: dict[str, tuple[str, ...]],
) -> None:
    """Guilt for the guard: delete the only product-naming this corpus has
    for E33G — exactly what happens when a tree change stops routing to a
    product — and the guard must name E33G.

    E33G is chosen because W-VO-E gave it its first and only walk
    (`offshore/remote/foreign_only`), so dropping it from the named map is
    the faithful simulation of the gap reopening.
    """

    assert "E33G" in engine_named, "fixture drift: E33G must be named by a walk"
    without_e33g = {code: labels for code, labels in engine_named.items() if code != "E33G"}
    assert _unreached_support_products(without_e33g) == ["E33G"]


def test_guilt_a_fabricated_ruling_row_that_is_reachable_is_caught(
    engine_named: dict[str, tuple[str, ...]],
) -> None:
    """Guilt for the staleness mirror: excuse a product the corpus DOES name
    (C1, on 39 of the 94 walks) and the staleness check must catch it, so the
    excuse table can never be used to silence a product that is perfectly
    reachable."""

    fabricated = {
        "C1": RuledUnreachable(
            forbidden_fact="intent.requested_product_code",
            ruling="fabricated row — C1 is named by most of the corpus",
        )
    }
    assert _stale_ruling_rows(engine_named, excused=fabricated) == ["C1"]
    # ...and the guard itself stays silent about C1, which is the half that
    # would hide the fabrication if the mirror above did not exist.
    assert "C1" not in _unreached_support_products(engine_named, excused=fabricated)


def test_guilt_a_ruling_row_whose_product_has_a_free_support_route_is_caught() -> None:
    """Guilt for the fact-dependency check: excuse C6 — a product no ruling
    covers, whose SUPPORT rule (`el.c6.social`) reads `intent.purposes`, never
    `intent.requested_product_code` — and the check must name it.

    C6 stands in for the future BRIDGING route the real row could not see: a
    product excused for a fact its rules do not actually need.
    """

    fabricated = {
        "C6": RuledUnreachable(
            forbidden_fact="intent.requested_product_code",
            ruling="fabricated row — C6's SUPPORT rule reads no such fact",
        )
    }
    assert _ruling_rows_without_a_proven_dependency(excused=fabricated) == ["C6"]


def test_guilt_a_rule_that_only_mentions_the_forbidden_fact_is_not_a_dependency() -> None:
    """Guilt for the SEMANTIC half of the dependency check — the round-2
    council finding, as its own counterexample.

    ``any(eq(requested_product_code, "BRIDGING"), intersects(purposes, OTHER))``
    MENTIONS the forbidden fact, so `required_facts` contains it and a
    membership test would call the ruling row justified. The condition
    nonetheless evaluates TRUE with the fact UNKNOWN, on the OTHER branch —
    verified here against the real evaluator, not asserted. The AND-spine
    test must reject it, and must still accept the conjunction shape every
    real BRIDGING rule uses.
    """

    forbidden = "intent.requested_product_code"
    bypass = ast_module.AnyCondition(
        op="any",
        args=(
            ast_module.EqCondition(
                op="eq", fact=FactPath.INTENT_REQUESTED_PRODUCT_CODE, value="BRIDGING"
            ),
            ast_module.IntersectsCondition(
                op="intersects", fact=FactPath.INTENT_PURPOSES, values=("OTHER",)
            ),
        ),
    )
    snapshot = ast_module.FactSnapshot(
        values={
            FactPath.INTENT_REQUESTED_PRODUCT_CODE: UnknownFact(UnknownReason.NOT_ASKED),
            FactPath.INTENT_PURPOSES: KnownFact(frozenset({"OTHER"})),
        }
    )
    assert forbidden in {str(path) for path in ast_module.collect_fact_paths(bypass)}, (
        "the counterexample must MENTION the fact — that is what makes it a trap"
    )
    assert ast_module.evaluate_condition(bypass, snapshot).truth is TruthValue.TRUE
    assert _proves_it_cannot_fire_without(bypass, forbidden) is False

    # Innocence: the shape the four real BRIDGING rules use is accepted, and
    # the real rules themselves are what the row rests on.
    conjunction = ast_module.AllCondition(op="all", args=(bypass.args[0], bypass.args[1]))
    assert _proves_it_cannot_fire_without(conjunction, forbidden) is True
    for rule in _support_rules_by_product()["BRIDGING"]:
        assert _proves_it_cannot_fire_without(rule.when, forbidden), rule.rule_id
