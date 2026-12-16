import { describe, expect, it } from "vitest";
import { PORTAL_GLOSSARY, PORTAL_GLOSSARY_TERMS } from "./glossary";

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
    "%s has a definition of at most 25 words",
    (term) => {
      const words = PORTAL_GLOSSARY[term].trim().split(/\s+/);
      expect(words.length).toBeGreaterThan(0);
      expect(words.length).toBeLessThanOrEqual(25);
    },
  );
});
