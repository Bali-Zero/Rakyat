"""
WA codex-route context package builder (BOT-V4 S2, D1).

Deterministic pipeline (spec §2.2,
research/operations/2026-08-19-bot-chatgpt-provider-broker-spec.md):
    intent/domain gate -> domain->collection map (QueryPlanner, pure
    heuristic) -> hybrid dense+sparse search per collection -> curated-QA
    injection (pre-gated by the caller via
    OrchestratorCore.curated_qa_grounding_block, D3) -> PricingTool
    resolution on pricing intent -> persona digest -> frozen evidence
    inputs -> content-addressed package_hash.

S2 acceptance criterion (spec §2.2): "the codex-route package builder
invokes zero LLMs" — this module MUST NOT import `backend.llm` (directly,
in its own new code) or call any LLM client. Verified at runtime by
`test_codex_package_builder_invokes_zero_llms` (monkeypatched tripwires)
AND statically (an AST/source scan for a `backend.llm` import in this
file's own source).

Unclassifiable intent (a domain plan whose collection list is empty)
raises `PackageUnbuildable` — the caller (the wa_package router) routes
that row to the Gemini leg rather than borrowing an LLM planner into the
codex path (spec §2.2, "unclassifiable -> Gemini leg").

GREETING is no longer, by itself, an authority for that decision (B2.5
PR-3, ruling d). `QueryPlanner`'s domain classifier is a cheap heuristic
(keyword scoring) that can call a message GREETING when it is not one
this module would script a reply for (e.g. it is too long, or a leading
list ordinal like "11.  " is present) — `wa_greeting.match_greeting` is
the precise, pure matcher and the ONE authority both this builder and the
WA leg (`wa_codex_leg.py`) now defer to for "is this a scripted greeting".
A plan classified GREETING whose text `match_greeting` rejects continues
building with GENERAL's collections instead of raising.

Allowlist schema (spec §2.2, Codex M22/CR1): `ContextPackage.to_payload()`
serializes EXACTLY 7 fields — `history`, `chunks`, `pricing_block`,
`persona_digest`, `evidence_inputs`, `thread_epoch`, `package_hash`. No
phone, no `wa:` subject, no CRM fields, no source paths.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

from backend.core import score_provenance
from backend.prompts.channel_overlays import CHANNEL_CONFIGS, whatsapp_agent_instructions
from backend.prompts.wa_action_guidance import action_guidance, registration_guidance
from backend.prompts.zantara_core import (
    CITATION_RULES,
    GREETING_RULES,
    LANGUAGE_PROTOCOL,
)
from backend.services.integrations.wa_dialogue import (
    individual_registration_online,
    prices_for_stage,
    retrieval_query,
    stage_label,
)
from backend.services.integrations.wa_greeting import match_greeting
from backend.services.integrations.wa_human_handoff import match_human_request
from backend.services.integrations.wa_identity import match_identity_question
from backend.services.misc.pricing_intent import catalogue_query
from backend.services.pricing.pricing_service import get_pricing_service, searchable_name
from backend.services.rag.agentic import wa_sources
from backend.services.rag.agentic._abstain_policy import build_abstain_policy
from backend.services.rag.agentic._support_signal import SupportVerdict
from backend.services.rag.agentic.query_plan import QueryDomain, QueryPlan
from backend.services.rag.agentic.query_planner import _DOMAIN_COLLECTIONS, QueryPlanner
from backend.services.rag.agentic.reasoning_utils import calculate_evidence_score
from backend.services.rag.agentic.wa_dlp import redact_package_fields

logger = logging.getLogger(__name__)

# Package hygiene caps (spec §2.2 hygiene). Enforced with a LOG line on every
# drop/truncation — a silent cap reads downstream as "the complete set"
# (scar family #2, W97: three tools once printed a truncated [:40] slice
# that four separate audits mistook for the full list).
_MAX_CHUNKS = 8
_MAX_CHUNK_CHARS = 4000
_CHUNKS_PER_COLLECTION_LIMIT = 3

# History hygiene (S2 cross-family review, findings 3+8): the builder OWNS
# its payload allowlist, so history entries are rebuilt to exactly
# {"role", "content"} — a caller-supplied extra key (phone, crm_id, ...)
# is dropped, never forwarded. Content is capped at the WA message ceiling.
_MAX_HISTORY_ROLE_CHARS = 32
_MAX_HISTORY_CONTENT_CHARS = 4096

# pricing_block per-field allowlist (S2 cross-family review, finding 2):
# PricingService.search_service() returns contact_info (WhatsApp number,
# wa.me link), disclaimers and raw catalogue entries with internal
# annotations (_sub_block). Only these fields may cross into the package —
# "no phone" is part of the spec's allowlist contract.
_PRICING_ENTRY_FIELDS: tuple[str, ...] = (
    "key",
    "name",
    "price",
    "tier_range",
    "duration",
    "validity",
    "notes",
)

# Fixed, documented access level for this deterministic, unauthenticated WA
# path — matches `VectorSearchTool.__init__`'s own default (tools.py:89),
# the closest existing analog for "no elevated tier, anonymous caller".
_SEARCH_USER_LEVEL = 1

# Persona digest: a MINIMAL, deterministic set of the existing SSOT prompt
# sections from backend/prompts/zantara_core.py (the sole prompt SSOT per
# apps/backend-rag/CLAUDE.md "Prompt Architecture") — chosen because they
# most directly constrain HOW a WA reply gets written (language selection,
# citation discipline, greeting handling). Deliberately excluded: the
# creator/team personas, the master template, and the internal-monologue /
# escalation / crash-protocol sections — those are orchestration-only
# (deciding what tools to call, how to escalate) and irrelevant to a
# downstream text generator that receives an already-built evidence
# package and just has to write the reply.
_PERSONA_SECTIONS: tuple[str, ...] = (LANGUAGE_PROTOCOL, CITATION_RULES, GREETING_RULES)


class PackageUnbuildable(Exception):
    """The deterministic pipeline cannot build a package for this query.

    The caller (the wa_package router) treats this as a ROUTE decision, not
    an error: the whole row goes to the Gemini leg, never an LLM-borrowed
    fallback inside the codex path (spec §2.2).
    """

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class ContextPackage:
    """The deterministic context package for the codex-route WA generation leg.

    Allowlist schema (spec §2.2) — EXACTLY these 7 fields serialize via
    `to_payload()`. Adding an 8th field to this dataclass does NOT
    automatically leak it into the wire payload: `to_payload()` builds the
    dict literally (never `dataclasses.asdict()` plus extras), so the
    allowlist is enforced by construction, not by convention.
    """

    history: list[dict[str, str]]
    chunks: list[dict[str, Any]]
    pricing_block: dict[str, Any] | None
    persona_digest: str
    evidence_inputs: dict[str, Any]
    thread_epoch: int
    package_hash: str
    # DLP reversal map (G-P3), placeholder -> original PII value. Populated
    # ONLY when `build_context_package(dlp=True)` redacted this package's
    # history/chunks; empty otherwise. Deliberately EXCLUDED from
    # `_canonical_wire`/`__post_init__`'s hash domain, from `to_payload()`
    # and from `wire_text()` — it is not part of the 7-key allowlist and
    # must never enter the wire package, the package_hash inputs, or a log
    # line (spec: "never leaves Fly"). `repr=False` so an accidental
    # `logger.debug(package)`/`repr(package)` cannot print original PII.
    reversal_map: dict[str, str] = field(default_factory=dict, repr=False, compare=False)
    # Wire snapshot, sealed at construction (Codex S2 re-verdict r6,
    # finding 2): `frozen=True` freezes the field BINDINGS only — the
    # nested lists/dicts stay mutable, so serializing them lazily would let
    # `pkg.history[-1]["content"] = ...` between build and offer divorce
    # the wire bytes from package_hash. Serializing ONCE here, and
    # verifying the hash against the snapshot in __post_init__, makes the
    # pair immutable together for the object's whole life.
    _wire: str = field(init=False, repr=False, compare=False, default="")

    def __post_init__(self) -> None:
        wire = _canonical_wire(
            {
                "history": self.history,
                "chunks": self.chunks,
                "pricing_block": self.pricing_block,
                "persona_digest": self.persona_digest,
                "evidence_inputs": self.evidence_inputs,
                "thread_epoch": self.thread_epoch,
            }
        )
        digest = hashlib.sha256(wire.encode("utf-8")).hexdigest()
        if digest != self.package_hash:
            raise ValueError(
                "package_hash does not cover this package's wire bytes "
                "(hash/wire integrity is sealed at construction)"
            )
        object.__setattr__(self, "_wire", wire)

    def to_payload(self) -> dict[str, Any]:
        """Serialize to the exact 7-key allowlist. No extras, ever.

        Returns a DEEP COPY (S2 cross-family review, finding 5):
        `frozen=True` freezes the field BINDINGS, not the mutable
        lists/dicts inside them — handing out the internal references
        would let a caller mutate content after `package_hash` was
        computed, silently divorcing the payload from its own hash.

        NOT the broker wire format: this 7-key view INCLUDES package_hash,
        so its serialization can never equal the bytes the hash covers —
        offering `json.dumps(to_payload())` as broker_jobs.package makes
        every broker-side hash verification fail by construction (Codex S2
        re-verdict r5, finding 1). The envelope the broker receives and
        verifies is ``wire_text()``; the hash travels beside it.
        """
        return copy.deepcopy(
            {
                "history": self.history,
                "chunks": self.chunks,
                "pricing_block": self.pricing_block,
                "persona_digest": self.persona_digest,
                "evidence_inputs": self.evidence_inputs,
                "thread_epoch": self.thread_epoch,
                "package_hash": self.package_hash,
            }
        )

    def wire_text(self) -> str:
        """The EXACT bytes offered to the broker as broker_jobs.package —
        and, verbatim, the bytes ``package_hash`` covers.

        One serializer (``_canonical_wire``) produces both this string and
        the string ``_package_hash`` digests, so the hash domain and the
        wire bytes cannot drift apart (Codex S2 re-verdict r5, finding 1:
        the 7-field ``to_payload()`` serialization inevitably differed from
        the 6-field hash domain — a broker recomputing sha256 over the
        received bytes rejected every healthy package). Returns the
        SNAPSHOT sealed in ``__post_init__`` (r6, finding 2): a post-build
        mutation of the nested lists/dicts can no longer change what goes
        on the wire, so the hash verified at construction stays true. The
        transport stores this as TEXT (migration 272) precisely so these
        bytes survive offer->claim untouched: ``sha256(wire_text()) ==
        package_hash`` holds end to end.
        """
        return self._wire


def _build_persona_digest(channel: str = "whatsapp") -> str:
    """Deterministic persona digest assembled ONLY from imported prompt SSOT.

    No new persona prose is authored here — every fragment originates in
    `backend/prompts/zantara_core.py` or, for the channel-specific tail,
    `backend/prompts/channel_overlays.py` (the sole channel-constraint SSOT).
    """
    parts = [text.strip() for text in _PERSONA_SECTIONS if text and text.strip()]
    channel_config = CHANNEL_CONFIGS.get(channel)
    if channel_config and channel_config.extra_instructions:
        parts.append(channel_config.extra_instructions.strip())
    return "\n\n".join(parts)


def _excluded_evidence(hit: dict[str, Any], collection: str) -> bool:
    """Use explicit scope and verified document identity, never a text classifier."""
    for fields in (hit, hit.get("metadata")):
        if not isinstance(fields, dict):
            continue
        for key, excluded in (
            ("status_vigensi", "dicabut"),
            ("retrieval_scope", "historical_only"),
        ):
            value = fields.get(key)
            if isinstance(value, str) and value.strip().casefold() == excluded:
                return True
        # The legacy immigration record has no status_vigensi. Its standing
        # is source-verified in kb/topics/immigration.yaml. Permenkumham
        # 22/2023 art. 205(b) repealed 29/2021. A generic Permen number
        # alone does not identify the issuing ministry.
        title = fields.get("legal_topic") or fields.get("topic")
        if (
            collection == "legal_unified_hybrid"
            and fields.get("document_id") == "Permen_29_2021"
            and isinstance(title, str)
            and " ".join(title.casefold().split()) == "visa dan izin tinggal"
        ):
            return True
    return False


async def _search_collection_chunks(
    retriever: Any,
    collection: str,
    query: str,
    *,
    required_code: str | None = None,
) -> list[dict[str, Any]]:
    """One collection's chunks, in the allowlisted `{collection, text, score}` shape.

    Dispatch choice (documented per the D1 contract): `tools.py`'s
    `VectorSearchTool.execute` picks between `hybrid_search_with_reranking`
    / `search_with_reranking` / plain `search` based on retriever capability
    and a global `enable_hybrid_search` feature flag, running all target
    collections in a `TaskGroup`. This pipeline queries a FIXED, already
    domain-ranked collection list from `QueryPlanner` — there is no LLM tool
    call choosing among them and no reranking loop — so the simpler,
    spec-permitted branch is used instead: a plain
    `retriever.hybrid_search(..., collection_override=collection)` call per
    collection (true dense+sparse RRF fusion — "hybrid dense+sparse search"
    per spec §2.2 — as opposed to `search_collection`, which is dense-only
    and reserved for the always-small curated_qa lookup).
    """
    try:
        # fallback_to_plain=False is LOAD-BEARING for the zero-LLM criterion
        # (S2 cross-family review, finding 1): SearchService.hybrid_search's
        # default error fallback is self.search(), which runs Gemini query
        # expansion. With False it re-raises instead, and this except block
        # is the whole degradation — no LLM is reachable from this call.
        result = await retriever.hybrid_search(
            query=query,
            user_level=_SEARCH_USER_LEVEL,
            limit=_CHUNKS_PER_COLLECTION_LIMIT,
            collection_override=collection,
            fallback_to_plain=False,
        )
    except Exception:
        logger.warning(
            "wa_package_builder: hybrid_search failed for collection=%s",
            collection,
            exc_info=True,
        )
        return []

    if not isinstance(result, dict):
        return []

    chunks: list[dict[str, Any]] = []
    excluded = 0
    for hit in result.get("results", []):
        if not isinstance(hit, dict):
            continue
        if _excluded_evidence(hit, collection):
            excluded += 1
            continue
        text = hit.get("text")
        if not isinstance(text, str) or not text:
            continue
        if required_code and not wa_sources.record_matches(hit, required_code):
            continue
        chunk = {
            "collection": collection,
            "text": text,
            "score": hit.get("score", 0.0),
        }
        # B1.1: carry the hit's declared score_kind/score_raw through —
        # UNKNOWN when the hit declared none.
        score_provenance.stamp(
            chunk,
            score_provenance.kind_of(hit),
            score_provenance.raw_of(hit),
        )
        chunks.append(chunk)
    if excluded:
        logger.info(
            "wa_package_builder: excluded %d non-current hits from collection=%s",
            excluded,
            collection,
        )
    return chunks


def _sanitize_history(history: list[dict[str, str]], query: str) -> list[dict[str, str]]:
    """Rebuild history to EXACTLY {"role", "content"} entries + the current turn.

    S2 cross-family review, findings 3, 4 and 8:
      - extra keys on a caller-supplied entry (phone, crm_id, ...) are
        DROPPED, never forwarded — the builder owns its allowlist at
        runtime, not just in a type annotation;
      - role/content are capped (a type annotation bounds nothing) with the
        drop LOGGED (W97);
      - the CURRENT query is appended as the final user turn, so the
        generator receives the question it must answer and `package_hash`
        distinguishes two different questions over identical history.
    """
    sanitized: list[dict[str, str]] = []
    dropped_keys = 0
    truncated = 0
    for entry in history:
        if not isinstance(entry, dict):
            continue
        role = str(entry.get("role", ""))[:_MAX_HISTORY_ROLE_CHARS]
        content = str(entry.get("content", ""))
        if len(content) > _MAX_HISTORY_CONTENT_CHARS:
            content = content[:_MAX_HISTORY_CONTENT_CHARS]
            truncated += 1
        dropped_keys += len(set(entry.keys()) - {"role", "content"})
        sanitized.append({"role": role, "content": content})
    if dropped_keys:
        logger.info(
            "wa_package_builder: dropped %d non-allowlisted history key(s)",
            dropped_keys,
        )
    if truncated:
        logger.info(
            "wa_package_builder: truncated %d history content(s) over the %d-char cap",
            truncated,
            _MAX_HISTORY_CONTENT_CHARS,
        )
    sanitized.append({"role": "user", "content": query[:_MAX_HISTORY_CONTENT_CHARS]})
    return sanitized


def _price_lines_that_fit(lines: list[str], question: str, room: int) -> list[str]:
    """The whole lines, in their order, that fit in ``room``; what the client names comes before the rest.

    The evidence gate counts the words of the question that it finds in the text, so the lines that hold one are the
    last to be left out. First the words: the rarest one before the others, each by the line that holds most of the
    words still missing, unless a line already taken holds it. Then the other lines that hold a word, again from the
    rarest; then the list from its start. A question that names more than fits still loses lines: ``room`` is the
    limit. The question is only compared, never copied.
    """
    low = [line.lower() for line in lines]
    asked = {w.strip(".,!?;:()[]{}\"'") for w in question.lower().split()} - {""}
    holding = {word: [i for i, line in enumerate(low) if word in line] for word in sorted(asked)}
    rarest = sorted(
        (word for word in holding if holding[word]), key=lambda word: len(holding[word])
    )
    kept: set[int] = set()

    def keep(i: int) -> bool:
        nonlocal room
        if i in kept or len(lines[i]) >= room:  # its line break too
            return False
        kept.add(i)
        room -= len(lines[i]) + 1
        return True

    missing = set(rarest)
    for word in rarest:
        if word in missing:
            by_use = sorted(holding[word], key=lambda i: -sum(w in low[i] for w in missing))
            taken = next((i for i in by_use if keep(i)), None)
            missing -= {w for w in missing if taken is not None and w in low[taken]}
    for i in [*(i for word in rarest for i in holding[word]), *range(len(lines))]:
        keep(i)
    return [lines[i] for i in sorted(kept)]


def _append_pricing_evidence_chunk(
    chunks: list[dict[str, Any]],
    pricing_block: dict[str, Any] | None,
    *,
    label: str = "",
    question: str = "",
) -> None:
    """Let the price list COUNT as evidence, not just ride along as payload.

    MEASURED DEFECT this cures (production, 2026-09-16). Two real turns,
    same question, two languages:

    - EN "How much is a PT PMA company, all in" -> evidence_score 0.60, the
      answer carries 20.000.000.
    - ID "Harga PT PMA berapa all in?" -> evidence_score 0.08, the answer is
      a refusal. Same refusal twelve days earlier on the same phrasing: not
      a one-off.

    The control, in the same thread: ID questions about paid-up CAPITAL
    ("modal disetor minimum PT PMA") answer correctly at 0.80. Bahasa is not
    broken. The difference is WHERE the fact lives — the capital figure is
    regulation and sits in the retrieved corpus, while Bali Zero's own
    SERVICE price lives only in `pricing_block`, which the scorer never saw:
    `evidence_inputs` is computed from `chunks` alone. In bahasa the
    retrieval returns nothing lexically close, the score lands under the
    0.15 abstain gate, and a client who asked something we can answer from
    our own price list is told "I have no reliable source".

    This does NOT loosen the sources gate. It is the opposite: the price
    list IS an official source — ours, the one PricingTool is sole keeper of
    — and it was the only source being silently discounted to zero. An
    answer still cannot invent a price: `wa_finalize`'s
    `price_tokens_outside_sources` veto is untouched and still measures
    every figure in the reply against the sources.

    Shape reuses the curated-QA precedent verbatim (the `curated_qa_block`
    chunk below): a synthetic chunk at a literal 1.0 stamped
    `CURATED_SYNTHETIC` — a label, not a measurement, and deliberately
    outside `RETRIEVED_KINDS` so it never enters a numeric comparison with a
    retrieved score.

    PII: only `results` is read. `search_query` — the customer's own raw
    words, which `_sanitize_pricing_block` keeps for the generator and the
    DLP gate later redacts — is NEVER copied into a chunk, and neither is
    `question`, the words the evidence gate counts: it only decides which
    lines stay when the text is too long.
    """
    if not pricing_block:
        return
    results = pricing_block.get("results")
    if not isinstance(results, dict):
        return

    lines: list[str] = []
    for entries in results.values():
        if not isinstance(entries, dict):
            continue
        for name, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            price = entry.get("price") or " - ".join(entry.get("tier_range") or [])
            if price:
                lines.append(f"{searchable_name(name, entry)}: {price}")
    if not lines:
        return

    # Names and figures only, no descriptions: ~2k chars for one subject, where
    # the raw block (~6.6k) would be cut mid-JSON. Measured the same lift as the
    # full block on all five probe phrasings. A question over several categories
    # passes `_MAX_CHUNK_CHARS`: whole lines are left out, never half a name or a
    # name without its price, and the lines that hold a word of the question are
    # the first to stay (`pricing_block` still carries every row).
    text = "Bali Zero official price list 2026" + (f"\n{label}" if label else "")
    kept = _price_lines_that_fit(lines, question, _MAX_CHUNK_CHARS - len(text))
    text = "\n".join([text, *kept])
    if left_out := len(lines) - len(kept):
        logger.info("wa_package_builder: %d price line(s) left out of the evidence text", left_out)
    chunk = {
        "collection": "pricing",
        "text": text,
        "score": 1.0,
    }
    score_provenance.stamp(chunk, score_provenance.CURATED_SYNTHETIC)
    chunks.append(chunk)


def _sanitize_pricing_block(raw: Any) -> dict[str, Any] | None:
    """Reduce PricingService.search_service() output to the per-field allowlist.

    Keeps: `search_query` and, per category, each entry filtered to
    `_PRICING_ENTRY_FIELDS`. Drops by construction: `contact_info` (WhatsApp
    number + wa.me link), `disclaimer`, `official_notice`, error/suggestion
    prose, and the internal `_sub_block` annotation (S2 cross-family
    review, finding 2). Returns None when nothing price-shaped survives.

    The wire (measured on `PricingService.search_service`, and pinned by the
    real-service contract test in `test_wa_package_builder.py` — S2 re-verdict
    round, W114) carries per-category values in TWO shapes:
      - 2026 data: `{service_name: entry_dict}` — a dict keyed by the public
        service name (`filtered_results[category_name] = items` on the dict
        path of the scorer);
      - legacy list fixtures: `[entry_dict, ...]`.
    A dict whose values are dicts is a service map, never a single entry —
    the earlier draft read it as one entry and silently dropped every real
    2026 match (Codex re-verdict, blocker).
    """
    if not isinstance(raw, dict):
        return None
    results = raw.get("results")
    if not isinstance(results, dict) or not results:
        return None

    def _filter_entry(entry: Any) -> dict[str, Any] | None:
        if not isinstance(entry, dict):
            return None
        kept = {k: entry[k] for k in _PRICING_ENTRY_FIELDS if k in entry}
        return kept or None

    clean_results: dict[str, Any] = {}
    dropped_categories = 0
    for category, items in results.items():
        if isinstance(items, list):
            kept_items = [e for e in (_filter_entry(item) for item in items) if e]
            if kept_items:
                clean_results[str(category)] = kept_items
                continue
        elif isinstance(items, dict):
            kept_services = {}
            for service_name, entry in items.items():
                kept_entry = _filter_entry(entry)
                if kept_entry:
                    kept_services[str(service_name)] = kept_entry
            if kept_services:
                clean_results[str(category)] = kept_services
                continue
        dropped_categories += 1
    if dropped_categories:
        logger.info(
            "wa_package_builder: dropped %d pricing categor(ies) with no allowlisted entries",
            dropped_categories,
        )
    if not clean_results:
        return None
    return {"search_query": str(raw.get("search_query", "")), "results": clean_results}


def _cap_chunks(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Enforce the chunk-count and per-chunk-length hygiene caps, LOGGING every drop."""
    capped: list[dict[str, Any]] = []
    truncated_count = 0
    for chunk in chunks:
        text = chunk["text"]
        if len(text) > _MAX_CHUNK_CHARS:
            text = text[:_MAX_CHUNK_CHARS]
            truncated_count += 1
        capped.append({**chunk, "text": text})

    dropped_count = max(0, len(capped) - _MAX_CHUNKS)
    if dropped_count:
        logger.info(
            "wa_package_builder: dropping %d/%d chunks over the %d-chunk cap",
            dropped_count,
            len(capped),
            _MAX_CHUNKS,
        )
    if truncated_count:
        logger.info(
            "wa_package_builder: truncated %d chunk(s) over the %d-char cap",
            truncated_count,
            _MAX_CHUNK_CHARS,
        )
    return capped[:_MAX_CHUNKS]


def _canonical_wire(payload: dict[str, Any]) -> str:
    """The ONE serializer for the broker envelope — used by BOTH
    ``ContextPackage.wire_text()`` and ``_package_hash``, so the bytes on
    the wire and the bytes under the digest are the same function's output
    by construction (Codex S2 re-verdict r5, finding 1). `sort_keys=True`
    makes it independent of dict insertion order; compact `separators` plus
    `ensure_ascii=False` keep it deterministic for identical content."""
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _package_hash(
    history: list[dict[str, str]],
    chunks: list[dict[str, Any]],
    pricing_block: dict[str, Any] | None,
    persona_digest: str,
    evidence_inputs: dict[str, Any],
    thread_epoch: int,
) -> str:
    """Content-addressed sha256 hex digest over the 6 non-hash fields —
    digested over exactly ``_canonical_wire`` of them, i.e. exactly the
    string ``wire_text()`` later emits."""
    payload = {
        "history": history,
        "chunks": chunks,
        "pricing_block": pricing_block,
        "persona_digest": persona_digest,
        "evidence_inputs": evidence_inputs,
        "thread_epoch": thread_epoch,
    }
    return hashlib.sha256(_canonical_wire(payload).encode("utf-8")).hexdigest()


def effective_domain(query: str, plan: QueryPlan) -> QueryDomain:
    """The domain this pipeline actually treats `query` as.

    ONE authority (B2.5 PR-3, ruling d; round-1 review cure) for the single
    correction this pipeline ever applies to the planner's raw verdict: a
    plan classified `QueryDomain.GREETING` whose text `wa_greeting
    .match_greeting` does NOT recognize as a scripted greeting is not
    unbuildable — it is a real message the planner's cheap keyword
    heuristic mis-scored — and is treated as `QueryDomain.GENERAL` instead.
    Every other domain (including a TRUE greeting, which `build_context_package`
    already raises `PackageUnbuildable` for before this is ever consulted)
    passes through unchanged.

    Pure — no I/O, no mutation of `plan` — so both `build_context_package`
    and the `wa_package` router can call it and never disagree about which
    domain is "the" domain for a query: the router needs it to decide
    whether prefetching curated-QA evidence is worth the embedding+Qdrant
    cost (a GREETING that is about to build for real needs that evidence;
    one that is about to raise `PackageUnbuildable("greeting_domain")` does
    not), and duplicating the planner-domain check there previously passed
    the STALE `"greeting"` label into `curated_qa_grounding_block` for a
    disagreement query — which does not short-circuit on `"greeting"`
    (only on `"general"`/falsy) and so spent the exact embedding+Qdrant
    search the cost guard exists to avoid, on hits the domain gate then
    discarded anyway.
    """
    if plan.domain == QueryDomain.GREETING and match_greeting(query) is None:
        return QueryDomain.GENERAL
    return plan.domain


# A keyword alone can describe a secondary aspect of a different
# service. Pricing, classification codes and news retain their own routes.
PUBLIC_TOOL_DOMAINS = frozenset(
    {
        QueryDomain.GENERAL,
        QueryDomain.VISA,
        QueryDomain.COMPANY,
        QueryDomain.PROPERTY,
        QueryDomain.TAX,
    }
)


@dataclass(frozen=True)
class PublicEvidence:
    domain: QueryDomain
    chunks: list[dict[str, Any]]
    code_missing: bool


CuratedLookup = Callable[[], Coroutine[Any, Any, str]]


async def build_context_package(
    *,
    query: str,
    history: list[dict[str, str]],
    thread_epoch: int,
    retriever: Any,
    curated_qa_block: str | CuratedLookup = "",
    dlp: bool = False,
    conversation_style: str | None = None,
    confirmed_choice: str | None = None,
) -> ContextPackage:
    """Build the deterministic context package for the WA codex-route leg.

    Zero LLM calls anywhere in this function or its helpers (S2 acceptance
    criterion, spec §2.2) — see `test_codex_package_builder_invokes_zero_llms`.

    Args:
        query: The user's raw message text. Appended to the payload history
            as the final user turn (and therefore hashed) — the generator
            must receive the question it is answering, and two different
            questions over identical history must never share a
            `package_hash` (S2 cross-family review, finding 4).
        history: Up to 12 turns of `{"role", "content"}` conversation
            history (spec §2.2 "12-turn history") — SANITIZED here to
            exactly those two keys with capped lengths, extras dropped and
            logged (S2 cross-family review, findings 3+8).
        thread_epoch: The caller's monotonic thread-epoch counter, frozen
            into the package and re-verified unchanged at finalization
            (spec §2.3).
        retriever: A `SearchService`-shaped object exposing `hybrid_search`
            (see `_search_collection_chunks`).
        curated_qa_block: Pre-gated text or a deferred lookup, or "" for
            none. MUST come from `OrchestratorCore.curated_qa_grounding_block`
            (D3) — this function trusts the caller's domain/staleness gating
            and never re-derives it.
        dlp: G-P3 DLP gate. When True, every `history[i]["content"]`,
            `chunks[i]["text"]` AND `pricing_block["search_query"]` (M1 —
            the pricing lookup's own echo of the customer's raw query) is
            redacted (`wa_dlp.redact_package_fields`) BEFORE
            `evidence_inputs`/`package_hash` are computed, so the sealed
            package and its hash cover only the REDACTED content.
            `evidence_inputs["dlp"]` records whether this build asked for
            redaction, inside the hash domain. The codex-bound build path
            passes True; the Gemini leg never calls this function with
            dlp=True (default False preserves existing callers unchanged).

    Raises:
        PackageUnbuildable("greeting_domain"): `wa_greeting.match_greeting`
            recognizes this query as a scripted greeting turn (B2.5 PR-3,
            ruling d — the ONE authority for this decision, not the
            planner's `QueryDomain.GREETING`). The caller routes the row to
            the Gemini leg instead of borrowing an LLM planner into this
            path.
        PackageUnbuildable("human_handoff_domain"): `wa_human_handoff
            .match_human_request` recognizes this query as a request to
            reach a human (B2.5-2), checked THIRD, between greeting and
            identity (same order as `wa_codex_leg.py`) — the client gets a
            scripted confirmation and a human is notified, so building a
            retrieval package for it would only ever be discarded.
            `wa_codex_leg.py` already short-circuits before this call is
            ever made; this raise is the same authority's second line of
            defense for any other caller of this function.
        PackageUnbuildable("identity_domain"): `wa_identity
            .match_identity_question` recognizes this query as a scripted
            "who are you" turn (B2.5-1b), checked immediately after the
            greeting authority and by the same reasoning — a question about
            the assistant itself has no retrieval answer, so building a
            package for it would only ever reach the evidence gate's
            ABSTAIN. `wa_codex_leg.py` already short-circuits before this
            call is ever made; this raise is the same authority's second
            line of defense for any other caller of this function.
        PackageUnbuildable("no_collections"): the deterministic domain gate
            could not classify this query into a non-empty collection set.
        PackageUnbuildable("dlp_error"): the DLP redaction step raised
            (detector exception, or the fail-closed overflow guard when a
            single package would need more than `wa_dlp.MAX_PLACEHOLDERS`
            distinct redacted values) — fail-closed, never a partially
            redacted package (spec G-P3 rule 7).
    """
    if confirmed_choice:
        # A delivered price menu has a single authority. General search
        # would let unrelated fees into both the prompt and the price veto.
        sources = PublicEvidence(QueryDomain.PRICING, [], False)
    else:
        sources = await collect_evidence(
            query=query,
            history=history,
            retriever=retriever,
            curated_qa_block=curated_qa_block,
            dlp=dlp,
            conversation_style=conversation_style,
        )
    return seal_evidence(
        sources,
        user_query=query,
        history=history,
        thread_epoch=thread_epoch,
        dlp=dlp,
        conversation_style=conversation_style,
        confirmed_choice=confirmed_choice,
    )


async def collect_evidence(
    *,
    query: str,
    history: list[dict[str, str]],
    retriever: Any,
    curated_qa_block: str | CuratedLookup,
    dlp: bool,
    conversation_style: str | None,
) -> PublicEvidence:
    """Collect the original sources independently of any channel-level tool plan."""
    if match_greeting(query) is not None:
        raise PackageUnbuildable(reason="greeting_domain")
    if match_human_request(query) is not None:
        raise PackageUnbuildable(reason="human_handoff_domain")
    if match_identity_question(query) is not None:
        raise PackageUnbuildable(reason="identity_domain")
    user_query = query
    query = retrieval_query(user_query, history)
    plan = QueryPlanner().plan(query)
    corrected_domain = effective_domain(query, plan)
    if corrected_domain != plan.domain:
        # The planner called this GREETING (empty collections by design —
        # _DOMAIN_COLLECTIONS[QueryDomain.GREETING] == []) but `effective_domain`
        # (the ONE authority both this function and the wa_package router
        # defer to, B2.5 PR-3 ruling d / round-1 review cure) disagreed:
        # this is not a scripted greeting, it is a real message the
        # planner's cheap keyword heuristic mis-scored (too long, or
        # content the greeting matcher does not recognize). GREETING is no
        # longer an authority on its own past this point — build with
        # GENERAL's collections instead of raising. `plan` is a plain
        # (non-frozen) dataclass local to this call, so mutating it in
        # place is safe and keeps every downstream read of
        # `plan.domain`/`plan.collections` in this function (the
        # collection loop below, `evidence_inputs["domain"]`) consistent
        # with the corrected classification.
        plan.domain = corrected_domain
        plan.collections = list(_DOMAIN_COLLECTIONS[corrected_domain])
    if not plan.collections:
        raise PackageUnbuildable(reason="no_collections")

    # Dedup collections while preserving QueryPlanner's priority order.
    seen_collections: set[str] = set()
    ordered_collections: list[str] = []
    for collection in plan.collections:
        if collection not in seen_collections:
            seen_collections.add(collection)
            ordered_collections.append(collection)

    chunks: list[dict[str, Any]] = []
    code = wa_sources.requested_code(user_query) if conversation_style and dlp else None
    companion = None
    if code:
        for index in ("kbli_2025_final", "legal_unified_hybrid"):
            if index not in ordered_collections:
                ordered_collections.append(index)
    elif conversation_style and dlp and not plan.entities and query == user_query:
        companion = wa_sources.companion_index(user_query, plan.domain, history)

    async def supplement(collection: str) -> list[dict[str, Any]]:
        try:
            return await _search_collection_chunks(retriever, collection, query)
        except Exception:
            logger.info("wa_package_builder: supplemental evidence unavailable")
            return []

    # The planner selects a bounded set of collections. SearchService shares
    # their query embedding, and each lookup handles its own search failure.
    # Keep the tasks scoped to this build so cancellation stops all lookups.
    async with asyncio.TaskGroup() as group:
        vetted = group.create_task(curated_qa_block()) if callable(curated_qa_block) else None
        exact = group.create_task(wa_sources.exact_evidence(code)) if code else None
        extra = None
        if companion and companion[1] not in ordered_collections:
            # Same query and embedding as the primary searches. A previous
            # service may suggest an index, never change a search string.
            extra = group.create_task(supplement(companion[1]))
        searches = [
            group.create_task(
                _search_collection_chunks(
                    retriever,
                    collection,
                    query,
                    required_code=code if collection == "kbli_2025_final" else None,
                )
            )
            for collection in ordered_collections
        ]
        if extra:
            await asyncio.wait(searches)
            if not extra.done():
                await asyncio.wait([extra], timeout=0.2)
                if not extra.done():
                    extra.cancel()
    # Completion order must never affect which evidence survives the cap.
    if vetted is not None:
        curated_qa_block = vetted.result()
    if curated_qa_block:
        curated_chunk = {"collection": "curated_qa", "text": curated_qa_block, "score": 1.0}
        score_provenance.stamp(curated_chunk, score_provenance.CURATED_SYNTHETIC)
        chunks.append(curated_chunk)

    retrieved = [chunk for task in searches for chunk in task.result()]
    code_missing = False
    if code and exact:
        record = exact.result()
        indexed = [c for c in retrieved if c["collection"] == "kbli_2025_final"]
        if record:
            source = {"collection": "kbli_lookup", "text": record, "score": 1.0}
            score_provenance.stamp(source, score_provenance.CURATED_SYNTHETIC)
            chunks.insert(0, source)
        elif record is None and indexed:
            chunks.insert(0, max(indexed, key=lambda c: (float(c["score"]), c["text"])))
        else:
            # A company article or a quote cannot prove the identity of a
            # missing code. Keep both support and generation without evidence.
            code_missing = True
            chunks.clear()
            retrieved.clear()
        chunks = [c for c in chunks if wa_sources.same_or_general(c, code)]
        retrieved = [
            c
            for c in retrieved
            if c["collection"] != "kbli_2025_final" and wa_sources.same_or_general(c, code)
        ]
    # Deterministic total order BEFORE the cap (S2 cross-family review,
    # finding 6): QueryPlanner merges cross-domain collections through a
    # set, whose iteration order varies per process (PYTHONHASHSEED) — two
    # workers building the same turn must not disagree on which chunks
    # survive the cap, their order, or the resulting package_hash. Sorting
    # by (-score, collection, text) removes collection-arrival order from
    # the outcome entirely. The curated_qa chunk stays pinned first.
    retrieved.sort(key=lambda c: (-float(c["score"]), c["collection"], c["text"]))
    chunks.extend(retrieved)
    if companion and extra and not extra.cancelled() and len(chunks) < _MAX_CHUNKS:
        # Both an independent primary source and the candidate must mention
        # the same service. A stale topic alone cannot contribute a single hit.
        subject = companion[0]
        if any(wa_sources.corroborates(subject, c) for c in chunks):
            seen = {c["text"] for c in chunks}
            eligible = [
                c
                for c in extra.result()
                if c["text"] not in seen and wa_sources.corroborates(subject, c)
            ]
            if eligible:
                chunks.append(max(eligible, key=lambda c: (float(c["score"]), c["text"])))

    return PublicEvidence(plan.domain, _cap_chunks(chunks), code_missing)


def seal_evidence(
    sources: PublicEvidence,
    *,
    user_query: str,
    history: list[dict[str, str]],
    thread_epoch: int,
    dlp: bool,
    conversation_style: str | None,
    additional: list[dict[str, Any]] | None = None,
    confirmed_choice: str | None = None,
) -> ContextPackage:
    """Keep primary results first. All evidence must go through the same DLP, scoring and hash."""
    chunks = list(sources.chunks)
    if (
        additional
        and conversation_style
        and dlp
        and sources.domain in PUBLIC_TOOL_DOMAINS
        and not sources.code_missing
        and not catalogue_query(user_query)
    ):
        seen = {c["text"] for c in chunks}
        for hit in _cap_chunks(additional):
            if len(chunks) >= _MAX_CHUNKS:
                break
            if hit["text"] not in seen:
                chunks.append(hit)
                seen.add(hit["text"])
    pricing_block: dict[str, Any] | None = None
    if not sources.code_missing and (price_query := catalogue_query(user_query)):
        pricing_block = _sanitize_pricing_block(get_pricing_service().search_service(price_query))
        if confirmed_choice and not (conversation_style and dlp):
            pricing_block = None
        elif pricing_block and conversation_style and dlp:
            pricing_block = prices_for_stage(
                user_query, history, pricing_block, confirmed_choice=confirmed_choice
            )
        # AFTER `_cap_chunks`, deliberately, and it is the only chunk that
        # gets that: the price list must not compete with retrieved chunks
        # for one of the eight slots. Added before the cap it would be the
        # first thing dropped exactly when retrieval is rich — a cure that
        # vanishes silently is worse than no cure. The cost is one extra
        # chunk on pricing turns only, already length-capped by the helper.
        # Translate only an exact match using a fixed product label. The
        # English catalogue name alone can miss a localized stage query.
        label = stage_label(history, confirmed_choice) if confirmed_choice and pricing_block else ""
        _append_pricing_evidence_chunk(chunks, pricing_block, label=label, question=user_query)

    payload_history = _sanitize_history(history, user_query)

    # G-P3 DLP gate — runs AFTER chunks are capped and history sanitized,
    # BEFORE evidence_inputs/package_hash are computed: everything hashed
    # and sealed below is the REDACTED content, never the original (spec
    # rule: "package_hash computed over the REDACTED content"). Fail-closed
    # by construction — ANY exception from the redact step (detector bug,
    # or wa_dlp's own >MAX_PLACEHOLDERS overflow guard) becomes
    # PackageUnbuildable so the row falls off to the Gemini leg instead of
    # shipping a partially-redacted or unredacted package.
    #
    # M1 (Kimi adversarial review, verified): `pricing_block["search_query"]`
    # is the customer's RAW query, verbatim (pricing_service.py sets it from
    # the same `query` argument `_sanitize_pricing_block` keeps untouched) —
    # without threading it through the SAME redaction state as history, a
    # NIK in the query would be redacted in `history[-1]["content"]` but
    # ship unredacted a few keys over in `pricing_block.search_query`, into
    # both the wire and the hash. Passed into `redact_package_fields` so it
    # shares dedup/placeholder-numbering with the history copy of the same
    # string, then spliced back before hashing.
    reversal_map: dict[str, str] = {}
    if dlp:
        pricing_search_query = (
            pricing_block.get("search_query") if pricing_block is not None else None
        )
        try:
            dlp_result = redact_package_fields(payload_history, chunks, pricing_search_query)
        except Exception as exc:
            logger.info(
                "wa_package_builder: dlp redaction failed error=%s",
                type(exc).__name__,
            )
            raise PackageUnbuildable(reason="dlp_error") from exc
        payload_history = dlp_result.history
        chunks = dlp_result.chunks
        reversal_map = dlp_result.reversal_map
        if pricing_block is not None:
            pricing_block = {**pricing_block, "search_query": dlp_result.search_query}

    persona_digest = _build_persona_digest()
    if conversation_style is not None:
        persona_digest += "\n\n" + whatsapp_agent_instructions(conversation_style)
        guidance = action_guidance()
        persona_digest += guidance
        if guidance and dlp and individual_registration_online(user_query, history):
            persona_digest += registration_guidance()

    # B2.4 PR-2 (design B2-4-design.md §1.1 step 1, §2 item 3): the builder
    # no longer judges at all. The daemon judges the CLAIMED job with a
    # real Codex seat, BEFORE generating (§1.1 step 3) — consulting a judge
    # here, in-container, was rejected by ruling I96 regardless of `dlp`
    # (§1.4 "in-container judge ... rejected by I96"). `evaluate_support()`
    # itself is UNCHANGED and still imported by other callers (the B2.1
    # harness) — this function simply never calls it any more.
    #
    # Both scorer calls below are PURE (no I/O, no LLM) and run
    # unconditionally, regardless of `dlp`:
    #   - `evidence_score`/`abstain` keep the `support=None` "not consulted,
    #     no change" value — byte-identical to what a SUPPORTED verdict
    #     would produce (reasoning_utils.calculate_evidence_score L790),
    #     the only branch the daemon-side release ever reads.
    #   - `evidence_score_unsupported`/`abstain_unsupported` is the SAME
    #     sources/context/query scored as though the judge had already
    #     ruled NOT_SUPPORTED — the carrier `wa_codex_leg` reaches for
    #     whenever it must abstain (a real NOT_SUPPORTED/UNKNOWN verdict
    #     from the broker, or a package with no visible question) without
    #     ever recomputing the scorer itself.
    abstain_policy = build_abstain_policy(user_query)
    scorer_sources = [
        {
            "score": chunk["score"],
            "score_kind": score_provenance.kind_of(chunk),
            "score_raw": score_provenance.raw_of(chunk),
        }
        for chunk in chunks
    ]
    scorer_context = [chunk["text"] for chunk in chunks]
    evidence_score = calculate_evidence_score(
        sources=scorer_sources,
        context_gathered=scorer_context,
        query=user_query,
        support=None,
    )
    evidence_score_unsupported = calculate_evidence_score(
        sources=scorer_sources,
        context_gathered=scorer_context,
        query=user_query,
        support=SupportVerdict.NOT_SUPPORTED,
    )
    evidence_inputs: dict[str, Any] = {
        "evidence_score": evidence_score,
        "context_length": len(chunks),
        "domain": sources.domain.value,
        "label_threshold": abstain_policy.label_threshold,
        "abstain": abstain_policy.label_abstains(evidence_score),
        # Kimi-7 (MINOR): inside the hash domain by design — a future
        # caller that forgets `dlp=True` produces a package distinguishable
        # downstream (evidence_inputs is what finalize/consumers read out
        # of the sealed wire) instead of one indistinguishable from a
        # properly-redacted build.
        "dlp": dlp,
        # B2.4 PR-2: the judge moved to the daemon (design §1.1) — this
        # builder never consults it, so `support_verdict`/`support_votes`
        # always describe "not consulted here", and `support_judge` names
        # WHERE the verdict will actually come from instead of a dead
        # "absent" placeholder (nothing failed — the seat just hasn't run
        # yet).
        "support_verdict": None,
        "support_votes": [],
        "support_judge": "deferred:broker",
        "support_fallback_used": False,
        # B2.4 PR-2 additive pair: the pure NOT_SUPPORTED-scored carrier
        # `wa_codex_leg` uses for every abstain disposition (see above).
        "evidence_score_unsupported": evidence_score_unsupported,
        "abstain_unsupported": abstain_policy.label_abstains(evidence_score_unsupported),
    }

    package_hash = _package_hash(
        history=payload_history,
        chunks=chunks,
        pricing_block=pricing_block,
        persona_digest=persona_digest,
        evidence_inputs=evidence_inputs,
        thread_epoch=thread_epoch,
    )

    return ContextPackage(
        history=payload_history,
        chunks=chunks,
        pricing_block=pricing_block,
        persona_digest=persona_digest,
        evidence_inputs=evidence_inputs,
        thread_epoch=thread_epoch,
        package_hash=package_hash,
        reversal_map=reversal_map,
    )
