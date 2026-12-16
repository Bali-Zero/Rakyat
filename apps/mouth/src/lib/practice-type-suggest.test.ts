import { describe, expect, it } from "vitest";
import {
  normalise,
  suggestTypes,
  type SuggestCatalog,
} from "./practice-type-suggest";

const svc = (code: string, name: string, terms: string[]) => ({
  code,
  name,
  match_terms: terms,
});

const CATALOG: SuggestCatalog[] = [
  {
    code: "kitas",
    services: [
      svc("zz_d12_2yr", "ZZ D12 Two Years", ["zz d12 two years", "d12"]),
      svc("zz_d12_1yr", "ZZ D12 One Year", ["zz d12 one year", "d12"]),
      svc("zz_ext", "ZZ D12 Extension", []),
    ],
  },
  {
    code: "other",
    services: [
      svc("zz_mut", "Mutation Address", ["mutation address"]),
      svc("zz_mut2", "Mutation Address 2 Kanim", ["mutation address 2 kanim"]),
      svc("other_custom", "Custom", []),
    ],
  },
];

describe("normalise", () => {
  it("folds case, accents and punctuation like the backend", () => {
    expect(normalise("  Café—D12,  (Zz)! ")).toBe("cafe d12 zz");
    expect(normalise("D-12")).toBe("d 12");
    expect(normalise("a_b")).toBe("a b");
    expect(normalise("Zürich")).toBe("zurich");
  });

  it("drops every mark and folds compatibility forms, as the backend does", () => {
    expect(normalise("a\u034fb")).toBe("ab");
    expect(normalise("\u2109")).toBe("f");
    expect(normalise("\u216b")).toBe("xii");
    expect(normalise("x\u20ddy")).toBe("xy");
    expect(normalise("\u0130stanbul")).toBe("istanbul");
  });
});

describe("suggestTypes", () => {
  it("offers both D12 types in name order", () => {
    const r = suggestTypes("D12", CATALOG);
    expect(r.candidates.map((c) => c.code)).toEqual([
      "zz_d12_1yr",
      "zz_d12_2yr",
    ]);
    expect(r.candidates[0]).toMatchObject({
      categoryCode: "kitas",
      term: "d12",
    });
    expect(r.tooMany).toBeNull();
  });

  it("finds the term inside a sentence, in any case and with punctuation", () => {
    expect(
      suggestTypes("client wants (d12), asap", CATALOG).candidates,
    ).toHaveLength(2);
    expect(suggestTypes("Client wants D12.", CATALOG).candidates).toHaveLength(
      2,
    );
  });

  it("matches whole words only", () => {
    expect(suggestTypes("d121", CATALOG).candidates).toEqual([]);
    expect(suggestTypes("ad12", CATALOG).candidates).toEqual([]);
  });

  it("does not match D-12 or D 12 against d12", () => {
    expect(suggestTypes("D-12", CATALOG).candidates).toEqual([]);
    expect(suggestTypes("D 12", CATALOG).candidates).toEqual([]);
  });

  it("never proposes a service with no terms", () => {
    const r = suggestTypes("D12 extension", CATALOG);
    expect(r.candidates.map((c) => c.code)).not.toContain("zz_ext");
    expect(r.candidates).toHaveLength(2);
  });

  it("drops the shorter candidate when a longer term contains it", () => {
    const r = suggestTypes("mutation address 2 kanim", CATALOG);
    expect(r.candidates.map((c) => c.code)).toEqual(["zz_mut2"]);
  });

  it("keeps the shorter candidate when the longer term did not match", () => {
    const r = suggestTypes("mutation address", CATALOG);
    expect(r.candidates.map((c) => c.code)).toEqual(["zz_mut"]);
  });

  it("carries the longest term that matched, and drops the one it contains", () => {
    const r = suggestTypes("zz d12 one year and D12", CATALOG);
    expect(r.candidates.map((c) => [c.code, c.term])).toEqual([
      ["zz_d12_1yr", "zz d12 one year"],
    ]);
  });

  it("sorts by longest term first, then by name", () => {
    const cat: SuggestCatalog[] = [
      {
        code: "c",
        services: [
          svc("b", "B zz", ["zz one"]),
          svc("a", "A zz", ["zz one"]),
          svc("c", "C zz", ["alpha beta gamma"]),
        ],
      },
    ];
    const r = suggestTypes("zz one alpha beta gamma", cat);
    expect(r.candidates.map((c) => c.code)).toEqual(["c", "a", "b"]);
  });

  it("offers up to four", () => {
    const four: SuggestCatalog[] = [
      {
        code: "c",
        services: ["a", "b", "c", "d"].map((n) => svc(n, n, ["zz word"])),
      },
    ];
    expect(suggestTypes("zz word", four).candidates).toHaveLength(4);
  });

  it("narrows whole words only: a longer term that merely contains the shorter keeps both", () => {
    const cat: SuggestCatalog[] = [
      {
        code: "c",
        services: [
          svc("zz_pma", "ZZ PMA", ["pma"]),
          svc("zz_ptpmax", "ZZ PT Pmax", ["pt pmax"]),
        ],
      },
    ];
    const r = suggestTypes("pt pmax pma", cat);
    expect(r.candidates.map((c) => c.code)).toEqual(["zz_ptpmax", "zz_pma"]);
  });

  it("offers none and names the term when five match", () => {
    const five: SuggestCatalog[] = [
      {
        code: "c",
        services: ["a", "b", "c", "d", "e"].map((n) => svc(n, n, ["zz word"])),
      },
    ];
    expect(suggestTypes("zz word", five)).toEqual({
      candidates: [],
      tooMany: "zz word",
    });
  });

  it("offers none and names the longest kept term when more than four of different lengths match", () => {
    const five: SuggestCatalog[] = [
      {
        code: "c",
        services: [
          svc("a", "A", ["aa"]),
          svc("b", "B", ["bbbb"]),
          svc("c", "C", ["cccccc"]),
          svc("d", "D", ["dddddddd"]),
          svc("e", "E", ["eeeeeeeeee"]),
        ],
      },
    ];
    expect(suggestTypes("aa bbbb cccccc dddddddd eeeeeeeeee", five)).toEqual({
      candidates: [],
      tooMany: "eeeeeeeeee",
    });
  });

  it("matches a term only once the term itself is normalised", () => {
    const cat: SuggestCatalog[] = [
      {
        code: "c",
        services: [svc("zz_norm", "ZZ Normalised", ["  Kïtás   Investör  "])],
      },
    ];
    expect(
      suggestTypes("kitas investor", cat).candidates.map((c) => c.code),
    ).toEqual(["zz_norm"]);
  });

  it("offers nothing for a blank note, an empty catalogue or a catalogue without terms", () => {
    expect(suggestTypes("   ", CATALOG).candidates).toEqual([]);
    expect(suggestTypes("d12", []).candidates).toEqual([]);
    const old: SuggestCatalog[] = [
      { code: "c", services: [{ code: "x", name: "D12" }] },
    ];
    expect(suggestTypes("d12", old).candidates).toEqual([]);
  });
});
