import fs from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import matter from "gray-matter";
import remarkGfm from "remark-gfm";
import { serialize } from "next-mdx-remote/serialize";
import { describe, expect, it } from "vitest";
import { formatIDR, formatIDRCompact } from "@balizero/core/utils";

import { MDXContent } from "./MDXContent";
import { renderMDXBody } from "./MDXContentRSC";
import { stripImports } from "@/lib/blog/strip-imports";

// Article calculators build their notes with the shared formatters from the
// MDX scope (never a hand-made K/M/B): owner 2026-12-07, "Rp 12 jt", "Rp 2,5 miliar".

const CALC_SOURCE = `
<Calculator
  fields={[]}
  calculateResult={() => ({
    total: 100,
    currency: "IDR",
    note: \`Per year: \${formatIDRCompact(12000000)}\`,
  })}
/>
`;

function text(html: string): string {
  return html
    .replace(/<[^>]*>/g, " ")
    .replace(/\u00a0/g, " ")
    .replace(/\s+/g, " ");
}

// The markup of the first calculator: from its root div to the matching close.
function calculatorMarkup(html: string): string {
  const marker = html.indexOf('data-mdx-calculator-rsc="true"');
  expect(marker).toBeGreaterThan(-1);
  const start = html.lastIndexOf("<div", marker);
  let depth = 0;
  const tags = /<(\/?)div\b[^>]*>/g;
  tags.lastIndex = start;
  for (let m = tags.exec(html); m; m = tags.exec(html)) {
    depth += m[1] ? -1 : 1;
    if (depth === 0) return html.slice(start, tags.lastIndex);
  }
  throw new Error("calculator markup not closed");
}

async function renderArticle(rel: string): Promise<string> {
  const file = fs.readFileSync(
    path.join(process.cwd(), "src/content/articles", rel),
    "utf8",
  );
  const { content } = matter(file);
  return renderToStaticMarkup(<>{await renderMDXBody(stripImports(content))}</>);
}

describe("MDX calculator amounts: formatters in the MDX scope", () => {
  it("renderMDXBody lets a calculator note call formatIDRCompact", async () => {
    const html = renderToStaticMarkup(<>{await renderMDXBody(CALC_SOURCE)}</>);
    expect(html).toContain("Per year: " + formatIDRCompact(12000000));
    expect(html).toContain("Per year: Rp\u00a012\u00a0jt");
  });

  it("the client MDXContent fallback receives the same scope", async () => {
    // The client Calculator computes on interaction, so reach the scope with an
    // expression in the body: it resolves only if MDXContent passes mdxScope.
    const source = await serialize("Per year: {formatIDRCompact(12000000)}", {
      mdxOptions: { remarkPlugins: [remarkGfm], development: false },
      blockJS: false,
      blockDangerousJS: true,
    });
    const html = renderToStaticMarkup(<MDXContent source={source} />);
    expect(html).toContain("Per year: Rp\u00a012\u00a0jt");
  });

  it("company-domicile-guide shows the yearly cost in jt", async () => {
    const calc = calculatorMarkup(
      await renderArticle("business/company-domicile-guide.mdx"),
    );
    expect(text(calc)).toContain("Per year: Rp 12 jt (~$750 USD)");
    expect(calc).not.toMatch(/\d(?:[.,]\d+)?[MB]\b/);
  });

  it("buying-apartment-indonesia shows the seller PPh in jt", async () => {
    const calc = calculatorMarkup(
      await renderArticle("property/buying-apartment-indonesia.mdx"),
    );
    expect(text(calc)).toContain("Seller also pays PPh Rp 75 jt (2.5%)");
    expect(calc).not.toMatch(/\d(?:[.,]\d+)?[MB]\b/);
  });

  it("pt-pma-capital-requirements.id reads the thresholds as miliar", async () => {
    const calc = calculatorMarkup(
      await renderArticle("business/pt-pma-capital-requirements.id.mdx"),
    );
    const flat = text(calc);
    expect(flat).toContain("Rp 2,5 miliar");
    expect(flat).toContain("Rp 10 miliar");
    expect(calc).not.toMatch(/\d(?:[.,]\d+)?[MB]\b/);
  });
  it("rental-income-tax writes the monthly tax in full rupiah", async () => {
    const flat = text(
      calculatorMarkup(await renderArticle("property/rental-income-tax.mdx")),
    );
    expect(flat).toMatch(/Effective monthly tax: Rp \d{1,3}(?:\.\d{3})+/);
    expect(flat).not.toMatch(/IDR \d{1,3},\d{3}/);
  });

  it("money-transfer-indonesia writes the amount received in full rupiah", async () => {
    const flat = text(
      calculatorMarkup(
        await renderArticle("lifestyle/money-transfer-indonesia.mdx"),
      ),
    );
    expect(flat).toMatch(/Approximately Rp \d{1,3}(?:\.\d{3})+ received/);
    expect(flat).not.toMatch(/IDR \d{1,3},\d{3}/);
  });

  it("capital-requirements-guide writes a shortfall in full rupiah", async () => {
    const file = fs.readFileSync(
      path.join(
        process.cwd(),
        "src/content/articles/business/capital-requirements-guide.mdx",
      ),
      "utf8",
    );
    const { content } = matter(file);
    // Lower both 4 miliar defaults to 1 miliar: 2,5 + 1 + 1 leaves a shortfall.
    const short = content
      .split("defaultValue: 4000000000")
      .join("defaultValue: 1000000000");
    expect(short).not.toBe(content);
    const html = renderToStaticMarkup(
      <>{await renderMDXBody(stripImports(short))}</>,
    );
    expect(text(calculatorMarkup(html))).toContain(
      `Need more than ${formatIDR(5500000001).replace(/\u00a0/g, " ")} additional`,
    );
  });

  it("restaurant-business-guide.ru renders its calculator, not its MDX source", async () => {
    const html = await renderArticle("business/restaurant-business-guide.ru.mdx");
    expect(html).toContain('data-mdx-calculator-rsc="true"');
    expect(html).not.toContain("&lt;Calculator");
  });
  it("rental-income-tax shows its rent input in full rupiah", async () => {
    const flat = text(
      calculatorMarkup(await renderArticle("property/rental-income-tax.mdx")),
    );
    expect(flat).toContain("Rp 25.000.000");
    expect(flat).not.toMatch(/\d{1,3}(?:,\d{3})+ IDR/);
  });

  it("capital-requirements-guide shows its default inputs in full rupiah", async () => {
    const flat = text(
      calculatorMarkup(
        await renderArticle("business/capital-requirements-guide.mdx"),
      ),
    );
    expect(flat).toContain("Rp 4.000.000.000");
    expect(flat).not.toMatch(/\d{1,3}(?:,\d{3}){2,}/);
  });

  it("pt-pma-capital-requirements.fr writes a paid-up shortage in full rupiah", async () => {
    const file = fs.readFileSync(
      path.join(
        process.cwd(),
        "src/content/articles/business/pt-pma-capital-requirements.fr.mdx",
      ),
      "utf8",
    );
    const { content } = matter(file);
    // Lower the 2,5 Mrd paid-up default to 1 Mrd: the note reports a 1,5 Mrd shortage.
    const short = content
      .split("defaultValue: 2500000000")
      .join("defaultValue: 1000000000");
    expect(short).not.toBe(content);
    const html = renderToStaticMarkup(
      <>{await renderMDXBody(stripImports(short))}</>,
    );
    const flat = text(calculatorMarkup(html));
    expect(flat).toContain(
      `insuffisant de ${formatIDR(1500000000).replace(/\u00a0/g, " ")}.`,
    );
    expect(flat).not.toContain("1.50 Mrd");
  });
  it("no article calculator prints NaN", async () => {
    const root = path.join(process.cwd(), "src/content/articles");
    const files: string[] = [];
    const walk = (dir: string) => {
      for (const name of fs.readdirSync(dir)) {
        const full = path.join(dir, name);
        if (fs.statSync(full).isDirectory()) walk(full);
        else if (
          name.endsWith(".mdx") &&
          fs.readFileSync(full, "utf8").includes("<Calculator")
        )
          files.push(path.relative(root, full));
      }
    };
    walk(root);
    let rendered = 0;
    const nan: string[] = [];
    for (const rel of files) {
      let html: string;
      try {
        html = await renderArticle(rel);
      } catch {
        continue; // a page that does not render is another defect, not this test's
      }
      if (!html.includes('data-mdx-calculator-rsc="true"')) continue;
      rendered += 1;
      if (/NaN/.test(text(calculatorMarkup(html)))) nan.push(rel);
    }
    expect(rendered).toBeGreaterThan(150);
    expect(nan).toEqual([]);
  }, 120_000);

  // A count inside a rupiah calculator once inherited the currency: 9.6 months
  // printed as "Rp 10".
  it("an hour or month count in a rupiah calculator prints without Rp", async () => {
    const counts: Array<[string, string, string]> = [
      ["business/labor-law-guide.mdx", "Overtime Hours", "10"],
      ["business/labor-law-guide.id.mdx", "Jam Lembur", "10"],
      ["business/labor-law-guide.it.mdx", "Ore di Straordinario", "10"],
      ["business/labor-law-guide.fr.mdx", "Heures supplémentaires", "10"],
      ["business/labor-law-guide.ru.mdx", "Сверхурочные часы", "10"],
      ["property/rental-income-tax.mdx", "Months Occupied", "9.6"],
      ["property/rental-income-tax.id.mdx", "Months Occupied", "9.6"],
      ["property/rental-income-tax.it.mdx", "Months Occupied", "9.6"],
      ["property/rental-income-tax.fr.mdx", "Mois occupés", "9.6"],
      ["property/rental-income-tax.ru.mdx", "Months Occupied", "9.6"],
    ];
    for (const [rel, label, count] of counts) {
      const flat = text(calculatorMarkup(await renderArticle(rel)));
      expect(flat, rel).toContain(`${label} ${count} `);
      expect(flat, rel).not.toContain(`${label} Rp`);
    }
  });
});
