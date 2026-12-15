"""
Visa Subgraph for LangGraph KG

Handles KITAS, KITAP, and VITAS visa processing workflows.
Specialized subgraph for visa/immigration queries with domain-specific logic.

All nodes query the Knowledge Graph (kg_nodes/kg_edges) via asyncpg,
with hardcoded fallback only as safety net when KG data is absent.

Author: Nuzantara Team
Date: 2026-02-09
Updated: 2026-03-28 — wired all nodes to real KG queries (same pattern as kg_subgraph_company.py)
Reference: memory/langgraph-kg-evolution-plan.md (Phase 3)
"""

import logging
from typing import Any, TypedDict

import asyncpg
from langgraph.graph import END, StateGraph

logger = logging.getLogger(__name__)


# ============================================================================
# Visa-Specific State
# ============================================================================


class VisaState(TypedDict, total=False):
    """
    State for Visa Subgraph.

    Extends KGAgentState with visa-specific fields.
    """

    # Inherited from parent (KGAgentState)
    query: str
    user_context: dict
    current_entities: list[str]
    visited_entities: set[str]
    relationship_chains: list[list[dict]]
    workflow: dict | None

    # Visa-specific fields
    visa_type: str | None  # "kitas", "kitap", "vitas", "visa_on_arrival"
    purpose: str | None  # "work", "investment", "retirement", "family"
    employment_type: str | None  # "director", "employee", "shareholder"
    requires_rptka: bool  # Work permit
    sponsor_company: str | None  # PT PMA name
    duration_months: int | None
    visa_requirements: list[dict]
    kg_sources_used: int  # Track how many KG sources contributed


# ============================================================================
# Hardcoded Fallbacks (safety net when KG has no data)
# ============================================================================

_FALLBACK_REQUIREMENTS: dict[str, dict] = {
    "kitas": {
        "documents": [
            "Passport (valid for at least 6 months)",
            "Bank statement for the last 3 months",
            "Recent colour photo",
            "CV and travel itinerary",
            "The papers of your own case: see the official page of the visa code",
        ],
        "fees": {
            "PNBP": 3_500_000,
            "KITAS card": 1_055_000,
            "currency": "IDR",
        },
        "processing_time": "14-30 days after VITAS approval",
        "validity": "1-2 years (renewable)",
    },
    "kitap": {
        "documents": [
            "Passport",
            "Valid KITAS (3 consecutive years for work, religious work, investment and second home; none for family "
            "and repatriation)",
            "The papers of your own case: see the official KITAP page",
        ],
        "fees": {
            "PNBP": 8_000_000,
            "currency": "IDR",
        },
        "processing_time": "30-60 days",
        "validity": "5 years (renewable)",
    },
    "vitas": {
        "documents": [
            "Passport",
            "Sponsorship letter",
            "Proof of purpose",
        ],
        "fees": {
            "PNBP": 1_500_000,
            "currency": "IDR",
        },
        "processing_time": "7-14 days",
        "validity": "90 days to enter Indonesia",
    },
    "visa_on_arrival": {
        "documents": [
            "Passport (valid >6 months)",
            "Return ticket",
        ],
        "fees": {
            "PNBP": 500_000,
            "currency": "IDR",
        },
        "processing_time": "On arrival",
        "validity": "30 days (extendable once to 60 days total)",
    },
}

_FALLBACK_RPTKA_STEPS: list[str] = [
    "Submit the RPTKA application online on TKA Online",
    "Provide the reason, the position, the term and the Indonesian counterpart (pendamping), then the worker's "
    "documents with the number of the BPJS Ketenagakerjaan enrolment or of the insurance policy",
    "Pay DKPTKA (compensation fund) USD 100 per position per person per month, in advance for the whole term",
    "Obtain the RPTKA approval (Pengesahan RPTKA)",
    "Proceed to the E23 visa application at evisa.imigrasi.go.id",
]

_FALLBACK_DURATION_MONTHS: dict[str, int] = {
    "kitas": 12,
    "kitap": 60,
    "vitas": 2,
    "visa_on_arrival": 1,
}

# Map visa_type keywords to KG entity_type values
_VISA_TYPE_TO_ENTITY_TYPE: dict[str, str] = {
    "kitas": "kitas",
    "kitap": "kitap",
    "vitas": "vitas",
    "visa_on_arrival": "voa",
}


# ============================================================================
# Node 1: Identify Visa Type
# ============================================================================


async def identify_visa_type_node(
    state: VisaState,
    llm: Any,
    db_pool: asyncpg.Pool | None = None,
) -> VisaState:
    """
    Identify visa type from query and user context.

    Determines: KITAS, KITAP, VITAS, or Visa on Arrival based on:
    - Purpose (work -> KITAS, retirement -> KITAP, tourist -> VOA)
    - Duration (<60 days -> VOA, <1 year -> limited stay, >=1 year -> KITAS)
    - Employment status (director vs employee)
    - KG relationships (employment_type -> REQUIRES -> visa:kitas)

    Args:
        state: Current VisaState
        llm: LangChain LLM for reasoning
        db_pool: Optional PostgreSQL connection pool for KG lookup

    Returns:
        Updated state with visa_type identified
    """
    logger.info("🛂 [Visa Subgraph] Identifying visa type...")

    query = state["query"]
    query_lower = query.lower()

    # Identify visa type from query keywords
    if "kitas" in query_lower:
        visa_type = "kitas"
        purpose = "work"
    elif "kitap" in query_lower:
        visa_type = "kitap"
        purpose = "retirement" if "retire" in query_lower else "permanent_stay"
    elif "vitas" in query_lower or "social visit" in query_lower:
        visa_type = "vitas"
        purpose = "social_visit"
    elif "tourist" in query_lower or "visit" in query_lower:
        visa_type = "visa_on_arrival"
        purpose = "tourism"
    else:
        # Default based on work indicators
        if any(word in query_lower for word in ["work", "employ", "job", "chef", "manager"]):
            visa_type = "kitas"
            purpose = "work"
        else:
            visa_type = "vitas"
            purpose = "social_visit"

    # Identify employment type
    employment_type = None
    if "director" in query_lower or "commissaris" in query_lower:
        employment_type = "director"
    elif "employee" in query_lower or "staff" in query_lower or "chef" in query_lower:
        employment_type = "employee"
    elif "shareholder" in query_lower or "investor" in query_lower:
        employment_type = "shareholder"

    # KG lookup: check if employment type or purpose REQUIRES a specific visa
    if db_pool and employment_type:
        try:
            async with db_pool.acquire() as conn:
                kg_visa = await conn.fetchval(
                    """
                    SELECT e.target_entity_id
                    FROM kg_edges e
                    WHERE e.source_entity_id = $1
                      AND e.relationship_type = 'REQUIRES'
                      AND e.target_entity_id LIKE 'visa:%'
                    LIMIT 1
                    """,
                    f"employment:{employment_type}",
                )
                if kg_visa:
                    # e.g. "visa:kitas" -> "kitas"
                    kg_visa_type = kg_visa.split(":")[-1] if ":" in kg_visa else kg_visa
                    if kg_visa_type in _VISA_TYPE_TO_ENTITY_TYPE:
                        visa_type = kg_visa_type
                        logger.info(
                            "✅ [Visa Subgraph] KG override: employment:%s REQUIRES %s",
                            employment_type,
                            kg_visa_type,
                        )
        except Exception as e:
            logger.warning("⚠️ [Visa Subgraph] KG employment lookup failed: %s", e)

    state["visa_type"] = visa_type
    state["purpose"] = purpose
    state["employment_type"] = employment_type

    # RPTKA required for work visas
    state["requires_rptka"] = visa_type == "kitas" and purpose == "work"

    logger.info(
        f"✅ [Visa Subgraph] Identified: {visa_type}, purpose: {purpose}, "
        f"employment: {employment_type}, RPTKA: {state['requires_rptka']}",
    )

    return state


# ============================================================================
# Node 2: Check RPTKA Requirements
# ============================================================================


async def check_rptka_requirements_node(state: VisaState, db_pool: asyncpg.Pool) -> VisaState:
    """
    Check RPTKA (Rencana Penggunaan Tenaga Kerja Asing) requirements.

    For work visas, RPTKA is required before KITAS application (exempt: a director or
    commissioner whose shareholding meets the investment rules — PP 34/2021 art. 19(1)(a)).
    Queries KG for RPTKA requirements via kg_nodes/kg_edges.

    Args:
        state: Current VisaState
        db_pool: PostgreSQL connection pool

    Returns:
        Updated state with RPTKA requirements
    """
    logger.info("📋 [Visa Subgraph] Checking RPTKA requirements...")

    if not state.get("requires_rptka"):
        logger.info("⏭️ [Visa Subgraph] RPTKA not required, skipping")
        return state

    rptka_steps: list[str] = []
    # PP 34/2021 art. 13(2) and 14(4).
    rptka_duration: str = (
        "The law gives the Ministry 2 working days to issue the result on the plan and 2 to check "
        "the worker's data; it states no total time"
    )
    # PP 34/2021 art. 17(1)-(3).
    rptka_validity: str = (
        "Up to 6 months, not extendable, for temporary work; up to 2 years, extendable, "
        "for work over 6 months; up to 5 years, extendable, only in a special economic zone"
    )
    kg_sources = 0

    try:
        async with db_pool.acquire() as conn:
            # Query 1: Get RPTKA node properties directly
            rptka_node = await conn.fetchrow(
                """
                SELECT entity_id, name, properties
                FROM kg_nodes
                WHERE entity_type IN ('rptka', 'imta')
                LIMIT 1
                """,
            )
            if rptka_node:
                props = rptka_node.get("properties") or {}
                if isinstance(props, dict):
                    if props.get("duration"):
                        rptka_duration = props["duration"]
                    if props.get("validity"):
                        rptka_validity = props["validity"]
                kg_sources += 1

            # Query 2: Get requirements via REQUIRES edges pointing to/from RPTKA
            rows = await conn.fetch(
                """
                SELECT DISTINCT
                    COALESCE(e.properties->>'description', n_target.name) AS req,
                    e.properties->>'duration' AS dur,
                    e.properties->>'validity' AS val
                FROM kg_edges e
                JOIN kg_nodes n_source ON e.source_entity_id = n_source.entity_id
                JOIN kg_nodes n_target ON e.target_entity_id = n_target.entity_id
                WHERE (n_source.entity_type IN ('rptka', 'imta')
                       OR n_target.entity_type IN ('rptka', 'imta'))
                  AND e.relationship_type IN ('REQUIRES', 'PREREQUISITE_FOR', 'DEPENDS_ON')
                LIMIT 20
                """,
            )
            for row in rows:
                if row["req"]:
                    rptka_steps.append(row["req"])
                if row["dur"]:
                    rptka_duration = row["dur"]
                if row["val"]:
                    rptka_validity = row["val"]

            if rows:
                kg_sources += 1

    except Exception as e:
        logger.warning("⚠️ [Visa Subgraph] KG RPTKA query failed, using fallback: %s", e)

    # Fallback if KG has no RPTKA data
    if not rptka_steps:
        rptka_steps = list(_FALLBACK_RPTKA_STEPS)
        logger.info("📌 [Visa Subgraph] Using fallback RPTKA steps (KG had no data)")
    else:
        logger.info(f"✅ [Visa Subgraph] Got {len(rptka_steps)} RPTKA steps from KG")

    rptka_req = {
        "requirement_type": "rptka",
        "description": "Work Permit for Foreign Workers",
        "steps": rptka_steps,
        "duration": rptka_duration,
        "validity": rptka_validity,
        "renewal": "Can be extended before expiry",
        # PP 34/2021 art. 19(1)(a); the shareholding criteria are those of the
        # investment rules (Permenaker 8/2021 art. 31(1)).
        "exemption": "A director or commissioner whose shareholding meets the investment rules, "
        "or a shareholder as the law provides, needs no RPTKA (PP 34/2021 art. 19(1)(a))",
    }

    state.setdefault("visa_requirements", []).append(rptka_req)
    state["kg_sources_used"] = state.get("kg_sources_used", 0) + kg_sources

    logger.info("✅ [Visa Subgraph] RPTKA requirements added")

    return state


# ============================================================================
# Node 3: Get Visa Requirements
# ============================================================================


async def get_visa_requirements_node(state: VisaState, db_pool: asyncpg.Pool) -> VisaState:
    """
    Get specific visa requirements based on visa type.

    Queries KG for documents, fees, and processing time via kg_nodes/kg_edges.
    Falls back to hardcoded data only when KG returns no results.

    Args:
        state: Current VisaState
        db_pool: PostgreSQL connection pool

    Returns:
        Updated state with visa requirements
    """
    logger.info("📄 [Visa Subgraph] Getting visa requirements...")

    visa_type = state.get("visa_type", "unknown")
    entity_type = _VISA_TYPE_TO_ENTITY_TYPE.get(visa_type, visa_type)
    requirements: dict = {}
    kg_sources = 0

    try:
        async with db_pool.acquire() as conn:
            # Query 1: Get visa node properties (documents, validity, processing_time)
            visa_node = await conn.fetchrow(
                """
                SELECT entity_id, name, properties
                FROM kg_nodes
                WHERE entity_type = $1
                LIMIT 1
                """,
                entity_type,
            )

            if visa_node:
                props = visa_node.get("properties") or {}
                if isinstance(props, dict):
                    if props.get("documents"):
                        requirements["documents"] = props["documents"]
                    if props.get("processing_time"):
                        requirements["processing_time"] = props["processing_time"]
                    if props.get("validity"):
                        requirements["validity"] = props["validity"]
                kg_sources += 1
                logger.info(
                    "✅ [Visa Subgraph] Got node properties for %s from KG",
                    entity_type,
                )

            # Query 2: Get REQUIRES edges (required documents/permits)
            req_rows = await conn.fetch(
                """
                SELECT n_target.name, n_target.entity_type,
                       n_target.properties
                FROM kg_edges e
                JOIN kg_nodes n_target ON e.target_entity_id = n_target.entity_id
                WHERE e.source_entity_id LIKE $1
                  AND e.relationship_type = 'REQUIRES'
                LIMIT 20
                """,
                f"{entity_type}:%",
            )

            if req_rows:
                kg_documents = [
                    row["name"]
                    for row in req_rows
                    if row["name"] and row.get("entity_type") in ("dokumen", "document")
                ]
                if kg_documents:
                    requirements.setdefault("documents", []).extend(kg_documents)
                kg_sources += 1

            # Query 3: Get HAS_FEE edges (government fees)
            fee_rows = await conn.fetch(
                """
                SELECT n_target.name,
                       n_target.properties->>'amount' AS amount,
                       n_target.properties->>'currency' AS currency,
                       e.properties->>'description' AS fee_desc
                FROM kg_edges e
                JOIN kg_nodes n_target ON e.target_entity_id = n_target.entity_id
                WHERE e.source_entity_id LIKE $1
                  AND e.relationship_type = 'HAS_FEE'
                LIMIT 10
                """,
                f"{entity_type}:%",
            )

            if fee_rows:
                fees: dict[str, Any] = {"currency": "IDR"}
                for row in fee_rows:
                    fee_name = row.get("fee_desc") or row.get("name") or "PNBP"
                    amount = row.get("amount")
                    if amount:
                        try:
                            fees[fee_name] = int(float(amount))
                        except (ValueError, TypeError):
                            fees[fee_name] = amount
                if len(fees) > 1:  # more than just "currency"
                    requirements["fees"] = fees
                    kg_sources += 1

            # Query 4: Get HAS_DURATION/HAS_VALIDITY edges
            dur_row = await conn.fetchrow(
                """
                SELECT e.properties->>'description' AS dur_desc,
                       n_target.name AS dur_name
                FROM kg_edges e
                JOIN kg_nodes n_target ON e.target_entity_id = n_target.entity_id
                WHERE e.source_entity_id LIKE $1
                  AND e.relationship_type IN ('HAS_DURATION', 'HAS_VALIDITY')
                LIMIT 1
                """,
                f"{entity_type}:%",
            )

            if dur_row:
                validity = dur_row.get("dur_desc") or dur_row.get("dur_name")
                if validity:
                    requirements["validity"] = validity

    except Exception as e:
        logger.warning("⚠️ [Visa Subgraph] KG visa requirements query failed: %s", e)

    # Fallback: fill missing fields from hardcoded data
    fallback = _FALLBACK_REQUIREMENTS.get(visa_type, {})
    if not requirements.get("documents"):
        requirements["documents"] = fallback.get("documents", [])
        if requirements["documents"]:
            logger.info("📌 [Visa Subgraph] Using fallback documents (KG had none)")
    if not requirements.get("fees"):
        requirements["fees"] = fallback.get("fees", {})
        if requirements["fees"]:
            logger.info("📌 [Visa Subgraph] Using fallback fees (KG had none)")
    if not requirements.get("processing_time"):
        requirements["processing_time"] = fallback.get("processing_time", "Unknown")
    if not requirements.get("validity"):
        requirements["validity"] = fallback.get("validity", "Unknown")

    state.setdefault("visa_requirements", []).append(
        {
            "requirement_type": "visa_documents_and_fees",
            "visa_type": visa_type,
            "details": requirements,
        },
    )

    state["duration_months"] = _FALLBACK_DURATION_MONTHS.get(visa_type, 12)
    state["kg_sources_used"] = state.get("kg_sources_used", 0) + kg_sources

    logger.info(
        "✅ [Visa Subgraph] Requirements added for %s (KG sources: %s)",
        visa_type,
        kg_sources,
    )

    return state


# ============================================================================
# Node 4: Synthesize Visa Workflow
# ============================================================================

_VISA_LABELS: dict[str, str] = {
    "kitas": "KITAS",
    "kitap": "KITAP",
    "vitas": "Visa",
    "visa_on_arrival": "Visa on arrival",
}


def _official_steps(visa_type: str) -> list[tuple[str, str]]:
    """(entity_id, text) of each step, as imigrasi.go.id states them (pages read 2026-12-16).

    KITAS: the pages E23, E28A, E30A, E30B, E31A to E31J, E33, E33E, E33F, E33G. KITAP and change of status:
    /id/saat-berada-di-indonesia. The steps of a KITAS are the same for every question and say who each one is
    for: the words of a question do not tell for sure whether the KITAS is for work ("KITAS for me and my wife").
    The first step rests on the law, not on the pages: PP 34/2021 art. 6(1) asks the approved plan of every
    employer of a foreign worker and art. 19(1) names the exemptions. No processing time: it differs from page
    to page.
    """
    if visa_type == "kitap":
        return [
            (
                "kitap_conditions",
                "Check on the official KITAP page the conditions of your case: work, religious work, "
                "investment, family, repatriation or second home",
            ),
            (
                "kitap_status_change",
                "Apply in Indonesia for the change of status from KITAS to KITAP, before the KITAS ends",
            ),
        ]
    if visa_type == "kitas":
        return [
            (
                "work_permit",
                "Only for a KITAS to work, for example for an employer (E23), as a commissioner or director (E25A, E25B), as "
                "crew (E26) or as a religious worker (E27). The employer first gets the approval of its foreign "
                "worker plan (RPTKA) from the Ministry of Manpower. The law exempts a director or commissioner "
                "whose shareholding meets the investment rules and a few other cases (PP 34/2021 art. 19(1)). The "
                "pages of the family, investor, study, second home, retirement and remote work visas do not ask "
                "for it",
            ),
            (
                "evisa_kitas",
                "Apply for the visa online at evisa.imigrasi.go.id; where the code has an official page, it "
                "says whether the sponsor applies or you do",
            ),
            ("kitas_entry", "Enter Indonesia within 90 days from the issue of the visa"),
            (
                "kitas_issued",
                "The KITAS and the re-entry permit are issued automatically when the immigration officer lets you in",
            ),
            (
                "kitas_from_visit",
                "Already in Indonesia on a visit visa: for some activities (among them work, investment, family, "
                "study and second home) the visit permit can be changed to a KITAS there, instead of a new visa. "
                "Not directly from a visa on arrival or a visa-free entry; from a visa on arrival the way is the "
                "transition permit (Izin Tinggal Kunjungan dalam rangka Peralihan), which can then be changed "
                "to a KITAS",
            ),
        ]
    if visa_type == "visa_on_arrival":
        return [("visa_on_arrival_entry", "Enter Indonesia with the visa on arrival")]
    return [(f"{visa_type}_entry", "Enter Indonesia with the visa you were given")]


async def synthesize_visa_workflow_node(state: VisaState) -> VisaState:
    """
    Synthesize visa application workflow from collected information.

    The steps are those of the official pages (see ``_official_steps``).

    Args:
        state: Current VisaState

    Returns:
        Updated state with workflow synthesized
    """
    logger.info("📋 [Visa Subgraph] Synthesizing visa workflow...")

    visa_type = state.get("visa_type", "unknown")

    steps = [
        {"step": number, "action": action, "entity_id": entity_id, "details": {}}
        for number, (entity_id, action) in enumerate(_official_steps(visa_type), 1)
    ]

    from dataclasses import asdict

    from backend.services.rag.confidence import calculate_subgraph_confidence

    # All nodes now query KG — has_db_validation reflects actual KG usage
    kg_sources = state.get("kg_sources_used", 0)
    has_db = kg_sources > 0

    breakdown = calculate_subgraph_confidence(
        workflow_source="visa_subgraph",
        steps_count=len(steps),
        has_db_validation=has_db,
        unique_sources=max(1, kg_sources),
    )

    workflow = {
        "id": f"visa_processing:{visa_type}",
        "type": "visa_processing",
        "name": f"{_VISA_LABELS.get(visa_type, 'Visa')}: how to get it",
        "steps": steps,
        "source": "visa_subgraph",
        "confidence": breakdown.overall,
        "confidence_breakdown": asdict(breakdown),
    }

    state["workflow"] = workflow

    logger.info(
        f"✅ [Visa Subgraph] Workflow synthesized with {len(steps)} steps "
        f"(confidence: {breakdown.overall}, KG sources: {kg_sources})",
    )

    return state


# ============================================================================
# Subgraph Construction
# ============================================================================


def build_visa_subgraph(db_pool: asyncpg.Pool, llm: Any) -> StateGraph:
    """
    Build Visa Subgraph.

    Flow:
    1. identify_visa_type (+ KG lookup for employment->visa mapping)
    2. check_rptka_requirements (KG query on rptka/imta nodes+edges)
    3. get_visa_requirements (KG query on visa nodes + REQUIRES/HAS_FEE/HAS_DURATION)
    4. synthesize_visa_workflow -> END

    Args:
        db_pool: PostgreSQL connection pool
        llm: LangChain LLM for reasoning

    Returns:
        Compiled StateGraph for visa processing
    """
    logger.info("🏗️ [Visa Subgraph] Building visa subgraph...")

    subgraph = StateGraph(VisaState)

    # Async closures (lambdas can't be async, causing coroutine-instead-of-dict errors)
    async def _identify(state: dict) -> Any:
        return await identify_visa_type_node(state, llm, db_pool)

    async def _check_rptka(state: dict) -> Any:
        return await check_rptka_requirements_node(state, db_pool)

    async def _get_requirements(state: dict) -> Any:
        return await get_visa_requirements_node(state, db_pool)

    async def _synthesize(state: dict) -> Any:
        return await synthesize_visa_workflow_node(state)

    # Add nodes
    subgraph.add_node("identify_visa_type", _identify)
    subgraph.add_node("check_rptka_requirements", _check_rptka)
    subgraph.add_node("get_visa_requirements", _get_requirements)
    subgraph.add_node("synthesize_visa_workflow", _synthesize)

    # Set entry point
    subgraph.set_entry_point("identify_visa_type")

    # Add edges
    subgraph.add_edge("identify_visa_type", "check_rptka_requirements")
    subgraph.add_edge("check_rptka_requirements", "get_visa_requirements")
    subgraph.add_edge("get_visa_requirements", "synthesize_visa_workflow")
    subgraph.add_edge("synthesize_visa_workflow", END)

    logger.info("✅ [Visa Subgraph] Subgraph built with 4 nodes")

    return subgraph
