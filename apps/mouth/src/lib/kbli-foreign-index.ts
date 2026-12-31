import {
  getAllCodes,
  getCode,
  getKbliDatasetLastModified,
} from "@/lib/kbli-data.server";
import { ENGLISH_TITLES } from "@/lib/kbli-english";
import { ENGLISH_TITLES_GENERATED } from "@/lib/kbli-english-generated";
import type { KBLICode } from "@/lib/kbli-types";

/** Curated 50 high-demand KBLI 2025 codes evaluated by foreign investors in Indonesia & Bali. */
export const TOP_50_FOREIGN_KBLI_CODES = [
  "55203", "55101", "55102", "55103", "55204", "55209", "55901", "56101", "56210", "56301",
  "56303", "56400", "70201", "70202", "70209", "73100", "73201", "73300", "74191", "74192",
  "74209", "68111", "68112", "68210", "68292", "41011", "41017", "41019", "71101", "62110",
  "62191", "62194", "62199", "62201", "62204", "63101", "63102", "63900", "47901", "77100",
  "79110", "79121", "82300", "85510", "85575", "85593", "93116", "93119", "96230", "46901",
] as const;

export type PmaDisplayStatus = "TERBUKA" | "TERBATAS" | "TERTUTUP" | "NOT_VERIFIED";
export type BaliPostureTone = "closed" | "caution" | "open" | "unverified";

export interface ForeignOwnershipIndexEntry {
  code: string;
  titleId: string;
  titleEn: string;
  section: string | null;
  sectionName: string | null;
  pmaDisplayStatus: PmaDisplayStatus;
  pmaMaxForeignDisplay: string;
  riskTiers: string;
  baliPosture: string;
  baliTone: BaliPostureTone;
  kbli2020Ancestors: string[];
}

/** Lean client projection omitting unused section metadata (~81 KB smaller SSR payload). */
export type ForeignOwnershipFinderRow = Omit<
  ForeignOwnershipIndexEntry,
  "section" | "sectionName"
>;

export function toFinderRow(
  entry: ForeignOwnershipIndexEntry,
): ForeignOwnershipFinderRow {
  return {
    code: entry.code,
    titleId: entry.titleId,
    titleEn: entry.titleEn,
    pmaDisplayStatus: entry.pmaDisplayStatus,
    pmaMaxForeignDisplay: entry.pmaMaxForeignDisplay,
    riskTiers: entry.riskTiers,
    baliPosture: entry.baliPosture,
    baliTone: entry.baliTone,
    kbli2020Ancestors: entry.kbli2020Ancestors,
  };
}

export interface ForeignOwnershipSummary {
  totalCodes: number;
  pmaVerifiedCount: number;
  pmaUnverifiedCount: number;
  ossScopedCount: number;
  baliClosedCount: number;
  baliRestrictedCount: number;
  datasetLastModified: string;
}

const BALI_POSTURE_MAP: Record<string, readonly [string, BaliPostureTone]> = {
  CHIUSO_BALI: ["Conservative Bali posture: Closed to PT PMA (Bali 18-sector list)", "closed"],
  CHIUSO_PMA_NO_BESAR: ["Conservative Bali posture: Reserved for UMKM — closed to PT PMA", "closed"],
  CHIUSO_MORATORIA_BALI: ["Conservative Bali posture: Flagged under Bali moratorium review", "closed"],
  CHIUSO_REGOLATORE_SETTORIALE: ["Conservative Bali posture: Closed by sectoral regulator", "closed"],
  CHIUSO_BALI_PROPOSTO: ["Conservative Bali posture: Proposed Bali closure (verify OSS)", "closed"],
  BLOCCATO_CLASSE_RISCHIO: ["Conservative Bali posture: Restricted by risk-class posture", "closed"],
  TERTUTUP: ["Conservative Bali posture: Closed to PT PMA", "closed"],
  ATTENZIONE_FASCIA_BALI: ["Conservative Bali posture: Off 18-sector closure list — verify OSS & zoning", "caution"],
  BLOCCATO_DIPENDE_SCOPE: ["Conservative Bali posture: Scope-dependent — verify OSS sub-activity", "caution"],
  TERBATAS: ["Conservative Bali posture: Restricted — verify Bali conditions", "caution"],
  NON_CLASSIFICABILE: ["Conservative Bali posture: Collision audit pending — verify OSS", "caution"],
  APERTO_BALI_RISCHIO_ALTO: ["Conservative Bali posture: High-risk tier — verify Bali zoning", "open"],
  OK_or_HIGHER_RISK: ["Conservative Bali posture: Not on Bali closure list — verify zoning", "open"],
};

function resolvePmaDisplay(pma: KBLICode["pma"]): {
  pmaDisplayStatus: PmaDisplayStatus;
  pmaMaxForeignDisplay: string;
} {
  if (pma.verificationStatus !== "located" || pma.status === "unknown") {
    return { pmaDisplayStatus: "NOT_VERIFIED", pmaMaxForeignDisplay: "Not verified" };
  }
  const pmaDisplayStatus: PmaDisplayStatus =
    pma.status === "open" ? "TERBUKA" : pma.status === "restricted" ? "TERBATAS" : "TERTUTUP";
  if (!pma.capVerified) return { pmaDisplayStatus, pmaMaxForeignDisplay: "Not verified" };
  if (pma.capSpecial && pma.maxForeign === "special") {
    return { pmaDisplayStatus, pmaMaxForeignDisplay: "Special conditions" };
  }
  if (typeof pma.maxForeign === "number" && Number.isFinite(pma.maxForeign)) {
    if (pma.status === "closed" || pma.maxForeign === 0) {
      return { pmaDisplayStatus, pmaMaxForeignDisplay: "0% (Closed to PMA)" };
    }
    if (pma.status === "restricted" && pma.maxForeign === 100) {
      return { pmaDisplayStatus, pmaMaxForeignDisplay: "Conditions apply" };
    }
    return { pmaDisplayStatus, pmaMaxForeignDisplay: `${pma.maxForeign}%` };
  }
  return { pmaDisplayStatus, pmaMaxForeignDisplay: pma.status === "closed" ? "0% (Closed to PMA)" : "Not verified" };
}

function resolveRiskTiers(licensing: KBLICode["licensing"]): string {
  const seen: string[] = [];
  for (const row of licensing) {
    if (row.riskCategory && !seen.includes(row.riskCategory)) seen.push(row.riskCategory);
  }
  return seen.length > 0 ? seen.join(" / ") : "Not classified";
}

function resolveBaliPosture(record: KBLICode): { baliPosture: string; baliTone: BaliPostureTone } {
  const l4 = record.baliL4;
  if (!l4) return { baliPosture: "Not verified (national PMA gap — verify OSS & zoning)", baliTone: "unverified" };
  if (
    record.pma.verificationStatus === "located" &&
    (record.pma.status === "closed" || (record.pma.capVerified && record.pma.maxForeign === 0)) &&
    !l4.blocked
  ) {
    return { baliPosture: "Conservative Bali posture: Closed to PT PMA (0% foreign cap)", baliTone: "closed" };
  }
  const mapped = BALI_POSTURE_MAP[l4.status];
  if (mapped) {
    const qualifier = l4.closure?.scopeQualifier?.trim();
    const label = qualifier ? `${mapped[0]} — ${qualifier}` : mapped[0];
    return { baliPosture: label, baliTone: mapped[1] };
  }
  return {
    baliPosture: l4.blocked ? "Conservative Bali posture: Closed to PT PMA" : "Conservative Bali posture: Verify Bali OSS & zoning",
    baliTone: l4.blocked ? "closed" : "caution",
  };
}

export function deriveForeignOwnershipEntry(record: KBLICode): ForeignOwnershipIndexEntry {
  const { pmaDisplayStatus, pmaMaxForeignDisplay } = resolvePmaDisplay(record.pma);
  const { baliPosture, baliTone } = resolveBaliPosture(record);
  const kbli2020Ancestors = Array.isArray(record.transition?.bpsCrosswalk?.codes)
    ? record.transition.bpsCrosswalk.codes.filter((c): c is string => typeof c === "string" && c.trim().length > 0)
    : [];
  return {
    code: record.code,
    titleId: record.titleId,
    titleEn: ENGLISH_TITLES[record.code] ?? ENGLISH_TITLES_GENERATED[record.code] ?? record.titleId,
    section: record.section,
    sectionName: record.sectionName,
    pmaDisplayStatus,
    pmaMaxForeignDisplay,
    riskTiers: resolveRiskTiers(record.licensing),
    baliPosture,
    baliTone,
    kbli2020Ancestors,
  };
}

export function buildAllForeignOwnershipEntries(): ForeignOwnershipIndexEntry[] {
  return getAllCodes().map((record) => deriveForeignOwnershipEntry(record));
}

export function buildForeignOwnershipIndex(): { summary: ForeignOwnershipSummary; entries: ForeignOwnershipIndexEntry[] } {
  const allCodes = getAllCodes();
  let pmaVerifiedCount = 0;
  let ossScopedCount = 0;
  let baliClosedCount = 0;
  let baliRestrictedCount = 0;
  for (const item of allCodes) {
    if (item.pma.verificationStatus === "located") pmaVerifiedCount++;
    if (!item.provenance?.licensing.noOssScope) ossScopedCount++;
    if (item.baliL4?.blocked) baliClosedCount++;
    else if (item.baliL4 && item.baliL4.status !== "OK_or_HIGHER_RISK") baliRestrictedCount++;
  }
  const entries = TOP_50_FOREIGN_KBLI_CODES.map((code) => {
    const record = getCode(code);
    if (!record) throw new Error(`kbli-foreign-index: missing canonical KBLI code ${code}`);
    return deriveForeignOwnershipEntry(record);
  });
  return {
    summary: {
      totalCodes: allCodes.length,
      pmaVerifiedCount,
      pmaUnverifiedCount: allCodes.length - pmaVerifiedCount,
      ossScopedCount,
      baliClosedCount,
      baliRestrictedCount,
      datasetLastModified: getKbliDatasetLastModified().toISOString().split("T")[0],
    },
    entries,
  };
}
