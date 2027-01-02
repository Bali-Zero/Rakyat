import { describe, expect, it } from "vitest";
import { PORTAL_GLOSSARY, PORTAL_GLOSSARY_TERMS } from "./glossary";
import { PORTAL_COPY } from "./i18n";

describe("portal glossary", () => {
  it("covers the five dashboard terms", () => {
    expect(PORTAL_GLOSSARY_TERMS).toEqual([
      "KITAS",
      "KITAP",
      "LKPM",
      "NPWP",
      "Vault",
    ]);
  });

  it.each(PORTAL_GLOSSARY_TERMS)(
    "%s has a definition of at most 25 words in every locale",
    (term) => {
      for (const locale of ["en", "id", "it", "fr", "ru"] as const) {
        const text = PORTAL_COPY[locale].glossary[term];
        const words = text.trim().split(/\s+/);
        expect(words.length, `${locale}:${term}`).toBeGreaterThan(0);
        expect(words.length, `${locale}:${term}`).toBeLessThanOrEqual(25);
      }
      expect(PORTAL_COPY.en.glossary[term]).toBe(PORTAL_GLOSSARY[term]);
    },
  );
});
