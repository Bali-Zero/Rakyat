import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// French twins wrote the country name in Latin script ("en Indonesia",
// "l'Indonesia") because the translator prompt kept it untranslated. French
// prose writes Indonésie. Institution, brand and language names that contain
// "Indonesia" (Bank Indonesia, Bahasa Indonesia, ...) and English lines stay.
const root = path.join(process.cwd(), "src/content/articles");
const categories = ["immigration", "digital-nomad", "bali_news", "business", "lifestyle", "business_regulations", "property", "tax-legal", "tech", "emerging_trends", "tax", "social_media", "news"];
const frenchLatin = new RegExp(
  [
    "(?<!\\p{L})(?:en|à|vers|pour|quitter|quittez|avec|sur|dans|de|du|et)\\s+Indonesia\\b(?!\\s+[A-Z][a-z])",
    "(?<!\\p{L})[lLdD]['’]Indonesia\\b(?!\\s+[A-Z][a-z])",
    // sentence-initial subject followed by a French verb
    "(?:^|[.!?]\\s+|\\*\\*)Indonesia\\s+(?:(?:a|est|reste|offre|compte|impose|exige|dispose|possède|se)\\s|n['’])",
    // "Bali, Indonesia" inside French prose
    "Bali,\\s+Indonesia\\s+(?:comme|et|est|pour|où|qui|que|a|en|à|depuis|avec)(?!\\p{L})",
    // a French word (with a diacritic) right before the name: "L'opportunité Indonesia"
    "(?<!\\p{L})\\p{Ll}*[àâçéèêëîïôûùüÿœ]\\p{Ll}*\\s+Indonesia\\b(?!\\s+[A-Z][a-z])",
  ].join("|"),
  "u",
);
const body = (raw: string) => raw.replace(/^---\s*\n[\s\S]*?\n---\s*\n/, "");
const files = categories.flatMap((c) =>
  fs
    .readdirSync(path.join(root, c))
    .filter((f) => f.endsWith(".fr.mdx"))
    .map((f) => path.join(c, f)),
);

describe("French twins write the country as Indonésie", () => {
  it.each([
    "Vivre en Indonesia",
    "l'Indonesia est",
    "d’Indonesia",
    "quitter Indonesia avant",
    "à Indonesia",
    "Indonesia a mis en place un moratoire",
    "**Indonesia a mis en place",
    "les nomades qui choisissent Bali, Indonesia comme base",
    "## L'opportunité Indonesia",
  ])("flags Latin country name in French: %s", (s) =>
    expect(frenchLatin.test(s)).toBe(true),
  );
  it.each([
    "en Indonésie",
    "de l'Indonésie",
    "la Bank Indonesia",
    "en Bahasa Indonesia",
    "living in Indonesia",
    "chez Indonesia Expat",
    "sous l’égide de l’Indonesia Tourism Development Corporation",
    "L'Indonesia Carbon Exchange",
    "au Indonesia Investment Forum",
    'name: "Bali, Indonesia"',
    "Indonesia is a top destination",
    "réglementé par Bank Indonesia",
  ])("spares: %s", (s) => expect(frenchLatin.test(s)).toBe(false));

  it("covers the batch", () => expect(files.length).toBeGreaterThan(100));
  it.each(files)("%s has no Latin country name in French prose", (f) => {
    const text = body(fs.readFileSync(path.join(root, f), "utf8"));
    const hits = text.split("\n").filter((l) => frenchLatin.test(l));
    expect(hits).toEqual([]);
  });
});
