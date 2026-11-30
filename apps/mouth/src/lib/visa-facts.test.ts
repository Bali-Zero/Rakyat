import { describe, expect, it } from "vitest";
import type { PracticeFacts } from "@/lib/types/practice-summary";
import { visaFactCells, visaFactsEyebrow, visaFactsSource } from "./visa-facts";

function lastCell<T>(cells: T[]): T | undefined {
  return cells[cells.length - 1];
}

function facts(overrides: Partial<PracticeFacts> = {}): PracticeFacts {
  return {
    code: "C1",
    stage: "new",
    stay: {
      initial_days: 60,
      options: [],
      extendable: true,
      max_total_days: 180,
      max_total_months: null,
    },
    entry: "single",
    sponsor: "conditional",
    usual_time: "6-8 business days",
    ...overrides,
  };
}

function stayWords(value: PracticeFacts) {
  const cell = visaFactCells(value).find((cell) => cell.name === "stay");
  return cell ? [cell.main, cell.detail] : null;
}

describe("visa facts wording", () => {
  it("uses the extension eyebrow only for extensions", () => {
    expect(visaFactsEyebrow(facts({ stage: "extension" }))).toBe(
      "The visa being extended, from the C1 card",
    );
    expect(visaFactsEyebrow(facts({ stage: "new" }))).toBe(
      "This visa, from the C1 card",
    );
    expect(visaFactsEyebrow(facts({ stage: "conversion" }))).toBe(
      "This visa, from the C1 card",
    );
  });

  it("draws only Stay outside a new application", () => {
    expect(
      visaFactCells(facts({ stage: "extension" })).map((cell) => cell.name),
    ).toEqual(["stay"]);
    expect(
      visaFactCells(facts({ stage: "conversion" })).map((cell) => cell.name),
    ).toEqual(["stay"]);
  });

  it("uses initial days, singular days, and per entry for multiple-entry visas", () => {
    expect(
      stayWords(facts({ stay: { ...facts().stay, initial_days: 1 } })),
    ).toEqual(["1 day", "Extendable, up to 180 days in total."]);
    expect(stayWords(facts({ entry: "multiple" }))).toEqual([
      "60 days per entry",
      "Extendable, up to 180 days per entry.",
    ]);
  });

  it("uses option values when initial days are absent", () => {
    expect(
      stayWords(
        facts({
          entry: "multiple",
          stay: {
            ...facts().stay,
            initial_days: null,
            options: [
              { value: 1, unit: "month" },
              { value: 2, unit: "year" },
              { value: 180, unit: "day" },
            ],
            max_total_days: 360,
          },
        }),
      ),
    ).toEqual([
      "1 month, 2 years or 180 days",
      "Extendable, up to 360 days in total.",
    ]);
  });

  it("writes every extension outcome including the contradictory total guard", () => {
    expect(
      stayWords(facts({ stay: { ...facts().stay, extendable: false } })),
    ).toEqual(["60 days", "Not extendable."]);
    expect(
      stayWords(
        facts({
          stay: { ...facts().stay, max_total_days: null, max_total_months: 1 },
        }),
      ),
    ).toEqual(["60 days", "Extendable, up to 1 month in total."]);
    expect(
      stayWords(
        facts({
          entry: "multiple",
          stay: { ...facts().stay, initial_days: 180, max_total_days: 180 },
        }),
      ),
    ).toEqual(["180 days per entry", null]);
    expect(
      stayWords(
        facts({
          stay: {
            ...facts().stay,
            max_total_days: null,
            max_total_months: null,
          },
        }),
      ),
    ).toEqual(["60 days", "Extendable."]);
  });

  it("does not draw Stay without initial days or options", () => {
    expect(
      stayWords(
        facts({ stay: { ...facts().stay, initial_days: null, options: [] } }),
      ),
    ).toBeNull();
  });

  it("uses usual-time sponsor wording and keeps Sponsor as a fallback cell", () => {
    expect(lastCell(visaFactCells(facts()))).toMatchObject({
      name: "usual_time",
      eyebrow: "Usual time",
      main: "6-8 business days",
      detail: "Sponsor: depends on the case.",
    });
    expect(
      lastCell(
        visaFactCells(facts({ usual_time: null, sponsor: "not_required" })),
      ),
    ).toMatchObject({
      name: "sponsor",
      eyebrow: "Sponsor",
      main: "Not needed",
      detail: null,
    });
  });

  it.each([
    ["required", "Required"],
    ["not_required", "Not needed"],
    ["conditional", "Depends on the case"],
  ] as const)(
    "names a %s sponsor in the Sponsor cell when there is no usual time",
    (sponsor, main) => {
      expect(
        lastCell(visaFactCells(facts({ usual_time: null, sponsor }))),
      ).toEqual({ name: "sponsor", eyebrow: "Sponsor", main, detail: null });
    },
  );

  it("does not guess a sponsor value outside the three the server sends", () => {
    const unknown = "on_request" as unknown as PracticeFacts["sponsor"];
    expect(
      visaFactCells(facts({ usual_time: null, sponsor: unknown })).map(
        (cell) => cell.name,
      ),
    ).toEqual(["stay"]);
    expect(lastCell(visaFactCells(facts({ sponsor: unknown })))).toMatchObject({
      name: "usual_time",
      detail: null,
    });
  });

  it("writes no second line on Stay when the card does not say whether it extends", () => {
    const cells = visaFactCells(
      facts({
        stay: { ...facts().stay, extendable: null, max_total_days: 180 },
      }),
    );
    expect(cells[0]).toEqual({
      name: "stay",
      eyebrow: "Stay",
      main: "60 days",
      detail: null,
    });
  });

  it("keeps the source wording in the facts formatter", () => {
    expect(visaFactsSource(facts({ code: "D1" }))).toBe(
      "Source: visa card D1, verified. The card is the only place these facts are written.",
    );
  });
});

describe("production card inputs", () => {
  it.each([
    [
      "B1",
      30,
      [{ value: 30, unit: "day" }],
      true,
      60,
      null,
      "single",
      "not_required",
      "Instant or 1x24h (e-VOA)",
      "30 days",
      "Extendable, up to 60 days in total.",
      "Instant or 1x24h (e-VOA)",
      "No sponsor needed.",
    ],
    [
      "BRIDGING",
      60,
      [{ value: 60, unit: "day" }],
      false,
      null,
      null,
      null,
      null,
      null,
      "60 days",
      "Not extendable.",
      null,
      null,
    ],
    [
      "C1",
      60,
      [],
      true,
      180,
      null,
      "single",
      "conditional",
      "6-8 business days",
      "60 days",
      "Extendable, up to 180 days in total.",
      "6-8 business days",
      "Sponsor: depends on the case.",
    ],
    [
      "C10",
      60,
      [],
      true,
      180,
      null,
      "single",
      "required",
      "3-5 business days",
      "60 days",
      "Extendable, up to 180 days in total.",
      "3-5 business days",
      "Sponsor required.",
    ],
    [
      "C18",
      90,
      [],
      false,
      90,
      null,
      "single",
      "required",
      "3-5 business days",
      "90 days",
      "Not extendable.",
      "3-5 business days",
      "Sponsor required.",
    ],
    [
      "C2",
      60,
      [],
      true,
      180,
      null,
      "single",
      "conditional",
      "3-5 business days",
      "60 days",
      "Extendable, up to 180 days in total.",
      "3-5 business days",
      "Sponsor: depends on the case.",
    ],
    [
      "D1",
      60,
      [{ value: 60, unit: "day" }],
      true,
      180,
      null,
      "multiple",
      "conditional",
      "7-10 business days",
      "60 days per entry",
      "Extendable, up to 180 days per entry.",
      "7-10 business days",
      "Sponsor: depends on the case.",
    ],
    [
      "D12",
      180,
      [{ value: 180, unit: "day" }],
      true,
      180,
      null,
      "multiple",
      "not_required",
      "7-10 business days",
      "180 days per entry",
      null,
      "7-10 business days",
      "No sponsor needed.",
    ],
    [
      "D2",
      60,
      [{ value: 60, unit: "day" }],
      true,
      180,
      null,
      "multiple",
      "conditional",
      "7-10 business days",
      "60 days per entry",
      "Extendable, up to 180 days per entry.",
      "7-10 business days",
      "Sponsor: depends on the case.",
    ],
    [
      "E23",
      null,
      [
        { value: 180, unit: "day" },
        { value: 1, unit: "year" },
        { value: 2, unit: "year" },
      ],
      true,
      null,
      null,
      "multiple",
      "required",
      "4-6 weeks (RPTKA+IMTA)",
      "180 days, 1 year or 2 years",
      "Extendable.",
      "4-6 weeks (RPTKA+IMTA)",
      "Sponsor required.",
    ],
    [
      "E28A",
      null,
      [
        { value: 1, unit: "year" },
        { value: 2, unit: "year" },
      ],
      true,
      null,
      72,
      "multiple",
      "required",
      "7-10 working days",
      "1 year or 2 years",
      "Extendable, up to 6 years in total.",
      "7-10 working days",
      "Sponsor required.",
    ],
    [
      "E33G",
      null,
      [{ value: 1, unit: "year" }],
      true,
      null,
      72,
      "multiple",
      "not_required",
      "7-10 days",
      "1 year",
      "Extendable, up to 6 years in total.",
      "7-10 days",
      "No sponsor needed.",
    ],
  ] as const)(
    "%s formats the signed card wording",
    (
      code,
      initialDays,
      options,
      extendable,
      maxDays,
      maxMonths,
      entry,
      sponsor,
      usualTime,
      stayMain,
      stayDetail,
      usualMain,
      usualDetail,
    ) => {
      const cells = visaFactCells(
        facts({
          code,
          entry,
          sponsor,
          usual_time: usualTime,
          stay: {
            initial_days: initialDays,
            options: [...options],
            extendable,
            max_total_days: maxDays,
            max_total_months: maxMonths,
          },
        }),
      );
      expect(cells.find((cell) => cell.name === "stay")).toMatchObject({
        main: stayMain,
        detail: stayDetail,
      });
      if (usualMain === null) {
        expect(
          cells.find((cell) => cell.name === "usual_time"),
        ).toBeUndefined();
        expect(cells.find((cell) => cell.name === "sponsor")).toBeUndefined();
      } else {
        expect(cells.find((cell) => cell.name === "usual_time")).toMatchObject({
          main: usualMain,
          detail: usualDetail,
        });
      }
    },
  );
});

describe("allowed and not allowed cells", () => {
  const allowed = {
    main: "Tourism, participating in events, on-site business talks",
    detail: "Medical activities, cruises, personal development.",
  };
  const notAllowed = {
    main: "Selling goods or services; appearing as a speaker",
    detail: "No wages, compensation or similar for work or business.",
  };
  const both = { allowed, not_allowed: notAllowed };
  const names = (value: PracticeFacts) =>
    visaFactCells(value).map((cell) => cell.name);
  const oldLine =
    "Source: visa card C1, verified. The card is the only place these facts are written.";
  const newLine =
    "Source: visa card C1, verified. Allowed and Not allowed are Bali Zero's English summary of the official texts on the card, not their wording.";

  it("orders the cells Stay, Allowed, Not allowed, Usual time", () => {
    expect(names(facts(both))).toEqual([
      "stay",
      "allowed",
      "not_allowed",
      "usual_time",
    ]);
  });

  it("orders the cells before the Sponsor fallback too", () => {
    expect(names(facts({ ...both, usual_time: null }))).toEqual([
      "stay",
      "allowed",
      "not_allowed",
      "sponsor",
    ]);
  });

  it("draws the texts as received, eyebrows included", () => {
    const cells = visaFactCells(facts(both));
    expect(cells[1]).toEqual({
      name: "allowed",
      eyebrow: "Allowed",
      main: allowed.main,
      detail: allowed.detail,
    });
    expect(cells[2]).toEqual({
      name: "not_allowed",
      eyebrow: "Not allowed",
      main: notAllowed.main,
      detail: notAllowed.detail,
    });
  });

  it.each(["extension", "conversion"] as const)(
    "draws both cells on a %s and no Usual time",
    (stage) => {
      expect(names(facts({ ...both, stage }))).toEqual([
        "stay",
        "allowed",
        "not_allowed",
      ]);
    },
  );

  it("does not draw a null cell or an absent key", () => {
    expect(names(facts({ allowed, not_allowed: null }))).toEqual([
      "stay",
      "allowed",
      "usual_time",
    ]);
    expect(names(facts({ allowed: null, not_allowed: notAllowed }))).toEqual([
      "stay",
      "not_allowed",
      "usual_time",
    ]);
    expect(names(facts({ allowed: null, not_allowed: null }))).toEqual([
      "stay",
      "usual_time",
    ]);
    expect(names(facts())).toEqual(["stay", "usual_time"]);
  });

  it("gives no second line when detail is null", () => {
    const cells = visaFactCells(
      facts({
        allowed: { main: "Tourism", detail: null },
        not_allowed: { main: "Selling goods or services", detail: null },
      }),
    );
    expect(cells[1]).toMatchObject({ main: "Tourism", detail: null });
    expect(cells[2]).toMatchObject({
      main: "Selling goods or services",
      detail: null,
    });
  });

  it("writes the new source line when at least one cell is drawn", () => {
    expect(visaFactsSource(facts({ allowed }))).toBe(newLine);
    expect(visaFactsSource(facts({ not_allowed: notAllowed }))).toBe(newLine);
    expect(visaFactsSource(facts(both))).toBe(newLine);
    expect(visaFactsSource(facts({ ...both, stage: "extension" }))).toBe(
      newLine,
    );
  });

  it("keeps today's source line when neither cell is drawn", () => {
    expect(visaFactsSource(facts())).toBe(oldLine);
    expect(visaFactsSource(facts({ allowed: null, not_allowed: null }))).toBe(
      oldLine,
    );
    expect(visaFactsSource(facts(both))).not.toContain(
      "only place these facts are written",
    );
  });
});
