export interface KbliOpenDataRow {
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

/** OWASP CSV Injection prefixes: ASCII & fullwidth triggers, control chars, or leading space before triggers. */
export const CSV_FORMULA_PREFIX_RE =
  /^[=+\-@\t\r\n\uFF1D\uFF0B\uFF0D\uFF20]|^\s+[=+\-@\uFF1D\uFF0B\uFF0D\uFF20]/;

export const KBLI_CSV_HEADERS = [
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

export function csvCell(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "";
  let str = String(value);
  if (CSV_FORMULA_PREFIX_RE.test(str)) {
    str = `'${str}`;
  }
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function formatKbliCsv(rows: KbliOpenDataRow[]): string {
  const lines: string[] = [KBLI_CSV_HEADERS.join(",")];
  for (const row of rows) {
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
  return lines.join("\r\n");
}
