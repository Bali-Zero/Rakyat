import fs from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import matter from "gray-matter";
import remarkGfm from "remark-gfm";
import { serialize } from "next-mdx-remote/serialize";
import { describe, expect, it } from "vitest";
import { formatIDRCompact } from "@balizero/core/utils";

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
});
