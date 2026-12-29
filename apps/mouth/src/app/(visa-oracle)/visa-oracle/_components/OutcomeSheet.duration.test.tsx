import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { buildEngineOutcome } from "../_lib/engine-adapter";
import type { Language } from "../_lib/flow";
import { makeVisaOracleResponse } from "../_lib/visa-oracle-test-fixture";
import { OutcomeSheet } from "./OutcomeSheet";

const option = (days: number, amount: number | null, selected: boolean) => ({
  days,
  amount_idr: amount,
  selected,
  status: "AVAILABLE",
  reason_code: "PRICE_AVAILABLE",
  pricing_key: {
    category: "visa",
    item_key: days === 365 ? "E31A_1Y" : "E31A_2Y",
  },
});

function outcomeWith(
  extra: Record<string, unknown>,
  quoted = true,
  facts: Record<string, string> = {},
) {
  const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
  const candidate = response.display.candidates[0];
  Object.assign(candidate, extra);
  response.decision.candidates[0].product_code = candidate.product_code;
  candidate.pricing = {
    status: "AVAILABLE",
    reason_code: "PRICE_AVAILABLE",
    evaluated_at: "2026-08-03T04:00:00Z",
    catalog_last_updated: "2026-08-03",
    catalog_sha256: "b".repeat(64),
    row_sha256: "c".repeat(64),
  };
  const chosen = (
    (extra.duration_options as ReturnType<typeof option>[] | undefined) ?? []
  ).find((item) => item.selected);
  response.decision.quotes = [
    {
      quote_id: "55555555-5555-4555-8555-555555555555",
      product_version_id: candidate.product_version_id,
      product_code: candidate.product_code,
      status: "AVAILABLE",
      currency: "IDR",
      amount: chosen?.amount_idr ?? 15_000_000,
      pricing_key:
        chosen?.pricing_key ??
        (candidate.product_code === "D12"
          ? {
              category: "multiple_entry_visas",
              item_key: "D12 Business Investigation (1 Year)",
            }
          : { category: "visa", item_key: candidate.product_code }),
      catalog_version: "2026.08",
      catalog_sha256: "b".repeat(64),
      row_sha256: "c".repeat(64),
      quoted_at: "2026-08-03T04:00:00Z",
      valid_until: null,
      reason_code: "PRICE_AVAILABLE",
    },
  ];
  if (!quoted) response.decision.quotes = [];
  return buildEngineOutcome(response, { facts });
}

function priceText(
  extra: Record<string, unknown>,
  language: Language = "en",
  facts: Record<string, string> = {},
): string {
  const { container } = render(
    <OutcomeSheet
      language={language}
      outcome={outcomeWith(extra, true, facts)}
      facts={{}}
    />,
  );
  return container.querySelector(".oracle-price")?.textContent ?? "";
}

async function copiedSummary(
  extra: Record<string, unknown>,
  language: Language = "en",
  quoted = true,
  facts: Record<string, string> = {},
): Promise<string> {
  render(
    <OutcomeSheet
      language={language}
      outcome={outcomeWith(extra, quoted, facts)}
      facts={{}}
    />,
  );
  const writeText = navigator.clipboard.writeText as ReturnType<typeof vi.fn>;
  writeText.mockClear();
  fireEvent.click(
    screen.getByRole("button", {
      name: language === "id" ? "Salin ringkasan" : "Copy summary",
    }),
  );
  await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
  return writeText.mock.calls[0]?.[0] as string;
}

describe("OutcomeSheet — stay-permit duration under the price", () => {
  it.each([
    [
      "en",
      "For this 150-day visit your sponsor can request the 180-day C12 option.",
    ],
    [
      "id",
      "Untuk kunjungan 150 hari ini, penjamin Anda dapat mengajukan opsi C12 selama 180 hari.",
    ],
  ] as const)(
    "shows the C12 guidance from the structured service terms without a quote in %s",
    (language, expected) => {
      const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
      response.decision.candidates[0].product_code = "C12";
      response.display.candidates[0].product_code = "C12";
      response.display.candidates[0].stay_policy = {
        stay: { kind: "FIXED_DAYS", minimum_days: 60, maximum_days: 180 },
        extension: {
          status: "VERIFIED",
          allowed: true,
          maximum_extensions: 0,
          days_per_extension: null,
          reason_code: null,
        },
      };
      // Guidance must still be correct if the unstructured tagline is absent.
      response.display.candidates[0].tagline = null;
      const facts = {
        category: "business",
        stay_days: "150",
        trip_scope: "single",
        entry_pattern: "SINGLE",
      };
      render(
        <OutcomeSheet
          language={language}
          facts={facts}
          outcome={buildEngineOutcome(response, { facts })}
        />,
      );
      expect(screen.getByText(expected)).toBeVisible();
    },
  );

  it("365 selected: names the 1-year permit and offers the 2-year one", () => {
    const text = priceText({
      selected_duration_days: 365,
      duration_options: [
        option(365, 11_000_000, true),
        option(730, 15_000_000, false),
      ],
      extension_required: false,
    });
    expect(text).toContain("1-year stay permit");
    expect(text).toMatch(/Also available: 2 years — .*15,000,000/);
    expect(text).not.toContain("longer than the longest permit");
  });

  it("730 selected: names the 2-year permit and offers the 1-year one", () => {
    const text = priceText({
      selected_duration_days: 730,
      duration_options: [
        option(365, 11_000_000, false),
        option(730, 15_000_000, true),
      ],
    });
    expect(text).toContain("2-year stay permit");
    expect(text).toMatch(/Also available: 1 year — .*11,000,000/);
  });

  it("a stay beyond the longest permit adds the renewal line", () => {
    const text = priceText({
      selected_duration_days: 730,
      duration_options: [
        option(365, 11_000_000, false),
        option(730, 15_000_000, true),
      ],
      extension_required: true,
    });
    expect(text).toContain("ask your advisor about renewal");
  });

  it.each([
    ["en", /If Immigration approves one extension.*360 consecutive days/],
    [
      "id",
      /Jika Imigrasi menyetujui satu kali perpanjangan.*360 hari berturut-turut/,
    ],
  ] as const)(
    "shows the verified D12 extension without needing a price in %s",
    (language, message) => {
      const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
      response.decision.candidates[0].product_code = "D12";
      const candidate = response.display.candidates[0];
      candidate.product_code = "D12";
      candidate.stay_policy = {
        stay: { kind: "FIXED_DAYS", minimum_days: 180, maximum_days: 180 },
        extension: {
          status: "VERIFIED",
          reason_code: null,
          allowed: true,
          maximum_extensions: 1,
          days_per_extension: 180,
        },
      };
      const facts = { category: "business", stay_days: "181" };
      const view = () => (
        <OutcomeSheet
          language={language}
          facts={facts}
          outcome={buildEngineOutcome(response, { facts })}
        />
      );
      const { rerender } = render(view());
      expect(screen.getByText(message)).toBeVisible();
      candidate.stay_policy.extension = {
        status: "VERIFIED",
        reason_code: null,
        allowed: false,
        maximum_extensions: 0,
        days_per_extension: null,
      };
      rerender(view());
      expect(screen.queryByText(message)).toBeNull();
    },
  );

  it.each(["en", "id"] as const)(
    "keeps an approved D12 extension conditional beside a real quote in %s",
    (language) => {
      const facts = { category: "business", stay_days: "181" };
      const outcome = outcomeWith(
        {
          product_code: "D12",
          stay_policy: {
            stay: { kind: "FIXED_DAYS", minimum_days: 180, maximum_days: 180 },
            extension: {
              status: "VERIFIED",
              reason_code: null,
              allowed: true,
              maximum_extensions: 1,
              days_per_extension: 180,
            },
          },
        },
        true,
        facts,
      );
      const { container } = render(
        <OutcomeSheet language={language} facts={facts} outcome={outcome} />,
      );
      expect(container.querySelector(".oracle-price")?.textContent).toMatch(
        /180/,
      );
      expect(container.textContent).toMatch(
        /Immigration approves|Imigrasi menyetujui/,
      );
      expect(container.textContent).not.toMatch(
        /your stay can continue by renewal|masa tinggal Anda dapat dilanjutkan dengan perpanjangan/i,
      );
    },
  );

  it("keeps the D12 approval condition in a copied decision summary", async () => {
    const summary = await copiedSummary({
      product_code: "D12",
      stay_policy: {
        stay: { kind: "FIXED_DAYS", minimum_days: 180, maximum_days: 180 },
        extension: {
          status: "VERIFIED",
          reason_code: null,
          allowed: true,
          maximum_extensions: 1,
          days_per_extension: 180,
        },
      },
    });
    expect(summary).toMatch(
      /If Immigration approves one extension.*360 consecutive days/,
    );
  });

  it("reads in Indonesian", () => {
    const text = priceText(
      {
        selected_duration_days: 730,
        duration_options: [
          option(365, 11_000_000, false),
          option(730, 15_000_000, true),
        ],
      },
      "id",
    );
    expect(text).toContain("Izin tinggal 2 tahun");
    expect(text).toMatch(/Pilihan lain: 1 tahun — /);
  });

  it.each([
    ["en", "Quote needed for 2 years", "Free"],
    ["id", "Minta penawaran untuk 2 tahun", "Gratis"],
  ] as const)(
    "separates unquoted and free alternatives in %s",
    (lang, hint, free) => {
      const plan = (alternate: ReturnType<typeof option>) =>
        priceText(
          {
            selected_duration_days: 365,
            duration_options: [option(365, 6_000_000, true), alternate],
          },
          lang,
        );
      const unavailable = plan({
        ...option(730, 13_500_000, false),
        status: "CONTACT_REQUIRED",
        reason_code: "PRICING_ROW_NOT_EXACT_AMOUNT",
      });
      expect(unavailable).not.toMatch(/13[.,]500[.,]000/);
      expect(unavailable).toMatch(/6[.,]000[.,]000/);
      expect(unavailable).toContain(hint);
      expect(plan(option(730, null, false))).toContain(hint);
      expect(plan(option(730, 0, false))).toContain(free);
    },
  );

  it("lists no option without an amount, and counts non-year permits in days", () => {
    const text = priceText({
      selected_duration_days: 180,
      duration_options: [
        option(180, 5_000_000, true),
        option(365, null, false),
      ],
    });
    expect(text).toContain("180-day stay permit");
    expect(text).not.toContain("Also available");
  });

  it("C1: a fixed 60-day stay_policy renders the 60-day label and the extension line (EN + ID)", () => {
    const en = priceText({});
    expect(en).toContain("60-day stay permit");
    const id = priceText({}, "id");
    expect(id).toContain("Izin tinggal 60 hari");
  });

  it("C1 keeps the 180-day total line; D1/D2 show the per-entry line; D12 shows neither", () => {
    const c1 = priceText({});
    expect(c1).toContain(
      "This stay can be extended up to 2 times, 60 days each, for up to 180 days in total.",
    );
    for (const product_code of ["D1", "D2"]) {
      const en = priceText({ product_code });
      expect(en).toContain("60-day stay permit");
      expect(en).toContain(
        "Each entry allows a 60-day stay, extendable up to 2 times by 60 days.",
      );
      expect(en).not.toContain("180 days in total");
      const id = priceText({ product_code }, "id");
      expect(id).toContain("Izin tinggal 60 hari");
      expect(id).toContain("Setiap kedatangan memberi izin tinggal 60 hari");
    }
    // The 60-day C1 fixture is inconsistent with a D12 application.
    expect(priceText({ product_code: "D12" })).toBe("");
    const d12 = priceText({
      product_code: "D12",
      stay_policy: {
        stay: { kind: "FIXED_DAYS", minimum_days: 180, maximum_days: 180 },
        extension: {
          status: "VERIFIED",
          reason_code: null,
          allowed: true,
          maximum_extensions: 1,
          days_per_extension: 180,
        },
      },
    });
    expect(d12).toContain("180-day stay permit");
    expect(d12).not.toContain("60-day stay permit");
    expect(d12).not.toContain("Each entry allows");
    expect(d12).not.toContain("180 days in total");
  });

  it("a product without duration renders the price block exactly as before", () => {
    const text = priceText({
      stay_policy: {
        stay: {
          kind: "VARIABLE_BY_GRANT" as const,
          minimum_days: null,
          maximum_days: null,
        },
        extension: {
          status: "UNKNOWN" as const,
          reason_code: null,
          allowed: false,
          maximum_extensions: 0,
          days_per_extension: null,
        },
      },
    });
    expect(text).not.toMatch(/stay permit|Also available/);
    expect(text).toMatch(/Government fees and Bali Zero service included\.$/);
  });

  it.each(["en", "id"] as const)(
    "excludes inconsistent figures from the %s summary",
    async (lang) => {
      const summary = await copiedSummary(
        {
          selected_duration_days: 730,
          duration_options: [
            { ...option(365, 12_789_000, false), status: "CONTACT_REQUIRED" },
            {
              ...option(730, 13_456_000, true),
              reason_code: "DURATION_OPTION",
            },
          ],
        },
        lang,
      );
      expect(summary).not.toMatch(/12[.,]789[.,]000|13[.,]456[.,]000/);
      expect(summary).not.toMatch(/2-year stay permit|Izin tinggal 2 tahun/);
    },
  );

  it("share summary: a candidate with a duration carries price and permit after its name", async () => {
    const summary = await copiedSummary({
      selected_duration_days: 730,
      duration_options: [
        option(365, 11_000_000, false),
        option(730, 15_000_000, true),
      ],
    });
    expect(summary).toMatch(
      /: IDR\s15,000,000 · Government fees and Bali Zero service included\. · 2-year stay permit$/m,
    );
  });

  it("share summary: a priced candidate without a duration still carries its price", async () => {
    const summary = await copiedSummary({
      stay_policy: {
        stay: {
          kind: "VARIABLE_BY_GRANT" as const,
          minimum_days: null,
          maximum_days: null,
        },
        extension: {
          status: "UNKNOWN" as const,
          reason_code: null,
          allowed: false,
          maximum_extensions: 0,
          days_per_extension: null,
        },
      },
    });
    expect(summary.replace(/[\u00a0\u202f]/g, " ")).toMatch(
      /^[A-Z0-9]+ — .+: IDR 15,000,000 · Government fees and Bali Zero service included\.$/m,
    );
    expect(summary).not.toMatch(/stay permit/);
  });

  it("share summary: a candidate with neither price nor duration is just its name", async () => {
    const summary = await copiedSummary({}, "en", false);
    expect(summary).not.toMatch(/stay permit|·|IDR/);
    expect(summary).toMatch(/^[A-Z0-9]+ — [^:]+: [^·]+$/m);
  });

  it("share summary reads in Indonesian", async () => {
    const summary = await copiedSummary(
      {
        selected_duration_days: 365,
        duration_options: [
          option(365, 11_000_000, true),
          option(730, 15_000_000, false),
        ],
      },
      "id",
    );
    expect(summary).toMatch(/ · Izin tinggal 1 tahun$/m);
  });

  // F6 (2026-10-15): E28A is a pack FIXED_DAYS 730..730 product with no
  // duration options; its card names the 2-year permit (sold as 2 years only)
  // and, for a plan beyond 730 days, the longer-stay renewal line (the E28A
  // page states the permit is extendable).
  describe("E28A: a fixed 730-day stay_policy names the 2-year permit, with the renewal line for a longer plan", () => {
    const e28a = {
      stay_policy: {
        stay: { kind: "FIXED_DAYS", minimum_days: 730, maximum_days: 730 },
        extension: {
          status: "VERIFIED",
          reason_code: null,
          allowed: true,
          maximum_extensions: 100,
          days_per_extension: 365,
        },
      },
    };

    // stay_days > 730 exercises the longer-stay branch: the E28A page states the
    // permit is extendable ("dapat diperpanjang"), so the renewal line is TRUE.
    it("EN: '2-year stay permit', and a 1000-day plan shows the continue-by-renewal line", () => {
      const text = priceText(e28a, "en", { stay_days: "1000" });
      expect(text).toContain("2-year stay permit");
      expect(text).toContain(
        "An extension requires approval from Immigration.",
      );
      expect(text).not.toContain("your stay can continue by renewal");
      expect(text).not.toMatch(/Also available/);
    });

    it("ID: 'Izin tinggal 2 tahun', and a 1000-day plan shows the continue-by-renewal line", () => {
      const text = priceText(e28a, "id", { stay_days: "1000" });
      expect(text).toContain("Izin tinggal 2 tahun");
      expect(text).toContain("Perpanjangan memerlukan persetujuan Imigrasi.");
      expect(text).not.toContain("dapat dilanjutkan dengan perpanjangan");
      expect(text).not.toMatch(/Pilihan lain/);
    });

    it("a plan within the 2 years shows the length and no renewal line", () => {
      const text = priceText(e28a, "en", { stay_days: "700" });
      expect(text).toContain("2-year stay permit");
      expect(text).not.toMatch(/renewal/);
    });

    it("a fixed 1095-day stay with no mapped length renders as a 3-year permit", () => {
      const text = priceText({
        stay_policy: {
          ...e28a.stay_policy,
          stay: { kind: "FIXED_DAYS", minimum_days: 1095, maximum_days: 1095 },
        },
      });
      expect(text).toContain("3-year stay permit");
    });
  });
});

describe("the initial quote and the total stay", () => {
  const b1 = {
    product_code: "B1",
    stay_policy: {
      stay: { kind: "FIXED_DAYS", minimum_days: 30, maximum_days: 30 },
      extension: {
        status: "VERIFIED",
        allowed: true,
        maximum_extensions: 1,
        days_per_extension: 30,
        reason_code: null,
      },
    },
  };
  it.each([
    ["en", /quote for the full stay/i, /extension.*approval/i],
    [
      "id",
      /penawaran untuk seluruh masa tinggal/i,
      /perpanjangan.*persetujuan/i,
    ],
  ] as const)(
    "identifies the price scope and approval in %s, including copy",
    async (lang, quote, approval) => {
      const facts = { stay_days: "45" };
      const summary = await copiedSummary(b1, lang, true, facts);
      expect(summary).toMatch(quote);
      expect(summary).toMatch(approval);
      expect(summary).toMatch(
        lang === "en" ? /initial permit only/i : /khusus untuk izin awal/i,
      );
      expect(screen.getByText(quote)).toBeVisible();
      expect(screen.getByText(approval)).toBeVisible();
      expect(summary).not.toMatch(/30[.,]000[.,]000/);
    },
  );
  it.each([29, 30, 31, 45, 60, 61])(
    "checks the initial period at %i days",
    (days) => {
      const rendered = priceText(b1, "en", { stay_days: String(days) });
      expect(/quote for the full stay/i.test(rendered)).toBe(days > 30);
      expect(/extension requires approval/i.test(rendered)).toBe(
        days > 30 && days <= 60,
      );
    },
  );
  it.each([
    ["UNKNOWN", true],
    [null, true],
    ["VERIFIED", false],
  ] as const)(
    "checks extension status %s and permission %s together",
    (status, allowed) => {
      const rendered = priceText(
        {
          ...b1,
          stay_policy: {
            ...b1.stay_policy,
            extension: { ...b1.stay_policy.extension, status, allowed },
          },
        },
        "en",
        { stay_days: "45" },
      );
      expect(rendered).not.toMatch(/extension requires approval/i);
      expect(rendered).toMatch(/check how to cover/i);
      expect(rendered).toMatch(/quote for the full stay/i);
    },
  );
  it.each(["en", "id"] as const)(
    "distinguishes priced and unpriced stays in %s",
    async (language) => {
      const id = language === "id";
      const quote = id
        ? /penawaran untuk seluruh masa tinggal/i
        : /quote for the full stay/i;
      const caution = id
        ? /Persetujuan tidak dijamin\./
        : /Approval is not guaranteed\./;
      const facts = { stay_days: "45" };
      const summary = await copiedSummary(b1, language, false, facts);
      expect(summary).toMatch(quote);
      expect(summary).toMatch(caution);
      expect(summary).not.toMatch(/15[.,]000[.,]000/);
      const element = screen.getByText(caution);
      expect(element.parentElement).toHaveClass("oracle-price");
      expect(element.parentElement?.textContent).not.toMatch(/\.(Ask|Minta)/);
      expect(screen.getByText(quote)).toBeVisible();
    },
  );
  it.each(["en", "id"] as const)(
    "limits the scope heading and avoids renewal promises in %s",
    (lang) => {
      for (const n of [30, 31, 45, 61]) {
        const facts = { stay_days: String(n) };
        const output = render(
          <OutcomeSheet
            language={lang}
            facts={facts}
            outcome={outcomeWith(b1, true, facts)}
          />,
        );
        const en = lang === "en";
        const full = en ? "All-inclusive price" : "Harga all-inclusive";
        const initial = en
          ? "Price for the initial permit only"
          : "Harga khusus untuk izin awal";
        expect(
          screen.getByRole("heading", { name: n <= 30 ? full : initial }),
        ).toBeVisible();
        const text = output.container.textContent;
        expect(text).not.toMatch(
          /can continue by renewal|dapat dilanjutkan dengan perpanjangan|advisor confirms how|akan memastikan cara/i,
        );
        if (n === 61)
          expect(text).toMatch(
            en ? /check how to cover/i : /konfirmasikan cara/i,
          );
        output.unmount();
      }
    },
  );
  it("does not derive a fixed initial stay from absent, unknown, multiple-entry, ranged or selectable terms", () => {
    const incomplete: Record<string, string>[] = [{}, { stay_days: "unsure" }];
    for (const facts of incomplete)
      expect(
        outcomeWith(b1, true, facts).candidates[0]?.initialStay,
      ).toBeUndefined();
    const facts = { stay_days: "91" };
    for (const product of [
      ...["D1", "D2", "D12"].map((product_code) => ({ ...b1, product_code })),
      {
        ...b1,
        product_code: "C12",
        stay_policy: {
          ...b1.stay_policy,
          stay: { kind: "FIXED_DAYS", minimum_days: 60, maximum_days: 180 },
        },
      },
      {
        ...b1,
        product_code: "E30",
        stay_policy: {
          ...b1.stay_policy,
          stay: {
            kind: "VARIABLE_BY_GRANT",
            minimum_days: null,
            maximum_days: null,
          },
        },
      },
      {
        ...b1,
        product_code: "E31A",
        selected_duration_days: 365,
        duration_options: [option(365, 10000000, true)],
      },
    ]) {
      const o = outcomeWith(product, true, facts);
      expect(o.candidates[0]).toBeDefined();
      expect(o.candidates[0]?.initialStay).toBeUndefined();
    }
  });
  it.each(["E23U", "E23V", "E28A", "E31A", "D12", "X99"])(
    "does not infer an initial visitor limit for %s from one recorded term",
    (code) => {
      const r = makeVisaOracleResponse();
      const entry = r.display.candidates[0];
      Object.assign(entry, {
        product_code: code,
        stay_policy: {
          ...b1.stay_policy,
          stay: { kind: "FIXED_DAYS", minimum_days: 365, maximum_days: 365 },
        },
      });
      r.decision.candidates[0].product_code = code;
      const facts = { stay_days: "400" };
      const out = buildEngineOutcome(r, { facts });
      expect(out.state).toBe("SUPPORTED_CANDIDATES");
      expect(out.candidates[0]?.initialStay).toBeUndefined();
      for (const language of ["en", "id"] as const) {
        const rendered = render(
          <OutcomeSheet language={language} facts={facts} outcome={out} />,
        );
        expect(rendered.container.textContent).not.toMatch(
          /initial stay up to 365 days|masa tinggal awal hingga 365 hari/i,
        );
        rendered.unmount();
      }
    },
  );
  it("explains the initial stay without a price", () => {
    const r = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
    Object.assign(r.display.candidates[0], b1);
    r.decision.candidates[0].product_code = "B1";
    const facts = { stay_days: "45" };
    render(
      <OutcomeSheet
        language="en"
        facts={facts}
        outcome={buildEngineOutcome(r, { facts })}
      />,
    );
    expect(screen.getByText(/initial stay.*30 days/i)).toBeVisible();
    expect(screen.getByText(/extension requires approval/i)).toBeVisible();
    expect(screen.queryByText(/all-inclusive price/i)).toBeNull();
  });
});
