import { NextRequest, NextResponse } from "next/server";
import {
  getAllCodes,
  getKbliDatasetLastModified,
} from "@/lib/kbli-data.server";
import { ENGLISH_TITLES } from "@/lib/kbli-english";
import { ENGLISH_TITLES_GENERATED } from "@/lib/kbli-english-generated";
import type { KBLICode } from "@/lib/kbli-types";

const OPEN_DATA_HEADERS = {
  "Cache-Control": "public, s-maxage=3600, stale-while-revalidate=86400",
  "Access-Control-Allow-Origin": "*",
  "X-Content-Type-Options": "nosniff",
} as const;

const BALI_POSTURE_MAP: Record<string, string> = {
  CHIUSO_BALI: "conservative_closure_bali",
  CHIUSO_BALI_PROPOSTO: "closure_proposed_bali",
  CHIUSO_MORATORIA_BALI: "blocked_moratorium_bali",
  BLOCCATO_CLASSE_RISCHIO: "blocked_moratorium_bali",
  CHIUSO_PMA_NO_BESAR: "reserved_msme_closed_to_pma",
  CHIUSO_REGOLATORE_SETTORIALE: "closed_sector_regulator",
  TERTUTUP: "closed",
  TERBATAS: "restricted",
  ATTENZIONE_FASCIA_BALI: "restricted_warning",
  BLOCCATO_DIPENDE_SCOPE: "conditional_verify_scope",
  NON_CLASSIFICABILE: "not_classifiable",
  OK_or_HIGHER_RISK: "open_or_higher_risk",
  APERTO_BALI_RISCHIO_ALTO: "open_or_higher_risk",
};

interface KbliOpenDataRow {
  code: string;
  title_en: string;
  title_id: string;
  section: string | null;
  pma_status: string;
  pma_max_foreign: number | "special" | null;
  pma_verification_status: "located" | "declared_gap";
  risk_tiers: string[];
  bali_posture: string;
  official_basis: string | null;
  url: string;
}

function resolveBaliPosture(c: KBLICode): string {
  const status = c.baliL4?.status;
  if (!status) return "not_verified";
  return BALI_POSTURE_MAP[status] ?? "not_verified";
}

function resolveRiskTiers(c: KBLICode): string[] {
  const seen: string[] = [];
  for (const entry of c.licensing) {
    if (entry.riskCategory && !seen.includes(entry.riskCategory)) {
      seen.push(entry.riskCategory);
    }
  }
  return seen.length > 0 ? seen : ["Not classified"];
}

function toFlatRow(c: KBLICode): KbliOpenDataRow {
  const isDeclaredGap = c.pma.verificationStatus === "declared_gap";
  const pmaStatus =
    isDeclaredGap || c.pma.status === "unknown"
      ? "NOT_VERIFIED"
      : c.pma.status;

  let pmaMaxForeign: number | "special" | null = null;
  if (!isDeclaredGap && c.pma.capVerified) {
    if (typeof c.pma.maxForeign === "number" && Number.isFinite(c.pma.maxForeign)) {
      pmaMaxForeign = c.pma.maxForeign;
    } else if (c.pma.maxForeign === "special" && c.pma.capSpecial) {
      pmaMaxForeign = "special";
    }
  }

  const titleEn =
    ENGLISH_TITLES[c.code] ?? ENGLISH_TITLES_GENERATED[c.code] ?? c.titleEn;

  return {
    code: c.code,
    title_en: titleEn,
    title_id: c.titleId,
    section: c.section,
    pma_status: pmaStatus,
    pma_max_foreign: pmaMaxForeign,
    pma_verification_status: c.pma.verificationStatus,
    risk_tiers: resolveRiskTiers(c),
    bali_posture: resolveBaliPosture(c),
    official_basis: isDeclaredGap ? null : c.pma.officialBasis,
    url: `https://balizero.com/kbli/${c.code}`,
  };
}

export async function GET(request: NextRequest) {
  const { searchParams } = request.nextUrl;
  const codeParam = searchParams.get("code")?.trim() ?? "";
  const queryParam = searchParams.get("q")?.trim().toLowerCase() ?? "";
  const baliRestrictedParam = searchParams.get("bali_restricted")?.trim() ?? "";
  const limitParam = searchParams.get("limit")?.trim() ?? "";

  const allCodes = getAllCodes();
  const lastModified = getKbliDatasetLastModified()
    .toISOString()
    .slice(0, 10);

  let filtered = allCodes;

  if (codeParam) {
    filtered = filtered.filter((c) => c.code === codeParam);
  }

  if (baliRestrictedParam === "1" || baliRestrictedParam === "true") {
    filtered = filtered.filter((c) => c.baliL4?.blocked === true);
  }

  let rows = filtered.map(toFlatRow);

  if (queryParam) {
    rows = rows.filter(
      (row) =>
        row.code.toLowerCase().includes(queryParam) ||
        row.title_en.toLowerCase().includes(queryParam) ||
        row.title_id.toLowerCase().includes(queryParam),
    );
  }

  const total = rows.length;

  if (/^\d+$/.test(limitParam)) {
    const parsedLimit = Number(limitParam);
    if (parsedLimit > 0) {
      rows = rows.slice(0, parsedLimit);
    }
  }

  return NextResponse.json(
    {
      schema_version: "1.0",
      license: "CC-BY-4.0",
      entity: "PT BAYU BALI NOL (trading as Bali Zero)",
      source_url: "https://balizero.com/kbli",
      last_modified: lastModified,
      total,
      count: rows.length,
      data: rows,
    },
    { headers: OPEN_DATA_HEADERS },
  );
}
