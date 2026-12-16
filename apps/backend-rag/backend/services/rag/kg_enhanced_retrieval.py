"""
Knowledge Graph Enhanced Retrieval Service

Enhances RAG retrieval by:
1. Extracting entities from user query
2. Finding related entities in KG (1-2 hops)
3. Retrieving source chunks linked to those entities
4. Augmenting context with structured graph knowledge
5. Matching golden routes for common business queries
"""

import logging
import re
from dataclasses import dataclass, field

import asyncpg

logger = logging.getLogger(__name__)


@dataclass
class GoldenRoute:
    """Pre-computed path for common business scenarios"""

    route_id: str
    name: str
    description: str
    path: list[str]
    key_conditions: list[str] = field(default_factory=list)
    estimated_timeline_months: float | None = None
    estimated_cost_range_usd: tuple[int, int] | None = None


@dataclass
class KGContext:
    """Context from Knowledge Graph for RAG augmentation"""

    entities_found: list[dict]
    relationships: list[dict]
    source_chunk_ids: list[str]
    graph_summary: str
    confidence: float
    golden_route: GoldenRoute | None = None


class KGEnhancedRetrieval:
    """
    Service for KG-enhanced RAG retrieval.

    Usage in orchestrator:
        kg_context = await kg_retrieval.get_context_for_query(query)
        # Add kg_context.graph_summary to system prompt
        # Use kg_context.source_chunk_ids for chunk retrieval
    """

    # Common Indonesian legal/business entity patterns
    # Expanded Dec 2025 for better KG coverage
    ENTITY_PATTERNS = [
        # === LAWS AND REGULATIONS ===
        (r"UU\s*(?:No\.?\s*)?\d+(?:\s*(?:Tahun|/)?\s*\d{4})?", "undang_undang"),
        (r"PP\s*(?:No\.?\s*)?\d+(?:\s*(?:Tahun|/)?\s*\d{4})?", "peraturan_pemerintah"),
        (r"Perpres\s*(?:No\.?\s*)?\d+", "perpres"),
        (r"Permen\s*(?:No\.?\s*)?\d+", "permen"),
        (r"Perda\s*(?:No\.?\s*)?\d+", "perda"),
        (r"Perka\s*(?:No\.?\s*)?\d+", "perka"),  # Peraturan Kepala
        (r"Keppres\s*(?:No\.?\s*)?\d+", "keppres"),  # Keputusan Presiden
        (r"Kepmen\s*(?:No\.?\s*)?\d+", "kepmen"),  # Keputusan Menteri
        (r"Pasal\s+\d+", "pasal"),  # Article references
        # === BUSINESS CODES ===
        (r"KBLI\s*\d{5}", "kbli"),
        (r"NIB(?:\s*\d+)?", "nib"),
        # === COMPANY TYPES ===
        (r"PT\s+PMA", "pt_pma"),
        (r"PT\s+PMDN", "pt_pmdn"),
        (r"PT\s+Perorangan", "pt_perorangan"),
        (r"(?:perusahaan|company)\s+(?:asing|foreign)", "pt_pma"),
        (r"(?:CV|Firma|Koperasi|Yayasan)", "badan_usaha"),
        (r"badan\s+hukum", "badan_hukum"),
        # === PERMITS AND LICENSES ===
        (r"OSS", "oss"),
        (r"SIUP", "siup"),
        (r"TDP", "tdp"),
        (r"NPWP", "npwp"),
        (r"IMB", "imb"),  # Izin Mendirikan Bangunan
        (r"AMDAL", "amdal"),  # Analisis Dampak Lingkungan
        (r"izin\s+(?:usaha|lokasi|lingkungan|prinsip)", "izin_usaha"),
        (r"izin\s+tinggal", "izin_tinggal"),
        (r"sertifikat\s+standar", "sertifikat"),
        # === VISAS AND IMMIGRATION ===
        (r"KITAS", "kitas"),
        (r"KITAP", "kitap"),
        (r"VITAS", "vitas"),
        (r"E-?VISA", "evisa"),
        (r"ITAS", "kitas"),  # Without K prefix
        (r"(?:visa\s+)?(?:kerja|work)", "kitas"),
        (r"RPTKA", "rptka"),
        (r"IMTA", "imta"),
        (r"TKA", "tka"),  # Tenaga Kerja Asing
        (r"tenaga\s+kerja\s+asing", "tka"),
        (r"imigrasi", "imigrasi"),
        (r"paspor", "paspor"),
        # === TAX TYPES ===
        (r"PPh\s*(?:Pasal\s*)?\d+", "pph"),
        (r"PPh\s*21", "pph_21"),
        (r"PPh\s*23", "pph_23"),
        (r"PPh\s*25", "pph_25"),
        (r"PPh\s*29", "pph_29"),
        (r"PPN", "ppn"),
        (r"PBB", "pbb"),
        (r"Bea\s+Materai", "bea_materai"),
        (r"pajak\s+(?:penghasilan|pertambahan)", "tax"),
        (r"faktur\s+pajak", "faktur_pajak"),
        (r"SPT", "spt"),
        # === PROCEDURES ===
        (r"pendaftaran", "pendaftaran"),
        (r"permohonan", "permohonan"),
        (r"perpanjangan", "perpanjangan"),
        (r"pencabutan", "pencabutan"),
        (r"perubahan", "perubahan"),
        # === SANCTIONS ===
        (r"sanksi\s+(?:administratif|pidana)", "sanksi"),
        (r"denda", "denda"),
        # === COSTS AND FEES ===
        (r"biaya", "biaya"),
        (r"tarif", "biaya"),
        (r"retribusi", "biaya"),
        (r"(?:Rp\.?\s*)?[\d.,]+(?:\s*(?:juta|ribu|miliar))?", "amount"),  # Money amounts
        # === TIME PERIODS ===
        (r"\d+\s*(?:hari|bulan|tahun)", "jangka_waktu"),
        (r"jangka\s+waktu", "jangka_waktu"),
    ]

    def __init__(self, db_pool: asyncpg.Pool) -> None:
        """
        Initialize KG Enhanced Retrieval.

        Args:
            db_pool: Database connection pool
        """
        self.db_pool = db_pool
        logger.info("KGEnhancedRetrieval initialized")

    def extract_entities_from_query(self, query: str) -> list[tuple[str, str]]:
        """
        Extract potential entity mentions from user query.

        Returns:
            List of (mention, entity_type) tuples
        """
        entities = []
        query_upper = query.upper()

        for pattern, entity_type in self.ENTITY_PATTERNS:
            matches = re.finditer(pattern, query_upper, re.IGNORECASE)
            for match in matches:
                mention = match.group(0).strip()
                entities.append((mention, entity_type))

        # Deduplicate while preserving order
        seen = set()
        unique_entities = []
        for e in entities:
            if e[0] not in seen:
                seen.add(e[0])
                unique_entities.append(e)

        return unique_entities

    async def find_kg_entities(
        self,
        mentions: list[tuple[str, str]],
        limit_per_mention: int = 3,
    ) -> list[dict]:
        """
        Find KG entities matching the extracted mentions.

        Uses fuzzy matching on entity name.
        """
        if not mentions:
            return []

        found_entities = []

        async with self.db_pool.acquire() as conn:
            for mention, entity_type in mentions:
                # Normalize mention for search
                # SECURITY: Sanitize SQL wildcards to prevent injection/unexpected behavior
                search_term = self._sanitize_search_term(mention)

                # Search by name similarity and optionally by type
                rows = await conn.fetch(
                    """
                    SELECT entity_id, entity_type, name, confidence,
                           source_chunk_ids
                    FROM kg_nodes
                    WHERE LOWER(name) LIKE $1
                       OR entity_type = $2
                    ORDER BY confidence DESC
                    LIMIT $3
                """,
                    f"%{search_term}%",
                    entity_type,
                    limit_per_mention,
                )

                for row in rows:
                    entity = dict(row)
                    entity["matched_mention"] = mention
                    found_entities.append(entity)

        return found_entities

    async def get_related_entities(
        self,
        entity_ids: list[str],
        max_depth: int = 2,
        limit: int = 20,
    ) -> tuple[list[dict], list[dict]]:
        """
        Get entities related to the given entities via KG edges.

        Uses a recursive CTE for efficient multi-hop traversal in a single SQL query.
        Tested on production (114k nodes): 2-hop ~100-250ms, 3-hop safe on moderate nodes.
        Auto-downgrades to 2-hop for highly-connected seeds (>500 edges).

        Returns:
            Tuple of (related_entities, relationships)
        """
        if not entity_ids:
            return [], []

        # Cap depth to prevent runaway queries
        max_depth = min(max_depth, 3)

        async with self.db_pool.acquire() as conn:
            # Guard: check seed connectivity, downgrade depth for super-hubs
            if max_depth > 2:
                edge_count = await conn.fetchval(
                    """
                    SELECT COUNT(*) FROM kg_edges
                    WHERE source_entity_id = ANY($1) OR target_entity_id = ANY($1)
                    """,
                    entity_ids,
                )
                if edge_count > 500:
                    max_depth = 2
                    logger.info("KG traversal: seed has %s edges, downgrading to 2-hop", edge_count)

            # Single recursive CTE with directional join
            edges = await conn.fetch(
                """
                WITH RECURSIVE traversal AS (
                    SELECT e.relationship_id, e.source_entity_id, e.target_entity_id,
                           e.relationship_type, e.confidence, e.source_chunk_ids,
                           1 AS depth
                    FROM kg_edges e
                    WHERE e.source_entity_id = ANY($1) OR e.target_entity_id = ANY($1)

                    UNION ALL

                    SELECT e.relationship_id, e.source_entity_id, e.target_entity_id,
                           e.relationship_type, e.confidence, e.source_chunk_ids,
                           t.depth + 1
                    FROM kg_edges e
                    JOIN traversal t ON (
                        e.source_entity_id = t.target_entity_id
                        OR e.target_entity_id = t.source_entity_id
                    )
                    WHERE t.depth < $2
                )
                SELECT DISTINCT ON (tr.relationship_id)
                       tr.relationship_id, tr.source_entity_id, tr.target_entity_id,
                       tr.relationship_type, tr.confidence, tr.source_chunk_ids,
                       s.name as source_name, s.entity_type as source_type,
                       t.name as target_name, t.entity_type as target_type
                FROM traversal tr
                JOIN kg_nodes s ON tr.source_entity_id = s.entity_id
                JOIN kg_nodes t ON tr.target_entity_id = t.entity_id
                ORDER BY tr.relationship_id, tr.confidence DESC
                LIMIT $3
                """,
                entity_ids,
                max_depth,
                limit,
            )

            relationships = [dict(edge) for edge in edges]

            # Collect all discovered entity IDs
            visited_entity_ids = set(entity_ids)
            for edge_dict in relationships:
                visited_entity_ids.add(edge_dict["source_entity_id"])
                visited_entity_ids.add(edge_dict["target_entity_id"])

            # Fetch details of related entities (excluding seeds)
            new_ids = list(visited_entity_ids - set(entity_ids))
            related_entities = []
            if new_ids:
                rows = await conn.fetch(
                    """
                    SELECT entity_id, entity_type, name, confidence, source_chunk_ids
                    FROM kg_nodes
                    WHERE entity_id = ANY($1)
                    """,
                    new_ids,
                )
                related_entities = [dict(r) for r in rows]

        return related_entities, relationships

    def _sanitize_search_term(self, mention: str) -> str:
        r"""
        Sanitize mention for SQL LIKE query.

        Removes SQL wildcard characters (%, _, \) that could cause:
        - SQL injection risks
        - Unexpected wildcard matching behavior

        Args:
            mention: Raw entity mention from query

        Returns:
            Sanitized search term safe for SQL LIKE
        """
        import re

        # Remove SQL wildcard chars and normalize
        cleaned = re.sub(r"[%_\\]", "", mention)
        return cleaned.replace(".", "").replace(" ", "%").lower()

    async def get_source_chunks(self, entity_ids: list[str]) -> list[str]:
        """
        Get all source chunk IDs linked to the given entities.
        """
        if not entity_ids:
            return []

        chunk_ids = set()

        async with self.db_pool.acquire() as conn:
            # Get chunks from entities
            rows = await conn.fetch(
                """
                SELECT source_chunk_ids
                FROM kg_nodes
                WHERE entity_id = ANY($1) AND source_chunk_ids IS NOT NULL
            """,
                entity_ids,
            )

            for row in rows:
                if row["source_chunk_ids"]:
                    chunk_ids.update(row["source_chunk_ids"])

            # Get chunks from relationships
            rows = await conn.fetch(
                """
                SELECT source_chunk_ids
                FROM kg_edges
                WHERE (source_entity_id = ANY($1) OR target_entity_id = ANY($1))
                  AND source_chunk_ids IS NOT NULL
            """,
                entity_ids,
            )

            for row in rows:
                if row["source_chunk_ids"]:
                    chunk_ids.update(row["source_chunk_ids"])

        return list(chunk_ids)

    # Golden route patterns for common business scenarios
    GOLDEN_ROUTES = {
        "pt_pma_setup": GoldenRoute(
            route_id="pt_pma_setup",
            name="PT PMA Company Setup",
            description="Complete process to establish a foreign-owned company in Indonesia",
            path=[
                "Choose business sector (check DNI/Positive List)",
                "Prepare documents (passport, domicile letter)",
                "Reserve company name via AHU Online",
                "Obtain NIB via OSS (Online Single Submission)",
                "Apply for business licenses (SIUP, etc.)",
                "Open bank account",
                "Register for taxes (NPWP)",
            ],
            key_conditions=[
                "Minimum placed/paid-up capital: IDR 2.5 billion per limited company, unless sector rules say otherwise (Permen Investasi/BKPM 5/2025, Article 26)",
                "Minimum total investment value: more than IDR 10 billion under its per-KBLI/location rules and exceptions; IDR 10 billion is not paid-up capital",
                "Foreign ownership limits apply per sector",
            ],
            estimated_timeline_months=0.5,  # Starting from 2 weeks
            estimated_cost_range_usd=None,  # Usare PricingTool per prezzi reali
        ),
        "kitas_work": GoldenRoute(
            route_id="kitas_work",
            name="Work KITAS Application",
            description="Visa and stay permit for foreigners employed in Indonesia (E23), as the official page states it",
            path=[
                "The employer in Indonesia acts as your sponsor and obtains the work authorization from the Ministry of Manpower",
                "The sponsor applies online at evisa.imigrasi.go.id, with an account of its own",
                "Documents: the sponsor's application letter and statement letter, passport valid for at least 6 months before its expiry, bank statements of the last 3 months with at least USD 2,000, in your name or your sponsor's, a recent colour photo, CV, travel itinerary and the work authorization",
                "Pay the official visa fee (PNBP)",
                "Enter Indonesia within 90 days from the issue of the visa",
                "The stay permit (KITAS) and the re-entry permit are issued automatically when the immigration officer lets you in at the checkpoint",
                "The sponsor extends the stay permit online at evisa.imigrasi.go.id",
            ],
            key_conditions=[
                "A sponsor is required",
                "Stay of 180 days, 1 year or 2 years, counted from the date of arrival",
                "You can bring your family, in accordance with the immigration rules",
                "Forbidden: staying beyond the stay permit, work that does not match it, and selling goods or services unless that work requires it",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "nib_oss": GoldenRoute(
            route_id="nib_oss",
            name="NIB Registration via OSS",
            description="Obtain business identification number through OSS system",
            path=[
                "Register account on OSS (Online Single Submission) portal",
                "Complete company profile",
                "Select KBLI business codes",
                "Submit NIB application",
                "Receive NIB (usually instant)",
                "Apply for relevant sector licenses",
            ],
            key_conditions=[
                "Company must be legally registered",
                "Valid NPWP required",
                "Correct KBLI codes selection",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        # === Business scenario routes ===
        "restaurant_foreigner": GoldenRoute(
            route_id="restaurant_foreigner",
            name="Open Restaurant as Foreigner in Indonesia",
            description="Complete process to open a restaurant (F&B) as a foreign investor in Bali/Indonesia",
            path=[
                "Establish PT PMA (foreign-owned company) - placed/paid-up capital of at least IDR 2.5 billion per company; total investment value more than IDR 10 billion (Permen Investasi/BKPM 5/2025, Article 26)",
                "Select KBLI 56101 (Restoran/Rumah Makan) as primary business code",
                "Obtain NIB via OSS (Online Single Submission)",
                "Apply for business licenses: Sertifikat Standar (medium risk) or Izin (high risk)",
                "Obtain food safety certificate (Sertifikat Laik Higiene Sanitasi)",
                "Apply for liquor license (SIUP-MB) if serving alcohol",
                "The PT PMA, as sponsor, applies online for your E28A Investor KITAS; you need your own shareholding of at least IDR 10 billion in that company (official E28A page)",
                "Register for NPWP (tax number) and PKP if turnover > IDR 4.8 billion/year",
                "Obtain location permit and building permit (IMB/PBG) if needed",
            ],
            key_conditions=[
                "KBLI 56101 is open for foreign investment (PMA) with conditions",
                "F&B sector requires Sertifikat Standar or Izin based on risk level",
                "Foreign ownership up to 100% allowed for restaurants via PMA",
                "Indonesian workers come first in every position; no fixed ratio is set",
                "Halal certification recommended but not mandatory for non-halal restaurants",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "import_export_business": GoldenRoute(
            route_id="import_export_business",
            name="Import/Export Business Setup",
            description="Establish an import/export trading company as a foreigner in Indonesia",
            path=[
                "Establish PT PMA with trading KBLI codes",
                "Select KBLI: 46100 (wholesale), 47 series (retail), or specific commodity codes",
                "Obtain NIB via OSS (Online Single Submission)",
                "Apply for API-U (General Importer ID) or API-P (Producer Importer ID)",
                "Register as Eksportir Terdaftar if exporting regulated goods",
                "Obtain customs registration (NIK Kepabeanan) from DJBC",
                "Apply for specific sector licenses (e.g., BPOM for food/cosmetics, Kementan for agriculture)",
                "Sponsor yourself for the E28A Investor KITAS (your PT PMA sponsors you; you need your own shareholding of at least IDR 10 billion in it, official E28A page); foreign staff need a Working KITAS (E23)",
                "Register for NPWP and PKP (mandatory for import/export)",
                "Set up bonded warehouse or free trade zone access if applicable",
            ],
            key_conditions=[
                "Negative Investment List restricts certain commodities for foreigners",
                "API-U required for general trading, API-P for own production materials",
                "Some commodities require Surveyor Report (LS/LPS) for import",
                "Export of natural resources may require downstream processing",
                "Minimum placed/paid-up capital IDR 2.5 billion per PT PMA, unless sector rules say otherwise; total investment value more than IDR 10 billion (Permen Investasi/BKPM 5/2025, Article 26)",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "tech_company_digital": GoldenRoute(
            route_id="tech_company_digital",
            name="Tech/Digital Company Setup",
            description="Establish a technology or digital services company as a foreigner",
            path=[
                "Establish PT PMA with tech KBLI codes",
                "Select KBLI: 62011 (software), 62019 (IT services), 63111 (data processing)",
                "Obtain NIB via OSS (Online Single Submission)",
                "Register as Penyelenggara Sistem Elektronik (PSE) with Kominfo",
                "Apply for Tanda Daftar PSE (electronic system registration)",
                "Comply with PP 71/2019 data localization requirements if applicable",
                "E28A Investor KITAS: sponsored by your PT PMA, with your own shareholding of at least IDR 10 billion in it (official E28A page); E28A lets you act as director or commissioner of that company, while hands-on operational work needs a Working KITAS (E23)",
                "Get the approval of your foreign worker plan (RPTKA) before you hire foreign tech workers; a technology start-up may employ one for up to 3 months without it, only in the positions the Minister sets and after it sends the worker's details on TKA Online",
                "Register for NPWP and digital tax obligations",
                "Consider Sertifikasi ISO 27001 for data security compliance",
            ],
            key_conditions=[
                "Tech/IT sector generally 100% foreign ownership allowed",
                "PSE registration mandatory for all electronic systems serving Indonesian users",
                "Data localization rules apply for strategic/public data",
                "Digital tax (PPN PMSE) applies to digital services",
                "KBLI 62011-62019 are low-to-medium risk (faster licensing)",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "investor_kitas_retirement": GoldenRoute(
            route_id="investor_kitas_retirement",
            name="Investor KITAS or E33F Second Home Senior KITAS",
            description="Obtain long-term stay permit for investors or retirees in Indonesia",
            path=[
                "Choose the route: E28A Investor Visa (committed PT PMA) or Second Home Senior (E33E, 5 years; E33F Second Home Senior KITAS, 1 year)",
                "E28A Investor: a PT PMA sponsors you and you hold your own shareholding of at least IDR 10 billion in it (official E28A page); the holder may act as director or commissioner of that company, and with less than that plus a board post a work visa is needed; the signed rules allow an initial stay of 2 years",
                "E33F Second Home Senior KITAS: provide proof of income or allowance of at least USD 3,000/month",
                "E33F: a sponsor (penjamin) is required; the sponsor applies online via evisa.imigrasi.go.id with a passport valid for at least 6 months",
                "E33F: the Limited Stay Permit (KITAS, 1 year) and the Re-entry Permit are issued automatically once the officer admits you at the immigration checkpoint",
                "E33F: renewal of the stay permit can be done online via evisa.imigrasi.go.id",
                "E33 Second Home (up to 5 years first grant): USD 130,000 deposit or USD 1,000,000 qualifying property route",
            ],
            key_conditions=[
                "E28A Investor Visa requires a sponsoring PT PMA in which you hold shares worth at least IDR 10 billion; a passive shareholder is admitted, and acting as director or commissioner is allowed but not required",
                "E33F Second Home Senior KITAS: minimum age 55, proof of income or allowance of at least USD 3,000/month",
                "E33 Second Home: USD 130,000 deposit in own name at a state-owned (BUMN) Indonesian bank, or USD 1,000,000 qualifying property",
                "E33F Second Home Senior KITAS: the official page covers staying in Indonesia and activities related to business, meetings or shopping (including checking goods at an office, factory or production site), plus tourism and visiting friends or family; it prohibits overstaying, work not in line with the stay permit, and selling goods or services unless required for that work",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "hire_foreign_worker": GoldenRoute(
            route_id="hire_foreign_worker",
            name="Hire Foreign Worker (TKA Process)",
            description="Complete process to legally employ a foreign worker in Indonesia",
            path=[
                "The employer applies on TKA Online for the approval of its foreign worker plan (RPTKA): how many workers, for which positions, for how long, and which Indonesian counterpart (pendamping TKA) will learn from them, unless the position is on the exempt list below",
                "Insure the worker before the approval: BPJS Ketenagakerjaan if the work lasts more than 6 months, an insurance policy that covers work accidents if it lasts less",
                "Send the worker's details and documents online, with the number of that enrolment or policy and the letter that appoints the counterpart",
                "Pay the compensation fund (DKPTKA) with the billing code the Ministry sends",
                "Receive the RPTKA approval (Pengesahan RPTKA)",
                "The employer, as sponsor, applies for the E23 work visa at evisa.imigrasi.go.id, with the work authorization from the Ministry of Manpower",
                "The worker enters within 90 days of the visa; the Working KITAS (E23) and the re-entry permit are issued automatically when the officer lets the worker in at the checkpoint",
                "If the work lasts more than 6 months, enrol the worker in BPJS Kesehatan too",
                "To extend, apply to extend the RPTKA at least 30 working days before it ends; the sponsor extends the KITAS online at evisa.imigrasi.go.id",
            ],
            key_conditions=[
                "The position must be one the Minister allows foreigners to hold; personnel (HR) positions and two positions in one company are banned",
                "Indonesian workers come first in every position, and the plan must say how many Indonesians the company will take on each year; no fixed ratio is set",
                "DKPTKA: USD 100 per position per person per month, paid in advance for the whole term; under one month pays one full month; not owed by government bodies, foreign missions, international bodies, social and religious institutions and some education posts",
                "An Indonesian counterpart is required, except for directors, commissioners, heads of a representative office, foundation board members and temporary work",
                "The RPTKA runs up to 6 months and cannot be extended for temporary work; up to 2 years, extendable, for work over 6 months; up to 5 years, extendable, only in a special economic zone (KEK)",
                "Foreign worker must have relevant qualifications/experience",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        # === Real Estate / Property routes ===
        "villa_rental_business": GoldenRoute(
            route_id="villa_rental_business",
            name="Villa Rental Business (Sewa Villa)",
            description="Set up a villa rental or property rental business as a foreigner in Bali/Indonesia",
            path=[
                "Establish PT PMA with accommodation KBLI codes",
                "Select KBLI 55130 (Penyediaan Akomodasi Jangka Pendek - Villa) as primary code",
                "Optionally add KBLI 55120 (Pondok Wisata/Homestay) or 55191 (Akomodasi Lainnya)",
                "Obtain NIB via OSS (Online Single Submission)",
                "Apply for Sertifikat Standar (accommodation is medium-high risk)",
                "Obtain Tanda Daftar Usaha Pariwisata (TDUP) from local tourism office",
                "Secure property rights: Hak Pakai or Hak Sewa (foreigners cannot hold Hak Milik)",
                "Obtain PBG (Persetujuan Bangunan Gedung) if building/renovating",
                "Apply for SLF (Sertifikat Laik Fungsi) - building worthiness certificate",
                "Register with local tax office (Pajak Hotel for accommodation tax)",
                "Apply for the E28A Investor KITAS: sponsored by your PT PMA, with your own shareholding of at least IDR 10 billion in that company (official E28A page)",
                "Register on OTA platforms (Airbnb, Booking.com) with NIB/TDUP",
            ],
            key_conditions=[
                "KBLI 55130 covers short-term villa rental (daily/weekly stays)",
                "Foreigners CANNOT own land (Hak Milik) - use Hak Pakai (25+20+20 years) or lease",
                "PT PMA required for foreign-owned villa business (not personal name)",
                "Pajak Hotel (accommodation tax) typically 10% applies to villa rentals",
                "TDUP mandatory for all tourism accommodation businesses",
                "Building must comply with local zoning (tata ruang) - check green/yellow zone",
                "Bali specific: Perda Desa Adat may apply (village customary rules)",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "hotel_business": GoldenRoute(
            route_id="hotel_business",
            name="Hotel Business Setup",
            description="Establish a hotel or boutique hotel business as a foreigner in Indonesia",
            path=[
                "Establish PT PMA with hotel KBLI codes",
                "Select primary KBLI: 55101-55106 (Bintang 1-5) or 55111 (Hotel Non-Bintang)",
                "Obtain NIB via OSS (Online Single Submission)",
                "Apply for Izin (hotels are high-risk classification in OSS)",
                "Obtain Tanda Daftar Usaha Pariwisata (TDUP) for hotel category",
                "Apply for hotel star classification from Kemenparekraf (optional but recommended)",
                "Secure land rights: Hak Pakai or HGB (Hak Guna Bangunan) for PT PMA",
                "Obtain PBG (Persetujuan Bangunan Gedung) for hotel construction/renovation",
                "Obtain SLF (Sertifikat Laik Fungsi) after construction",
                "Apply for Sertifikat Laik Higiene Sanitasi for F&B areas",
                "Obtain AMDAL/UKL-UPL (environmental impact assessment) based on scale",
                "Register for NPWP, PKP, and Pajak Hotel",
                "Apply for the E28A Investor KITAS: sponsored by your PT PMA, with your own shareholding of at least IDR 10 billion in that company (official E28A page); foreign hotel staff need a Working KITAS (E23)",
                "Register with PHRI (Perhimpunan Hotel dan Restoran Indonesia) - recommended",
            ],
            key_conditions=[
                "Hotels classified as high-risk in OSS (requires Izin, not just Sertifikat Standar)",
                "Star classification (1-5 bintang) requires meeting Kemenparekraf standards",
                "AMDAL required for hotels > certain room threshold (varies by region)",
                "Foreign ownership up to 100% allowed for hotels via PT PMA",
                "HGB (Hak Guna Bangunan) allows building on land for 30+20+20 years",
                "Pajak Hotel 10% + PPh final on rental income",
                "Fire safety certificate (Sertifikat Keselamatan Kebakaran) required",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "real_estate_developer": GoldenRoute(
            route_id="real_estate_developer",
            name="Real Estate Development Business",
            description="Set up a property development company as a foreigner in Indonesia",
            path=[
                "Establish PT PMA with real estate KBLI codes",
                "Select KBLI: 68110 (Real Estate Milik Sendiri/Sewa), 68111-68112 (specific types)",
                "Optionally add KBLI 41011-41020 (Construction) if building yourself",
                "Obtain NIB via OSS (Online Single Submission)",
                "Apply for Izin Mendirikan Bangunan/PBG for each project",
                "Obtain Izin Lokasi from local government (land acquisition permit)",
                "Conduct AMDAL (environmental impact assessment) for large developments",
                "Secure land via HGB (Hak Guna Bangunan) for PT PMA",
                "Register with REI (Real Estate Indonesia) association - recommended",
                "Obtain SLF for completed buildings before handover to buyers",
                "Register for NPWP, PKP, and property-related taxes (BPHTB, PBB)",
                "Apply for the E28A Investor KITAS: sponsored by your PT PMA, with your own shareholding of at least IDR 10 billion in that company (official E28A page); foreign construction staff need a Working KITAS (E23)",
            ],
            key_conditions=[
                "PT PMA minimum placed/paid-up capital IDR 2.5 billion per company, unless sector rules say otherwise; total investment value more than IDR 10 billion (Permen Investasi/BKPM 5/2025, Article 26)",
                "Foreigners cannot hold Hak Milik - use HGB (30+20+20 years) for development",
                "Izin Lokasi required before land acquisition",
                "AMDAL mandatory for developments above certain thresholds",
                "Strata title (SHMSRS) can be sold to foreign buyers as Hak Pakai",
                "PPh Final 2.5% on property sale, BPHTB 5% on acquisition",
                "Negative Investment List may restrict certain residential development for PMA",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "property_management": GoldenRoute(
            route_id="property_management",
            name="Property Management Company",
            description="Set up a property/villa management company managing properties for owners",
            path=[
                "Establish PT PMA with property management KBLI codes",
                "Select KBLI: 68200 (Real Estate Atas Dasar Balas Jasa/Fee) or 68210 (Property Management)",
                "Optionally add KBLI 55130 (Villa Accommodation) if also renting",
                "Obtain NIB via OSS (Online Single Submission)",
                "Apply for Sertifikat Standar (property management is medium risk)",
                "Draft management agreements with property owners (legal templates)",
                "Set up trust account for owner rental income separation",
                "Register for NPWP and withhold PPh 23 (2%) on management fees",
                "Apply for the E28A Investor KITAS: sponsored by your PT PMA, with your own shareholding of at least IDR 10 billion in that company (official E28A page)",
                "Register on booking platforms as property manager",
                "Obtain TDUP if managing tourist accommodation properties",
            ],
            key_conditions=[
                "Property management (fee-based) is lower risk than ownership/development",
                "KBLI 68200 covers real estate services on fee/commission basis",
                "Management company holds no land rights - manages for owners",
                "Must withhold and report taxes on behalf of property owners",
                "Foreign ownership up to 100% allowed for property management services",
                "Lower capital requirement than real estate development",
                "Consider partnership with local notaris for property agreements",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "buy_property_foreigner": GoldenRoute(
            route_id="buy_property_foreigner",
            name="Buy Property as Foreigner in Indonesia",
            description="Legal options for foreigners to acquire property/land rights in Indonesia",
            path=[
                "Understand land title types: Hak Milik (PROHIBITED for foreigners), Hak Pakai, HGB, Hak Sewa",
                "Option A - Hak Pakai (Right to Use): Available to foreigners with KITAS/KITAP, 25+20+20 years",
                "Option B - Through PT PMA: Company holds HGB (30+20+20 years), you own the company",
                "Option C - Hak Sewa (Lease): Long-term lease agreement (25-30 years, renewable)",
                "Option D - Strata Title (Apartemen/Kondominium): Buy apartment unit as Hak Pakai",
                "Conduct due diligence: verify land certificate (BPN), check zoning, check disputes",
                "Engage PPAT (Pejabat Pembuat Akta Tanah) for property transfer deed",
                "Pay taxes: BPHTB 5% (buyer), PPh Final 2.5% (seller)",
                "Register transfer at BPN (Badan Pertanahan Nasional)",
                "For Hak Pakai: must have valid KITAS/KITAP, property for personal residence only",
                "For PT PMA route: establish company first, then acquire under HGB",
            ],
            key_conditions=[
                "Foreigners CANNOT own Hak Milik (freehold) - this is Constitutional (UUPA 1960)",
                "Nominee arrangements (using Indonesian name) are ILLEGAL and unenforceable",
                "Hak Pakai for foreigners: max 25 years, extendable 20+20 = 65 years total",
                "HGB for PT PMA: max 30 years, extendable 20+20 = 70 years total",
                "Minimum property value for foreign Hak Pakai varies by region",
                "Bali minimum: IDR 5 billion for house, IDR 3 billion for apartment",
                "Only one residential property per foreigner (Hak Pakai personal)",
                "Must not be in abandoned state for > 3 years (risk of revocation)",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        # === Visa scenario routes ===
        "visa_tourism_c1_d1": GoldenRoute(
            route_id="visa_tourism_c1_d1",
            name="Tourism Visa (C1 Single Entry / D1 Multiple Entry)",
            description="Visit visa for tourism, for one entry (C1) or several entries (D1), as the official pages state it",
            path=[
                "Choose the visa: C1 (one entry) or D1 (several entries, valid for 1, 2 or 5 years)",
                "Apply online at evisa.imigrasi.go.id with an account of your own",
                "Documents: passport valid for at least 6 months before its expiry, bank statements of the last 3 months with at least USD 2,000, in your name or your sponsor's, a recent colour photo",
                "D1 also asks for a CV, a travel itinerary, and a letter from a government body or private institution, or from your Indonesian husband, wife or parent",
                "Pay the official visa fee (PNBP)",
                "C1: stay of up to 60 days from arrival, extendable several times up to 180 days",
                "D1: stay of up to 60 days from each arrival, extendable several times up to 180 days; the official page says the sponsor does the extension online",
            ],
            key_conditions=[
                "No sponsor is needed, except in the cases listed on the official pages (for example citizens of some countries)",
                "The stay permit of a C1 can be converted into a KITAS, that of a D1 cannot",
                "C1: a travel document other than a national passport must be valid for 12 months",
                "Forbidden: selling goods or services, or receiving pay from a person or company in Indonesia",
                "C1 and D1 let you attend meetings, conventions and exhibitions as a participant; a speaker needs C10",
                "Alternative: Visa on Arrival (B1) for 30 days, extendable 1x30 days",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "visa_business_c2_d2": GoldenRoute(
            route_id="visa_business_c2_d2",
            name="Business Visit Visa (C2 Single Entry / D2 Multiple Entry)",
            description="Visit visa for business meetings, negotiations and purchases, for one entry (C2) or several entries (D2), as the official pages state it",
            path=[
                "Choose the visa: C2 (one entry) or D2 (several entries, valid for 1, 2 or 5 years)",
                "Apply online at evisa.imigrasi.go.id with an account of your own",
                "Documents: passport valid for at least 6 months before its expiry, bank statements of the last 3 months in your name or your sponsor's (D2: at least USD 2,000), a recent colour photo, and a letter, invitation or correspondence from a government body or private institution that explains its relationship with you",
                "D2 also asks for a CV and a travel itinerary; instead of that letter it accepts one from your Indonesian husband, wife or parent",
                "Pay the official visa fee (PNBP)",
                "C2: stay of up to 60 days from arrival, extendable several times up to 180 days",
                "D2: stay of up to 60 days from each arrival, extendable several times up to 180 days; the official page says the sponsor does the extension online",
            ],
            key_conditions=[
                "Allowed: business, meetings, buying goods, negotiating and signing business agreements, checking goods at an office, factory or production site",
                "No sponsor is needed, except in the cases listed on the official pages (for example citizens of some countries)",
                "Forbidden: selling goods or services, or receiving pay from a person or company in Indonesia",
                "D2 also forbids continuous supervision of production or sales",
                "The stay permit of a C2 can be converted into a KITAS, that of a D2 cannot",
                "C2: a travel document other than a national passport must be valid for 12 months",
                "For actual work: need the Working KITAS (E23) instead",
                "To study a future investment (field survey, feasibility study): D12",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "visa_pre_investment_d12": GoldenRoute(
            route_id="visa_pre_investment_d12",
            name="Pre-Investment Visa (D12)",
            description="Visit visa for several entries, for pre-investment activities or to start a business, such as field surveys and feasibility studies, as the official page states it",
            path=[
                "Apply online at evisa.imigrasi.go.id with an account of your own",
                "Documents: passport valid for at least 6 months before its expiry (12 months for a travel document other than a national passport), bank statements of the last 3 months with at least USD 5,000, in your name or your sponsor's, a recent colour photo, CV, travel itinerary",
                "Also a letter, invitation or correspondence from a government body or private institution that explains its relationship with you",
                "Pay the official visa fee (PNBP)",
                "Stay of up to 180 days from each arrival",
                "The stay can be extended once, up to a total of 12 months or 2 years, depending on the visa you choose; the official page says the sponsor does the extension online",
                "Once the company is established, apply for the E28A Investor KITAS: sponsored by your PT PMA, with your own shareholding of at least IDR 10 billion in that company (official E28A page)",
            ],
            key_conditions=[
                "No sponsor is needed",
                "The stay permit of a D12 cannot be converted into a KITAS: the E28A is a separate visa application",
                "Forbidden: selling goods or services, or receiving pay from a person or company in Indonesia",
                "Tourism and visits to friends and family are allowed too",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "visa_digital_nomad_e33g": GoldenRoute(
            route_id="visa_digital_nomad_e33g",
            name="Digital Nomad / Remote Worker Visa (E33G)",
            description="KITAS of 1 year for people who work from Indonesia for a company abroad, as the official page states it",
            path=[
                "Apply online at evisa.imigrasi.go.id with an account of your own",
                "Documents: passport valid for at least 6 months before its expiry, bank statements of the last 3 months with at least USD 2,000, in your name or your sponsor's, a recent colour photo, CV, travel itinerary",
                "Special documents: an employment agreement with a company established outside Indonesia, and bank statements that prove a salary or income of at least USD 60,000 a year",
                "Pay the official visa fee (PNBP)",
                "Enter Indonesia within 90 days from the issue of the visa",
                "The stay permit (KITAS) and the re-entry permit are issued automatically when the immigration officer lets you in at the checkpoint",
                "Stay of 1 year; the stay permit can be extended online at evisa.imigrasi.go.id",
            ],
            key_conditions=[
                "No sponsor is needed",
                "The official page asks for an employment agreement with a foreign company; it does not mention freelancers",
                "Cannot work for Indonesian companies on this visa",
                "Tourism and visits to friends and family are allowed",
                "Forbidden: staying beyond the stay permit, work that does not match it, and selling goods or services unless that work requires it",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "visa_spouse_family_e31": GoldenRoute(
            route_id="visa_spouse_family_e31",
            name="Spouse / Family Reunion KITAS (E31 Series)",
            description="KITAS for a relative of an Indonesian citizen or of a KITAS/KITAP holder, as the official pages state it",
            path=[
                "Choose the code for a husband or wife: E31A (of an Indonesian citizen) or E31B (of a KITAS/KITAP holder)",
                "Choose the code for a child: E31C (born from the legal marriage of a foreigner and an Indonesian), E31D (brought by the foreigner into a marriage with an Indonesian), E31E (under 18 and not married, of a KITAS/KITAP holder), E31F (joining an Indonesian parent, with a legal tie), E31J (under 18 and not married, joining a brother or sister who holds a KITAS/KITAP)",
                "Choose the code for a parent: E31G (of an Indonesian child aged 21 or older) or E31H (of a child who holds a KITAS/KITAP)",
                "The sponsor applies online at evisa.imigrasi.go.id, with an account of their own",
                "Documents: passport valid for at least 6 months before its expiry, bank statements of the last 3 months with at least USD 2,000, in your name or your sponsor's, a recent colour photo, CV, travel itinerary, and the proofs of the family tie named on the page of the code",
                "Also a visa request letter from the Indonesian relative (E31A, E31C, E31D, E31F, E31G; the E31B page asks a letter from the husband or wife), or a guarantee or commitment letter and the valid KITAS, KITAP or limited stay visa of the relative you join (E31E, E31H, E31J)",
                "For a husband or wife: the Indonesian marriage book or certificate; if you married abroad, proof that the marriage was reported or registered and the certificate translated by a sworn translator, unless it is in English",
                "Pay the official visa fee (PNBP)",
                "Enter Indonesia within 90 days from the issue of the visa",
                "The stay permit (KITAS) and the re-entry permit are issued automatically when the immigration officer lets you in at the checkpoint",
                "Stay of 1 or 2 years; the stay permit can be extended online at evisa.imigrasi.go.id",
                "KITAP: no 3-year wait, it can be asked as soon as the KITAS is given (Permenkumham 22/2023 art. 179(2)); for the husband or wife of an Indonesian the marriage must be at least 2 years old (art. 179(3))",
            ],
            key_conditions=[
                "A sponsor is required",
                "E31B, E31E, E31H and E31J: neither the visa nor the KITAP can be asked to join a relative whose own permit is a family reunification one (Permenkumham 11/2024 art. 33(7) and 120(6))",
                "E31E and E31H cannot be used to join a golden visa holder as a family dependant",
                "The husband or wife of an Indonesian citizen may work or run a business to support themselves and the family, with the KITAS (E31A) or the KITAP (UU 6/2011 art. 61); that article does not cover E31B",
                "E31C and E31D allow work or study once reported to Immigration",
                "Forbidden: staying beyond the stay permit, work that does not match it, and selling goods or services unless that work requires it",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "visa_retirement_e33e": GoldenRoute(
            route_id="visa_retirement_e33e",
            name="Retirement: Second Home Visa for Seniors, 5 years (E33E)",
            description="KITAS of up to 5 years for people aged 55 or older who settle in Indonesia without a sponsor, as the official page states it",
            path=[
                "Confirm eligibility: minimum age 55 years",
                "Prepare proof of income or pension of at least USD 3,000 a month",
                "Sign the commitment to deposit at least USD 50,000 in an account of your own at a state-owned bank (Immigration Guarantee)",
                "Apply online at evisa.imigrasi.go.id with an account of your own",
                "Documents: passport valid for at least 6 months before its expiry, personal bank statements of the last 3 months with at least USD 2,000, a recent colour photo, CV, travel history and itinerary, documents that explain the purpose of your visit",
                "Pay the official visa fee (PNBP)",
                "Enter Indonesia within 90 days from the issue of the visa",
                "The stay permit (KITAS) and the re-entry permit are issued automatically when the immigration officer lets you in at the checkpoint",
                "Make the deposit and report it to the immigration office within 90 days from your entry",
                "Stay of up to 5 years; it can be extended online, up to 10 years in total",
            ],
            key_conditions=[
                "Minimum age: 55 years",
                "No sponsor is needed",
                "The USD 50,000 must stay in the account as long as the stay permit is valid",
                "Your family can live in Indonesia with you, in accordance with the immigration rules",
                "Work, study or other activities are possible only after you report dual activities to the immigration office that issued the stay permit",
                "Forbidden: staying beyond the stay permit, work that does not match it, and selling goods or services unless that work requires it",
                "Alternative of 1 year, with a sponsor and without a deposit: E33F",
                "Alternative without an age rule: Second Home Visa (E33)",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "visa_second_home": GoldenRoute(
            route_id="visa_second_home",
            name="Second Home Visa",
            description="KITAS of up to 5 years for foreigners who settle in Indonesia without a sponsor (E33), as the official page states it",
            path=[
                "Choose the Immigration Guarantee: a commitment to deposit at least USD 130,000 in an account of your own at a state-owned bank, or to own an apartment worth at least USD 1,000,000",
                "Apply online at evisa.imigrasi.go.id",
                "Documents: passport valid for at least 6 months before its expiry, personal bank statements of the last 3 months with at least USD 2,000, a recent colour photo, CV, travel history and itinerary, the commitment letter",
                "Pay the official visa fee (PNBP)",
                "Enter Indonesia within 90 days from the issue of the visa",
                "The stay permit (KITAS) and the re-entry permit are issued automatically when the immigration officer lets you in at the checkpoint",
                "Fulfil the guarantee and report it within 90 days from the stay permit",
                "Stay of up to 5 years; it can be extended online, up to 10 years in total",
            ],
            key_conditions=[
                "No sponsor is needed",
                "No age requirement (unlike E33E)",
                "The guarantee must be kept as long as the stay permit is valid",
                "Your family can live in Indonesia with you, in accordance with the immigration rules",
                "Work, study or other activities are possible only after you report dual activities to the immigration office that issued the stay permit",
                "Forbidden: staying beyond the stay permit, work that does not match it, and selling goods or services unless that work requires it",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "visa_golden": GoldenRoute(
            route_id="visa_golden",
            name="Golden Visa Indonesia",
            description="Long-stay investor visas of 5 or 10 years (E28B, E28C, E28D, E28F), as the official pages state them",
            path=[
                "Choose the code: E28B (company establishment), E28C (capital market), E28D (branch or subsidiary of a foreign company) or E28F (the same in Ibu Kota Nusantara, IKN)",
                "E28B company establishment: commit to establishing an Indonesian company with placed capital (shares) or investment value of at least USD 2,500,000 for 5 years or USD 5,000,000 for 10 years, to be fulfilled within 90 days of the date of entry",
                "E28C capital market: proof of holding Indonesian government bonds, shares in listed companies or mutual funds of at least USD 350,000 for 5 years or USD 700,000 for 10 years; for 10 years, an apartment worth at least USD 1,000,000 is the alternative",
                "E28D branch or subsidiary of a foreign company: the foreign company commits to invest at least USD 25,000,000 for 5 years or USD 50,000,000 for 10 years, within 90 days of the date of entry; the applicant is director or commissioner of the company set up in Indonesia",
                "E28F new capital (IKN) subsidiary: the same as E28D for a company set up in Ibu Kota Nusantara, at least USD 5,000,000 for 5 years or USD 10,000,000 for 10 years",
                "No sponsor is needed for these routes; you apply online at evisa.imigrasi.go.id with an account of your own",
                "Bali Zero price on consultation",
            ],
            key_conditions=[
                "Stay of 5 or 10 years, extendable (official pages)",
                "No sponsor (penjamin) is needed",
                "Family can live in Indonesia with the holder (official pages)",
                "The entry visa is valid 90 days from issue",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
        "visa_performing_event_c7_c10_c11": GoldenRoute(
            route_id="visa_performing_event_c7_c10_c11",
            name="Performers, Speakers and Product Promotion (C7, C10, C11)",
            description="Visit visas for one entry for performers and their crew (C7 family), speakers (C10) and product promotion (C11)",
            path=[
                "Choose the visa: C7 (arts and culture performers), C7A (music performers), C7B (crew of a music performance), C7C (talent and arts performers), C10 (speakers and presenters at meetings, conventions and exhibitions), C11 (promotion of products and services)",
                "The sponsor applies online at evisa.imigrasi.go.id, with an account of its own",
                "C7 family documents: the event organizer's statement letter, passport valid for at least 6 months before its expiry, bank statements of the last 3 months in your name or your sponsor's, a recent colour photo, and the organizer's invitation letter, or for music the impresario's letters and the contract between performer and organizer",
                "C10 documents: the sponsor's application letter and statement letter, passport valid for at least 6 months before its expiry, bank statements of the last 3 months with at least USD 2,000, in your name or your sponsor's, a recent colour photo, and the invitation with the agenda and the topic of the talk",
                "Pay the official visa fee (PNBP)",
                "C7 family: stay of up to 30 days from arrival, with no extension",
                "C10: stay of up to 60 days from arrival, extendable up to 180 days",
            ],
            key_conditions=[
                "A sponsor is required for the C7 family and for C10",
                "C7 family and C10: you can receive pay for the activity; the pages of C7, C7A and C10 forbid an employment relationship in Indonesia",
                "Who only attends an event as a participant can use C1 or D1",
                "Sports have their own visas, only for non-commercial events: C8A (athletes) and C8B (officials)",
                "For C11 ask us for the current requirements",
            ],
            estimated_timeline_months=None,
            estimated_cost_range_usd=None,
        ),
    }

    # Keywords to match golden routes
    ROUTE_KEYWORDS = {
        "pt_pma_setup": [
            "pt pma",
            "perusahaan asing",
            "foreign company",
            "setup company",
            "establish company",
            "buat pt",
            "dirikan perusahaan",
        ],
        "kitas_work": [
            "work permit",
            "izin kerja",
            "working visa",
            "work visa",
            "visa kerja",
            "work kitas",
            "working kitas",
            "kitas kerja",
            "kitas lavorativo",
            "visto di lavoro",
            "permesso di lavoro",
            "imta",
        ],
        "nib_oss": ["nib", "oss", "nomor induk berusaha", "business number", "izin usaha"],
        "restaurant_foreigner": [
            "restaurant",
            "restoran",
            "rumah makan",
            "cafe",
            "bar",
            "food and beverage",
            "f&b",
            "open restaurant",
            "buka restoran",
            "56101",
        ],
        "import_export_business": [
            "import",
            "export",
            "ekspor",
            "impor",
            "trading",
            "perdagangan",
            "api-u",
            "api-p",
            "customs",
            "kepabeanan",
        ],
        "tech_company_digital": [
            "tech company",
            "startup",
            "software",
            "digital",
            "it company",
            "saas",
            "app development",
            "perusahaan teknologi",
            "62011",
            "62019",
        ],
        "investor_kitas_retirement": [
            "investor kitas",
            "kitas investor",
            "investor visa",
            "visa investor",
            "investment visa",
            "visa investasi",
            "visto investitore",
            "passive income",
        ],
        "hire_foreign_worker": [
            "hire foreigner",
            "foreign worker",
            "tka",
            "tenaga kerja asing",
            "rptka",
            "dkp-tka",
            "employ foreigner",
            "sponsor worker",
            "mempekerjakan asing",
        ],
        "villa_rental_business": [
            "villa",
            "sewa villa",
            "rent villa",
            "villa rental",
            "airbnb",
            "holiday rental",
            "vacation rental",
            "akomodasi",
            "55130",
            "homestay",
            "pondok wisata",
        ],
        "hotel_business": [
            "hotel",
            "boutique hotel",
            "resort",
            "penginapan",
            "akomodasi hotel",
            "bintang",
            "star hotel",
            "55101",
            "55111",
            "hospitality",
        ],
        "real_estate_developer": [
            "real estate",
            "property development",
            "developer",
            "pengembang",
            "build property",
            "konstruksi",
            "68110",
            "bangun rumah",
            "perumahan",
            "apartemen",
        ],
        "property_management": [
            "property management",
            "manage villa",
            "kelola properti",
            "villa management",
            "68200",
            "68210",
            "manage property",
            "pengelolaan",
        ],
        "buy_property_foreigner": [
            "buy property",
            "buy land",
            "beli tanah",
            "beli rumah",
            "hak pakai",
            "hak milik",
            "land ownership",
            "property purchase",
            "beli properti",
            "nominee",
            "hgb",
            "sertifikat",
        ],
        "visa_tourism_c1_d1": [
            "tourist visa",
            "tourism visa",
            "holiday visa",
            "visa wisata",
            "visa turis",
            "visa kunjungan wisata",
            "visto turistico",
            "conference visa",
        ],
        "visa_business_c2_d2": [
            "business visa",
            "business visit",
            "meeting visa",
            "visa bisnis",
            "visa kunjungan bisnis",
            "visa kunjungan usaha",
            "visto business",
            "visto per affari",
            "visto d'affari",
        ],
        "visa_pre_investment_d12": [
            "pre-investment",
            "pre-investment visa",
            "pre investment visa",
            "pra investasi",
            "pra-investasi",
            "visa kunjungan pra investasi",
            "visa kunjungan pra-investasi",
            "pre-investimento",
            "business investigation",
            "explore business",
        ],
        "visa_digital_nomad_e33g": [
            "digital nomad",
            "nomad digital",
            "nomade digitale",
            "nomadi digitali",
            "remote worker",
            "remote work",
            "work remotely",
            "lavoro da remoto",
            "pekerja jarak jauh",
            "freelance visa",
        ],
        "visa_spouse_family_e31": [
            "spouse visa",
            "spouse kitas",
            "marriage visa",
            "mixed marriage",
            "family visa",
            "family reunion",
            "dependent visa",
            "visa pasangan",
            "visa keluarga",
            "visa nikah",
            "penyatuan keluarga",
            "kitas istri",
            "kitas suami",
            "ricongiungimento",
            "visto coniuge",
            "kitas per mia moglie",
            "kitas per mio marito",
        ],
        "visa_retirement_e33e": [
            "retirement visa",
            "visa retirement",
            "retirement kitas",
            "pension visa",
            "retire in bali",
            "retire bali",
            "retire indonesia",
            "silver hair",
            "visa pensiun",
            "kitas pensiun",
            "pensiun di bali",
            "visa lansia",
            "second home senior",
            "pensionato",
            "visto per pensionati",
            "in pensione",
        ],
        "visa_second_home": [
            "second home",
            "rumah kedua",
            "visto seconda casa",
            "visa 5 tahun",
            "long term visa",
            "long stay visa",
        ],
        "visa_golden": [
            "golden visa",
            "golden visa 5 tahun",
            "golden visa 10 tahun",
            "visa emas",
            "investor visa premium",
            "high value investor",
            "visa 10 tahun",
        ],
        "visa_performing_event_c7_c10_c11": [
            "performing visa",
            "performer visa",
            "concert visa",
            "event visa",
            "exhibition visa",
            "visa pertunjukan",
            "speaker visa",
            "speaker at",
            "as a speaker",
            "relatore",
            "pembicara",
            "musician",
            "musicista",
            "musisi",
            "dj visa",
        ],
    }

    # An official visa code names its route by itself; the text of that route names the code.
    VISA_CODE_ROUTES = {
        "E23": "kitas_work",
        **dict.fromkeys(("C1", "D1"), "visa_tourism_c1_d1"),
        **dict.fromkeys(("C2", "D2"), "visa_business_c2_d2"),
        "D12": "visa_pre_investment_d12",
        "E33G": "visa_digital_nomad_e33g",
        **dict.fromkeys(
            ("E31", "E31A", "E31B", "E31C", "E31D", "E31E", "E31F", "E31G", "E31H", "E31J"),
            "visa_spouse_family_e31",
        ),
        "E33E": "visa_retirement_e33e",
        "E33": "visa_second_home",
        **dict.fromkeys(("E28B", "E28C", "E28D", "E28F"), "visa_golden"),
        **dict.fromkeys(("E28A", "E33F"), "investor_kitas_retirement"),
        **dict.fromkeys(
            ("C7", "C7A", "C7B", "C7C", "C10", "C11"), "visa_performing_event_c7_c10_c11"
        ),
    }
    VISA_ROUTES = frozenset(VISA_CODE_ROUTES.values())
    KITAS_ROUTES = VISA_ROUTES - {
        "visa_tourism_c1_d1",
        "visa_business_c2_d2",
        "visa_pre_investment_d12",
        "visa_performing_event_c7_c10_c11",
    }

    # "E31J", "E31-J", "E33 G". Never "e 31": in Italian that is "and 31".
    _CODE = re.compile(
        r"(?<![A-Za-z0-9])([B-Eb-e]\d{1,2})(?:[-_]?([A-Za-z])|\s([A-HJa-hj])(?!['’]))?(?![A-Za-z0-9])"
    )
    # Only these codes are visas by themselves. C1 is also a level of English and D1 a block of flats:
    # the others need a visa word beside them.
    _CODE_ALONE = re.compile(r"E[23]\d|D12")
    _VISA_WORD = r"(?:visas?|vist[oi]|voa|kunjungan|kitas|itas|(?:single|multiple) entry)"
    _BETWEEN = r"\W+(?:(?:or|and|vs|e|o|dan|atau|[B-E]\d{1,2}[A-Z]?)\W+)*"
    _IMMIGRATION = re.compile(
        r"\b(?:visas?|vist[oi]|voa|kitas|kitap|itas|imigrasi|immigra\w*|overstay|(?:single|multiple) entry"
        r"|(?:work|stay|residence) permits?|izin (?:tinggal|kerja)|permesso di (?:lavoro|soggiorno))\b",
        re.IGNORECASE,
    )
    # "ho visto" is "I have seen", "visto che" is "since".
    _SEEN = re.compile(
        r"\b(?:ho|hai|ha|abbiamo|avete|hanno|aver(?:e|lo|la)?)\s+(?:gi[aà]\s+|mai\s+)?vist[oi]\b|\bvisto che\b",
        re.IGNORECASE,
    )
    # A gate, a flat, a car, an error: the code after one of these words is not a visa.
    _PLACE = re.compile(
        r"\b(?:unit|apartment|appartamento|apartemen|flat|block|blok|blocco|lot|lotto|gate|exit|seat|flight|volo|room"
        r"|kamar|parking|parcheggio|villa|ruko|toko|kavling|tanah|size|model|error(?: code)?|errore|bmw|kbli)"
        r"\s+(?:is\s+|no\.?\s+)?$",
        re.IGNORECASE,
    )
    _LANGUAGE = re.compile(
        r"\b(?:english|ielts|toefl|cefr|inggris|inglese|italian[oa]?|level|livello|language|lingua)\b",
        re.IGNORECASE,
    )
    # "open a bar with an E33G", "E33G holder": the visa one already has is not what the question is about.
    _HAS = re.compile(
        r"\b(?:with|on|con|dengan|pakai|punya|have|has|hold(?:s|ing)?|got|ho|pemegang|titolare di)\s+"
        r"(?:(?:an?|the|my|un|una|il|la|visa|visto|kitas|izin|valid)\s+|(?:l|un)['’])*$",
        re.IGNORECASE,
    )
    _HOLDER = re.compile(
        r"\s+(?:visa\s+|kitas\s+)?(?:holders?|can|bisa|boleh|pu[oò]|wants?|mau)\b", re.IGNORECASE
    )
    # "important" is not "import". "importo" is an amount, unless the goods and their way in are named.
    # A working holiday is E35, which has no route.
    _FALSE_FRIENDS = re.compile(
        r"\bimport(?:an\w+|i)\b|['’]importo\b|\bwork(?:ing)?(?: and)? holiday(?: visas?)?\b"
        r"|\bimporto\b(?!.{0,80}\b(?:licenz[ae]|dogana|dall?|dalla|container|merc[ei]|in indonesia)\b)"
    )

    @classmethod
    def names_a_visa(cls, query: str) -> bool:
        """The question has a word of immigration or a code that is only a visa."""
        return bool(cls._IMMIGRATION.search(cls._SEEN.sub(" ", query)) or cls._visa_codes(query))

    @classmethod
    def _has_it(cls, text: str, start: int, end: int) -> bool:
        """The visa named at text[start:end] is one the person already holds."""
        return bool(
            cls._HAS.search(text[max(0, start - 40) : start])
            or cls._HOLDER.match(text[end : end + 30])
        )

    @classmethod
    def _visa_codes(cls, query: str) -> list[tuple[str, bool]]:
        """(official visa code, the person already holds it), in the order of the question."""
        seen = cls._SEEN.sub(" ", query)
        capitals = query.isupper()
        words_between = 0 if cls._LANGUAGE.search(query) else 1  # "visa with C1 English" is a level
        shop_number = not cls._IMMIGRATION.search(seen) and bool(
            cls._best_business(query.lower())[0]
        )
        codes = []
        for found in cls._CODE.finditer(query):
            before, after = (
                query[max(0, found.start() - 40) : found.start()],
                query[found.end() : found.end() + 40],
            )
            if cls._PLACE.search(before):
                continue
            base, joined, spaced = (part or "" for part in found.groups())
            # "E33 e costi" is "E33 and costs", "E33 a Bali" is "E33 in Bali"; "KITAS E33 E" is E33E.
            small_word = spaced in ("a", "e") or (spaced in ("A", "E") and capitals)
            if small_word and re.match(r"\s+[A-Za-z]", after):
                spaced = ""
            base, joined, spaced = base.upper(), joined.upper(), spaced.upper()
            code = base + joined
            # "E33 G" is E33G and "E33 B" is E33B, which has no route; "C1 A" is C1 and a word.
            if spaced and (base + spaced in cls.VISA_CODE_ROUTES or re.fullmatch(r"E\d\d", base)):
                code = base + spaced
            if cls._CODE_ALONE.fullmatch(base):
                # "E23" in a question on a shop can be its number; E33G can not.
                if code == base and shop_number:
                    continue
            else:
                gap = rf"(?:\w+\W+){{0,{words_between}}}"
                visa_before = rf"\b{cls._VISA_WORD}{cls._BETWEEN}{gap}$"
                visa_after = rf"{cls._BETWEEN}{gap}{cls._VISA_WORD}\b"
                if not (
                    re.search(visa_before, cls._SEEN.sub(" ", before), re.IGNORECASE)
                    or re.match(visa_after, after, re.IGNORECASE)
                ):
                    continue
            if code != "E28":  # a family, not a visa: E28A and E28B have different routes
                codes.append((code, cls._has_it(query, found.start(), found.end())))
        return codes

    @staticmethod
    def _keyword_re(keyword: str) -> re.Pattern[str]:
        return re.compile(rf"(?<![a-z0-9]){re.escape(keyword)}(?:e?s|nya)?(?![a-z0-9])")

    @classmethod
    def _best_visa(cls, text: str) -> tuple[str, int, bool]:
        """(visa route, number of its keywords, the person already holds it). Whole words; the longest wins a tie."""
        best, best_score, has_it = "", (0, 0), False
        for route_id in cls.ROUTE_KEYWORDS:
            if route_id in cls.VISA_ROUTES:
                found = [
                    m
                    for kw in cls.ROUTE_KEYWORDS[route_id]
                    if (m := cls._keyword_re(kw).search(text))
                ]
                score = (len(found), max((len(m.group()) for m in found), default=0))
                if score > best_score:
                    best, best_score = route_id, score
                    has_it = any(cls._has_it(text, m.start(), m.end()) for m in found)
        return best, best_score[0], has_it

    @classmethod
    def _best_business(cls, text: str) -> tuple[str, int]:
        """(business route, number of its keywords). The first route wins a tie."""
        best, best_count = "", 0
        # RPTKA and DKPTKA are also TKA matters; the "digital" of a digital nomad is not a digital business.
        text = text.replace("ptka", "ptka tka")
        text = re.sub(
            r"digital nomad|nomad[ei]? digital[ei]?", " ", cls._FALSE_FRIENDS.sub(" ", text)
        )
        for route_id, keywords in cls.ROUTE_KEYWORDS.items():
            if route_id not in cls.VISA_ROUTES:
                # "posso" holds "oss" and "barang" holds "bar": the shortest keywords match whole words only.
                count = sum(
                    bool(cls._keyword_re(kw).search(text)) if len(kw) <= 3 else kw in text
                    for kw in keywords
                )
                if count > best_count:
                    best, best_count = route_id, count
        return best, best_count

    def match_golden_route(self, query: str) -> GoldenRoute | None:
        """
        Match user query to a predefined golden route.

        An official visa code wins over the words. A code with no route of its own rules
        out every visa route: no route is better than the facts of another visa. Only a
        visa on arrival (B1) leaves a KITAS asked by name: it is where one starts from.

        Between a visa and a business, the route with most keywords wins and the visa wins
        a tie. The business keeps its question when no visa is spoken of ("a cafe for
        digital nomads") and when the visa is only the one the person already holds
        ("open a bar with an E33G"). The route that loses is not lost: see second_route.
        """
        route_id, _ = self._match(query)
        if not route_id:
            return None
        logger.info(f"Matched golden route: {route_id}")
        return self.GOLDEN_ROUTES[route_id]

    def second_route(self, query: str) -> GoldenRoute | None:
        """
        The other route of a question that names a visa and a business.

        "Can I work from a bar with an E33G?" asks about the visa, "can I open a bar with
        an E33G?" about the bar. The words do not tell them apart, so the context carries
        both texts and match_golden_route only says which one comes first.
        """
        _, second = self._match(query)
        return self.GOLDEN_ROUTES[second] if second else None

    def _match(self, query: str) -> tuple[str, str]:
        """(the route of the question, the other one when it names both a visa and a business)."""
        codes = self._visa_codes(query)
        text = query.lower()
        visa, visa_count, has_it = self._best_visa(self._FALSE_FRIENDS.sub(" ", text))
        coded = next(
            ((self.VISA_CODE_ROUTES[c], h) for c, h in codes if c in self.VISA_CODE_ROUTES), None
        )
        if coded:
            visa, visa_count, has_it = coded[0], max(visa_count, 1), coded[1]
            # E33 alone is a family too: "E33 retirement visa" is E33E.
            if visa == "visa_second_home" and re.search(r"retire|pension|pensiun|lansia", text):
                visa = "visa_retirement_e33e"
            elif visa == "visa_second_home" and re.search(r"nomad|remote work", text):
                visa = "visa_digital_nomad_e33g"
        elif codes and not (visa in self.KITAS_ROUTES and all(code[0] == "B" for code, _ in codes)):
            visa = ""

        business, business_count = self._best_business(text)
        if not (visa and business and self.names_a_visa(query)):
            return business or visa, ""
        if has_it or visa_count < business_count:
            return business, visa
        return visa, business

    def format_golden_route(self, route: GoldenRoute) -> str:
        """Format golden route for LLM context."""
        lines = [
            f"\n[GOLDEN ROUTE: {route.name}]",
            f"Description: {route.description}",
            "\nRecommended Path:",
        ]

        for i, step in enumerate(route.path, 1):
            lines.append(f"  {i}. {step}")

        if route.key_conditions:
            lines.append("\nKey Conditions:")
            for cond in route.key_conditions:
                lines.append(f"  ⚠️ {cond}")

        if route.estimated_timeline_months:
            weeks = route.estimated_timeline_months * 4
            if weeks <= 4:
                lines.append(f"\nEstimated Timeline: from {weeks:.0f} week(s)")
            else:
                lines.append(
                    f"\nEstimated Timeline: from {route.estimated_timeline_months:.1f} months",
                )

        if route.estimated_cost_range_usd:
            low, high = route.estimated_cost_range_usd
            lines.append(f"Estimated Cost: ${low:,} - ${high:,} USD")

        lines.append("")
        return "\n".join(lines)

    def build_graph_summary(
        self,
        entities: list[dict],
        relationships: list[dict],
        query_mentions: list[tuple[str, str]],
        golden_route: GoldenRoute | None = None,
        second_route: GoldenRoute | None = None,
    ) -> str:
        """
        Build a human-readable summary of the KG context for the LLM.
        Includes golden route if matched.
        """
        if not entities and not relationships and not golden_route:
            return ""

        lines = ["[KNOWLEDGE GRAPH CONTEXT]"]

        # Include golden route if matched
        if golden_route:
            lines.append(self.format_golden_route(golden_route))
        if second_route:
            lines.append("The question also names this:")
            lines.append(self.format_golden_route(second_route))

        # Group entities by type
        entity_by_type = {}
        for e in entities:
            etype = e.get("entity_type", "unknown")
            if etype not in entity_by_type:
                entity_by_type[etype] = []
            entity_by_type[etype].append(e["name"])

        if entity_by_type:
            lines.append("\nEntities found:")
            for etype, names in entity_by_type.items():
                names_str = ", ".join(names[:5])
                if len(names) > 5:
                    names_str += f" (+{len(names) - 5} more)"
                lines.append(f"  - {etype}: {names_str}")

        # Key relationships
        if relationships:
            lines.append("\nKey relationships:")
            seen_rels = set()
            for rel in relationships[:15]:  # Limit to avoid context bloat
                rel_str = (
                    f"{rel['source_name']} --[{rel['relationship_type']}]--> {rel['target_name']}"
                )
                if rel_str not in seen_rels:
                    seen_rels.add(rel_str)
                    lines.append(f"  - {rel_str}")

        lines.append("")
        return "\n".join(lines)

    async def get_context_for_query(
        self,
        query: str,
        max_depth: int = 2,
        max_entities: int = 10,
    ) -> KGContext:
        """
        Main entry point: Get KG context for a user query.

        Args:
            query: User's question
            max_depth: How many hops to traverse (1-2)
            max_entities: Max entities to include

        Returns:
            KGContext with entities, relationships, chunk IDs, summary, and golden_route
        """
        # Step 0: Check for golden route match first
        golden_route = self.match_golden_route(query)

        # Step 1: Extract entity mentions from query
        mentions = self.extract_entities_from_query(query)

        if not mentions and not golden_route:
            logger.debug(f"No entity mentions found in query: {query[:100]}")
            return KGContext(
                entities_found=[],
                relationships=[],
                source_chunk_ids=[],
                graph_summary="",
                confidence=0.0,
                golden_route=None,
            )

        logger.info(f"Extracted {len(mentions)} entity mentions from query")

        # Step 2: Find matching KG entities
        kg_entities = await self.find_kg_entities(mentions) if mentions else []

        # Step 3: Get related entities (graph traversal)
        if kg_entities:
            entity_ids = [e["entity_id"] for e in kg_entities]
            related_entities, relationships = await self.get_related_entities(
                entity_ids,
                max_depth=max_depth,
                limit=max_entities * 2,
            )
        else:
            related_entities, relationships = [], []

        all_entities = kg_entities + related_entities

        # Step 4: Get source chunk IDs
        all_entity_ids = [e["entity_id"] for e in all_entities]
        chunk_ids = await self.get_source_chunks(all_entity_ids)

        # Step 5: Build summary for LLM (include golden route if found)
        graph_summary = self.build_graph_summary(
            all_entities,
            relationships,
            mentions,
            golden_route,
            second_route=self.second_route(query),
        )

        # Calculate confidence based on match quality
        if kg_entities:
            avg_confidence = sum(e.get("confidence", 0.5) for e in kg_entities) / len(kg_entities)
        elif golden_route:
            avg_confidence = 0.8  # High confidence for golden route match
        else:
            avg_confidence = 0.0

        logger.info(
            f"KG context: {len(all_entities)} entities, "
            f"{len(relationships)} relationships, {len(chunk_ids)} chunks, "
            f"golden_route={'matched' if golden_route else 'none'}",
        )

        return KGContext(
            entities_found=all_entities[:max_entities],
            relationships=relationships,
            source_chunk_ids=chunk_ids[:50],  # Limit chunk IDs
            graph_summary=graph_summary,
            confidence=avg_confidence,
            golden_route=golden_route,
        )
