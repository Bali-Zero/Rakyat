import { NextRequest, NextResponse } from "next/server";
import { GET as getKbliJson } from "../kbli-2025.json/route";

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

const FORMULA_PREFIX_RE = /^[=+\-@\t\r]/;

const CSV_HEADERS = [
  "code",
  "title_en",
  "title_id",
  "section",
  "pma_status",
  "pma_max_foreign",
  "pma_verification_status",
  "risk_tiers",
  "bali_posture",
  "official_basis",
  "url",
] as const;

function csvCell(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "";
  let str = String(value);
  if (FORMULA_PREFIX_RE.test(str)) {
    str = `'${str}`;
  }
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export async function GET(request: NextRequest) {
  const jsonUrl = new URL(request.url);
  jsonUrl.searchParams.delete("limit");
  const jsonResponse = await getKbliJson(new NextRequest(jsonUrl));
  const payload = (await jsonResponse.json()) as { data: KbliOpenDataRow[] };

  const lines: string[] = [CSV_HEADERS.join(",")];
  for (const row of payload.data) {
    lines.push(
      [
        csvCell(row.code),
        csvCell(row.title_en),
        csvCell(row.title_id),
        csvCell(row.section),
        csvCell(row.pma_status),
        csvCell(row.pma_max_foreign),
        csvCell(row.pma_verification_status),
        csvCell(row.risk_tiers.join(" / ")),
        csvCell(row.bali_posture),
        csvCell(row.official_basis),
        csvCell(row.url),
      ].join(","),
    );
  }

  return new NextResponse(lines.join("\r\n"), {
    headers: {
      "Content-Type": "text/csv; charset=utf-8",
      "Content-Disposition":
        'attachment; filename="bali-zero-kbli-2025-index.csv"',
      "Cache-Control": "public, s-maxage=3600, stale-while-revalidate=86400",
      "Access-Control-Allow-Origin": "*",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
