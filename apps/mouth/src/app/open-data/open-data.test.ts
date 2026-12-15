import fs from "node:fs";
import path from "node:path";
import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";
import { GET as getKbliJson } from "./kbli-2025.json/route";
import { GET as getKbliCsv } from "./kbli-2025.csv/route";
import { GET as getPricingJson } from "./pricing.json/route";
import {
  CSV_FORMULA_PREFIX_RE,
  formatKbliCsv,
} from "@/lib/kbli-open-data-csv";

interface KbliFlatRow {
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

function parseIdr(raw: string): number {
  return Number(raw.replace(/[^\d]/g, ""));
}

/** RFC-4180 CSV parser for verifying row/column integrity and cell values. */
function parseRfc4180Csv(input: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let inQuotes = false;

  for (let i = 0; i < input.length; i++) {
    const ch = input[i];
    if (inQuotes) {
      if (ch === '"') {
        if (input[i + 1] === '"') {
          field += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else {
        field += ch;
      }
      continue;
    }

    if (ch === '"') {
      inQuotes = true;
    } else if (ch === ",") {
      row.push(field);
      field = "";
    } else if (ch === "\r" && input[i + 1] === "\n") {
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
      i++;
    } else if (ch === "\n") {
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else {
      field += ch;
    }
  }
  row.push(field);
  rows.push(row);
  return rows;
}

const EXPECTED_CACHE_CONTROL =
  "public, s-maxage=3600, stale-while-revalidate=86400";

describe("/open-data public endpoints & discovery manifests", () => {
  it("returns all 1,559 KBLI 2025 rows with strict PMA honesty and CORS/cache headers", async () => {
    const res = await getKbliJson(
      new NextRequest("https://balizero.com/open-data/kbli-2025.json"),
    );

    expect(res.status).toBe(200);
    expect(res.headers.get("Access-Control-Allow-Origin")).toBe("*");
    expect(res.headers.get("Cache-Control")).toBe(EXPECTED_CACHE_CONTROL);
    expect(res.headers.get("X-Content-Type-Options")).toBe("nosniff");

    const body = (await res.json()) as {
      schema_version: string;
      license: string;
      entity: string;
      last_modified: string;
      total: number;
      count: number;
      data: KbliFlatRow[];
    };

    expect(body.schema_version).toBe("1.0");
    expect(body.license).toBe("CC-BY-4.0");
    expect(body.entity).toBe("PT BAYU BALI NOL (trading as Bali Zero)");
    expect(body.last_modified).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(body.total).toBe(1559);
    expect(body.count).toBe(1559);
    expect(body.data).toHaveLength(1559);

    const byCode = new Map(body.data.map((r) => [r.code, r]));

    // 55203: Villa Rental — 0% foreign ownership (TERBATAS / Perpres 49/2021 Lampiran II), NEVER 100%
    const row55203 = byCode.get("55203")!;
    expect(row55203).toBeDefined();
    expect(["closed", "restricted"]).toContain(row55203.pma_status);
    expect(row55203.pma_max_foreign).toBe(0);
    expect(row55203.pma_max_foreign).not.toBe(100);
    expect(row55203.pma_verification_status).toBe("located");
    expect(row55203.bali_posture).toBe("reserved_msme_closed_to_pma");
    expect(row55203.risk_tiers).toEqual(["Menengah Rendah"]);
    expect(row55203.title_en).toBe("Villa Rental");

    // 70209: declared_gap nationally + conservative Bali closure
    const row70209 = byCode.get("70209")!;
    expect(row70209).toBeDefined();
    expect(row70209.pma_status).toBe("NOT_VERIFIED");
    expect(row70209.pma_max_foreign).toBeNull();
    expect(row70209.pma_verification_status).toBe("declared_gap");
    expect(row70209.official_basis).toBeNull();
    expect(row70209.bali_posture).toBe("conservative_closure_bali");

    // Every declared_gap code withholds status and cap; every row has risk_tiers and clean bali_posture
    const rawPipelineSymbols =
      /OK_or_HIGHER_RISK|CHIUSO_BALI|ATTENZIONE_FASCIA_BALI|CHIUSO_PMA_NO_BESAR|CHIUSO_MORATORIA_BALI/;
    for (const row of body.data) {
      if (row.pma_verification_status === "declared_gap") {
        expect(row.pma_status).toBe("NOT_VERIFIED");
        expect(row.pma_max_foreign).toBeNull();
        expect(row.official_basis).toBeNull();
      }
      expect(row.risk_tiers.length).toBeGreaterThan(0);
      expect(row.bali_posture).not.toMatch(rawPipelineSymbols);
      expect(row.url).toBe(`https://balizero.com/kbli/${row.code}`);
    }
  });

  it("supports ?code=, ?q=, ?bali_restricted=1, and ?limit= query filters", async () => {
    const codeRes = await getKbliJson(
      new NextRequest(
        "https://balizero.com/open-data/kbli-2025.json?code=55203",
      ),
    );
    const codeBody = (await codeRes.json()) as {
      total: number;
      data: KbliFlatRow[];
    };
    expect(codeBody.total).toBe(1);
    expect(codeBody.data[0]?.code).toBe("55203");
    expect(codeBody.data[0]?.pma_max_foreign).toBe(0);

    const qRes = await getKbliJson(
      new NextRequest("https://balizero.com/open-data/kbli-2025.json?q=villa"),
    );
    const qBody = (await qRes.json()) as { data: KbliFlatRow[] };
    expect(qBody.data.some((r) => r.code === "55203")).toBe(true);

    const baliRes = await getKbliJson(
      new NextRequest(
        "https://balizero.com/open-data/kbli-2025.json?bali_restricted=1",
      ),
    );
    const baliBody = (await baliRes.json()) as {
      total: number;
      data: KbliFlatRow[];
    };
    const baliCodes = new Set(baliBody.data.map((r) => r.code));
    expect(baliCodes.has("70209")).toBe(true);
    expect(baliCodes.has("55203")).toBe(true);
    expect(baliCodes.has("68210")).toBe(false);
    expect(baliBody.total).toBe(baliBody.data.length);

    const limitRes = await getKbliJson(
      new NextRequest(
        "https://balizero.com/open-data/kbli-2025.json?limit=50",
      ),
    );
    const limitBody = (await limitRes.json()) as {
      total: number;
      count: number;
      data: KbliFlatRow[];
    };
    expect(limitBody.total).toBe(1559);
    expect(limitBody.count).toBe(50);
    expect(limitBody.data).toHaveLength(50);
  });

  it("exports RFC-4180 CSV with header + 1,559 rows, ?bali_restricted=1 filter, and formula neutralization", async () => {
    const res = await getKbliCsv(
      new NextRequest("https://balizero.com/open-data/kbli-2025.csv"),
    );

    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toBe("text/csv; charset=utf-8");
    expect(res.headers.get("Content-Disposition")).toBe(
      'attachment; filename="bali-zero-kbli-2025-index.csv"',
    );
    expect(res.headers.get("Access-Control-Allow-Origin")).toBe("*");
    expect(res.headers.get("Cache-Control")).toBe(EXPECTED_CACHE_CONTROL);
    expect(res.headers.get("X-Content-Type-Options")).toBe("nosniff");

    const csvText = await res.text();
    const rows = parseRfc4180Csv(csvText);
    // 1 header + 1,559 data rows
    expect(rows).toHaveLength(1560);
    expect(rows[0]).toEqual([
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
    ]);

    const codeIdx = 0;
    const pmaStatusIdx = 4;
    const maxForeignIdx = 5;
    const row55203 = rows.find((r) => r[codeIdx] === "55203");
    const row70209 = rows.find((r) => r[codeIdx] === "70209");
    expect(row55203?.[maxForeignIdx]).toBe("0");
    expect(row70209?.[pmaStatusIdx]).toBe("NOT_VERIFIED");
    expect(row70209?.[maxForeignIdx]).toBe("");

    // Every parsed row has 11 columns and no raw un-escaped Excel formula prefix
    for (const row of rows.slice(1)) {
      expect(row).toHaveLength(11);
      for (const cell of row) {
        expect(cell).not.toMatch(CSV_FORMULA_PREFIX_RE);
      }
    }

    // Adversarial OWASP CSV-injection check executed against serializer + RFC-4180 parser
    const hostilePayloads = [
      "=1+1",
      "+cmd|' /C calc'!A0",
      "-2+3",
      "@SUM(1+1)*cmd",
      "\t=1+1",
      "\r=1+1",
      "\n=1+1",
      " =1+1",
      "\uFF1D1+1",
      "\uFF0B1+1",
      "\uFF0D1+1",
      "\uFF20SUM(1,2)",
    ];
    const hostileCsv = formatKbliCsv(
      hostilePayloads.map((payload, idx) => ({
        code: `9900${idx}`,
        title_en: payload,
        title_id: payload,
        section: "M",
        pma_status: "TERBUKA",
        pma_max_foreign: 100,
        pma_verification_status: "located",
        risk_tiers: ["Rendah"],
        bali_posture: "open_or_higher_risk",
        official_basis: payload,
        url: "https://balizero.com/kbli/99000",
      })),
    );
    const parsedHostile = parseRfc4180Csv(hostileCsv);
    expect(parsedHostile).toHaveLength(hostilePayloads.length + 1);
    for (let i = 0; i < hostilePayloads.length; i++) {
      const parsedRow = parsedHostile[i + 1];
      expect(parsedRow[1]).toBe(`'${hostilePayloads[i]}`);
      expect(parsedRow[2]).toBe(`'${hostilePayloads[i]}`);
      expect(parsedRow[9]).toBe(`'${hostilePayloads[i]}`);
      expect(parsedRow[1]).not.toMatch(CSV_FORMULA_PREFIX_RE);
    }
  });

  it("supports ?bali_restricted=1 on CSV matching JSON count", async () => {
    const jsonRes = await getKbliJson(
      new NextRequest(
        "https://balizero.com/open-data/kbli-2025.json?bali_restricted=1",
      ),
    );
    const jsonBody = (await jsonRes.json()) as { total: number };

    const csvRes = await getKbliCsv(
      new NextRequest(
        "https://balizero.com/open-data/kbli-2025.csv?bali_restricted=1",
      ),
    );
    const csvRows = parseRfc4180Csv(await csvRes.text());
    expect(csvRows).toHaveLength(jsonBody.total + 1);
  });

  it("serves live SSOT pricing.json with PT PMA 25M, SLHS 10M, E33G 13M and no PII", async () => {
    const res = await getPricingJson();

    expect(res.status).toBe(200);
    expect(res.headers.get("Access-Control-Allow-Origin")).toBe("*");
    expect(res.headers.get("Cache-Control")).toBe(EXPECTED_CACHE_CONTROL);
    expect(res.headers.get("X-Content-Type-Options")).toBe("nosniff");

    const rawText = await res.text();
    const body = JSON.parse(rawText) as {
      schema_version: string;
      license: string;
      entity: string;
      currency: string;
      source_url: string;
      _source?: unknown;
      _note?: unknown;
      company_services: Record<string, { price: string }>;
      services_by_category: {
        company_services: Record<string, { price: string }>;
        kitas_permits: Record<string, { price: string }>;
      };
    };

    expect(body.schema_version).toBe("1.0");
    expect(body.license).toBe("CC-BY-4.0");
    expect(body.entity).toBe("PT BAYU BALI NOL (trading as Bali Zero)");
    expect(body.currency).toBe("IDR");
    expect(body.source_url).toBe("https://balizero.com/services");
    expect(body._source).toBeUndefined();
    expect(body._note).toBeUndefined();

    expect(parseIdr(body.company_services["company-pma"].price)).toBe(25000000);
    expect(
      parseIdr(
        body.services_by_category.company_services[
          "SLHS (Sertifikat Laik Higiene Sanitasi)"
        ].price,
      ),
    ).toBe(10000000);
    expect(
      parseIdr(
        body.services_by_category.kitas_permits[
          "E33G Remote Worker (Offshore)"
        ].price,
      ),
    ).toBe(13000000);

    // Zero PII & forbidden corporate names
    expect(rawText).not.toMatch(/PT\s+Bali\s+Zero\s+(?:Indonesia|Investama)/i);
    expect(rawText).not.toMatch(/hello@balizero\.com/i);
    expect(rawText).not.toMatch(/\b\d{16}\b/); // NIK / KTP 16-digit pattern
  });

  it("publishes valid .well-known/mcp.json, .well-known/ai-plugin.json, and llms.txt discovery files", () => {
    const mcpRaw = fs.readFileSync(
      path.join(process.cwd(), "public/.well-known/mcp.json"),
      "utf8",
    );
    const mcp = JSON.parse(mcpRaw) as {
      schema_version: string;
      provider: string;
      license: string;
      auth: { type: string };
      resources: Array<{ path: string }>;
    };
    expect(mcp.schema_version).toBe("1.0");
    expect(mcp.provider).toBe("PT BAYU BALI NOL (trading as Bali Zero)");
    expect(mcp.license).toBe("CC-BY-4.0");
    expect(mcp.auth.type).toBe("none");
    const resourcePaths = mcp.resources.map((r) => r.path);
    expect(resourcePaths).toEqual(
      expect.arrayContaining([
        "/llms.txt",
        "/llms-kbli.txt",
        "/open-data/kbli-2025.json",
        "/open-data/kbli-2025.csv",
        "/open-data/pricing.json",
      ]),
    );
    expect(resourcePaths).not.toContain("/kbli/foreign-ownership-index");

    const aiPluginRaw = fs.readFileSync(
      path.join(process.cwd(), "public/.well-known/ai-plugin.json"),
      "utf8",
    );
    const aiPlugin = JSON.parse(aiPluginRaw) as {
      contact_email: string;
      logo_url: string;
      description_for_human: string;
      description_for_model: string;
    };
    expect(aiPlugin.contact_email).toBe("zantara@balizero.com");
    expect(aiPlugin.logo_url).toBe(
      "https://balizero.com/static/balizero-logo-clean.png",
    );
    expect(aiPlugin.description_for_human).toContain(
      "PT BAYU BALI NOL (trading as Bali Zero)",
    );
    expect(aiPluginRaw).toContain("/open-data/kbli-2025.json");
    expect(aiPluginRaw).toContain("/open-data/pricing.json");
    expect(aiPluginRaw).toContain("/llms.txt");

    const llmsTxt = fs.readFileSync(
      path.join(process.cwd(), "public/llms.txt"),
      "utf8",
    );
    expect(llmsTxt).toContain("## Open Data & Public Agent Endpoints (CC-BY 4.0)");
    expect(llmsTxt).toContain("https://balizero.com/open-data/kbli-2025.json");
    expect(llmsTxt).toContain("https://balizero.com/open-data/kbli-2025.csv");
    expect(llmsTxt).toContain("https://balizero.com/open-data/pricing.json");
    expect(llmsTxt).toContain("https://balizero.com/.well-known/mcp.json");
    expect(llmsTxt).toContain("https://balizero.com/.well-known/ai-plugin.json");
  });
});
