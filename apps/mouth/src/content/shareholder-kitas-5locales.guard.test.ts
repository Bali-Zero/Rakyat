import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const DIR = path.join(process.cwd(), "src/content/articles/immigration");

function bodyOf(raw: string): string {
  return raw.replace(/^---\s*\n([\s\S]*?)\n---\s*\n/, "");
}

const CASES = [
  {
    file: "shareholder-kitas-requirements.mdx",
    canonicalUrl: "https://balizero.com/visas/shareholder-kitas-requirements",
    visaHub: "/services/visa",
    companyHub: "/services/company",
    faqHeading: "## Common Questions",
    localizedPrefix: "",
  },
  {
    file: "shareholder-kitas-requirements.id.mdx",
    canonicalUrl: "https://balizero.com/id/visas/shareholder-kitas-requirements",
    visaHub: "/id/services/visa",
    companyHub: "/id/services/company",
    faqHeading: "## Pertanyaan Umum",
    localizedPrefix: "/id",
  },
  {
    file: "shareholder-kitas-requirements.it.mdx",
    canonicalUrl: "https://balizero.com/it/visas/shareholder-kitas-requirements",
    visaHub: "/it/services/visa",
    companyHub: "/it/services/company",
    faqHeading: "## Domande Frequenti",
    localizedPrefix: "/it",
  },
  {
    file: "shareholder-kitas-requirements.fr.mdx",
    canonicalUrl: "https://balizero.com/fr/visas/shareholder-kitas-requirements",
    visaHub: "/services/visa",
    companyHub: "/services/company",
    faqHeading: "## Questions fréquentes",
    localizedPrefix: "/fr",
  },
  {
    file: "shareholder-kitas-requirements.ru.mdx",
    canonicalUrl: "https://balizero.com/ru/visas/shareholder-kitas-requirements",
    visaHub: "/services/visa",
    companyHub: "/services/company",
    faqHeading: "## Частые вопросы",
    localizedPrefix: "/ru",
  },
] as const;

describe("Unit 81: shareholder-kitas-requirements 5-locale canonicals, verbatim FAQs (BZ-013), and direct hub links", () => {
  const enRaw = fs.readFileSync(
    path.join(DIR, "shareholder-kitas-requirements.mdx"),
    "utf8",
  );
  const expectedSha = crypto
    .createHash("sha256")
    .update(bodyOf(enRaw))
    .digest("hex");

  it.each(CASES)(
    "$file emits exact localized canonical, <=60/<=155 meta, 3 verbatim FAQs under single H2, zero /insights/ links, live hub links, and synced source_sha256",
    ({ file, canonicalUrl, visaHub, companyHub, faqHeading, localizedPrefix }) => {
      const raw = fs.readFileSync(path.join(DIR, file), "utf8");
      const { data, content } = matter(raw);

      expect(data.canonicalUrl).toBe(canonicalUrl);
      expect(String(data.seoTitle).length).toBeLessThanOrEqual(60);
      expect(String(data.seoDescription).length).toBeLessThanOrEqual(155);

      // Zero legacy /insights/ hyperlinks in body (preserve TS component import)
      expect(content).not.toMatch(/\]\(\/insights\//);

      // F61 statutory guard (Imigrasi E28A): never claim director/commissioner needs RPTKA regardless of shareholding
      expect(raw).not.toMatch(
        /regardless of shareholding amount|terlepas dari jumlah kepemilikan saham|indipendentemente dall'importo della partecipazione azionaria|quel que soit le montant des actions|независимо от размера доли/i,
      );
      expect(content).not.toMatch(/RPTKA:\s*"(?:Required|Requis|Требуется)",\s*\n\s*"DKP-TKA":\s*"(?:Required|Requis|Требуется)",\s*\n\s*(?:Activities|Activités):\s*"(?:Full business operations|Opérations commerciales complètes|Полная операционная деятельность)"/);

      // Direct localized related links + live money hubs & PT PMA cost calculator
      expect(content).toContain(`](${visaHub})`);
      expect(content).toContain(`](${companyHub})`);
      expect(content).toContain("](/business/pt-pma-cost-calculator)");
      expect(content).toContain(`](${localizedPrefix}/visas/investor-kitas-guide)`);
      expect(content).toContain(
        `](${localizedPrefix}/business/pt-pma-capital-requirements)`,
      );

      // Single FAQ H2 + 3 verbatim frontmatter FAQ items in visible body
      const faqH2Matches = (
        content.match(
          /^##\s+(?:Common Questions|Frequently Asked Questions|Pertanyaan Umum|Pertanyaan yang Sering Diajukan|Domande Frequenti|Questions fréquentes|Частые вопросы)[ \t]*$/gm,
        ) ?? []
      ).map((s) => s.trim());
      expect(faqH2Matches).toEqual([faqHeading]);

      const faqs = (data.faq ?? []) as Array<{ question: string; answer: string }>;
      expect(faqs).toHaveLength(3);
      const normalizedBody = content.replace(/\s+/g, " ");
      for (const item of faqs) {
        expect(normalizedBody).toContain(item.question.replace(/\s+/g, " ").trim());
        expect(normalizedBody).toContain(item.answer.replace(/\s+/g, " ").trim());
      }

      if (file !== "shareholder-kitas-requirements.mdx") {
        expect(data.source_sha256).toBe(expectedSha);
      }
    },
  );
});
