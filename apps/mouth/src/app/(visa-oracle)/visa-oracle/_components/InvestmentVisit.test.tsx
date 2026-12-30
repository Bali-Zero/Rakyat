import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  makeVisaOracleResponse,
  TEST_NOW,
} from "../_lib/visa-oracle-test-fixture";
import { parseVisaOracleEvaluateResponse } from "../_lib/engine-response";
import { buildEngineOutcome } from "../_lib/engine-adapter";
import { OutcomeSheet } from "./OutcomeSheet";
import { D12VisitOption } from "./D12VisitOption";

afterEach(cleanup);
function fixture(code: "C12" | "D12") {
  const r = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
  const c = r.display.candidates[0];
  c.product_code = r.decision.candidates[0].product_code = code;
  c.name = { en: code, id: code };
  c.tagline =
    code === "C12"
      ? {
          en: "It can be extended several times.",
          id: "Dapat diperpanjang beberapa kali.",
        }
      : null;
  c.stay_policy = {
    stay: {
      kind: "FIXED_DAYS",
      minimum_days: code === "C12" ? 60 : 180,
      maximum_days: 180,
    },
    extension: {
      status: "VERIFIED",
      allowed: true,
      days_per_extension: code === "C12" ? null : 180,
      maximum_extensions: code === "C12" ? 0 : 1,
      reason_code: null,
    },
  };
  if (code === "D12") {
    c.pricing = {
      status: "AVAILABLE",
      reason_code: "PRICE_AVAILABLE",
      evaluated_at: TEST_NOW,
      catalog_last_updated: "2026-08-03",
      catalog_sha256: "b".repeat(64),
      row_sha256: "c".repeat(64),
    };
    r.decision.quotes = [
      {
        quote_id: "55555555-5555-4555-8555-555555555555",
        product_version_id: c.product_version_id,
        product_code: code,
        status: "AVAILABLE",
        currency: "IDR",
        amount: 1234567,
        pricing_key: {
          category: "multiple_entry_visas",
          item_key: "D12 Business Investigation (1 Year)",
        },
        catalog_version: "2026.08",
        catalog_sha256: "b".repeat(64),
        row_sha256: "c".repeat(64),
        quoted_at: TEST_NOW,
        valid_until: null,
        reason_code: "PRICE_AVAILABLE",
      },
    ];
  }
  return r;
}

describe.each(["en", "id"] as const)(
  "pre-investment visits in %s",
  (language) => {
    const en = language === "en";
    const confirm = en
      ? /confirm the available extension period/i
      : /konfirmasikan jangka waktu perpanjangan/i;
    const fees = en ? /extension fees/i : /biaya perpanjangan/i;
    const term = en
      ? /one-year visa application/i
      : /pengajuan visa satu tahun/i;
    const unverified = en ? /check .*immigration/i : /periksa .*imigrasi/i;
    function show(response: ReturnType<typeof fixture>, days: number) {
      const facts = {
        category: "business",
        business_activity: "exploring",
        trip_scope: "single",
        entry_pattern: "SINGLE",
        stay_days: String(days),
      };
      const outcome = buildEngineOutcome(response, { facts });
      render(
        <OutcomeSheet language={language} outcome={outcome} facts={facts} />,
      );
      return screen.getByRole("article");
    }
    async function copied() {
      const writeText = vi.mocked(navigator.clipboard.writeText);
      writeText.mockClear();
      fireEvent.click(
        screen.getByRole("button", {
          name: en ? "Copy summary" : "Salin ringkasan",
        }),
      );
      await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
      return writeText.mock.calls[0][0];
    }
    it.each(["C12", "D12"] as const)(
      "shows dated primary evidence for the %s extension",
      (code) => {
        const card = show(fixture(code), 181);
        const law = card.querySelector(
          'a[href="https://peraturan.bpk.go.id/Download/344251/Permenkumham%20Nomor%2011%20Tahun%202024.pdf#page=30"]',
        );
        expect(law).toHaveTextContent("95(4)");
        expect(law?.parentElement).toHaveTextContent("2024-05-03");
        expect(law?.parentElement).toHaveTextContent("2026-12-29");
        if (code === "C12")
          expect(
            card.querySelector(
              'a[href="https://palembang.imigrasi.go.id/web/izin-tinggal-keimigrasian/1DKlHi0TLEx9ygcs85_IKaGc7DQ-AmuBx-Yjz6XPGx4"]',
            ),
          ).toHaveTextContent("Palembang");
      },
    );
    it.each([59, 60, 61, 180, 181, 360])(
      "qualifies a %i-day single visit even without prices",
      async (days) => {
        const r = fixture("C12"),
          copy = structuredClone(r),
          card = show(r, days);
        expect(card).not.toHaveTextContent(/several times|beberapa kali/i);
        expect(card).toHaveTextContent(confirm);
        expect(card).toHaveTextContent(
          en ? /immigration must approve/i : /persetujuan imigrasi/i,
        );
        const summary = await copied();
        expect(summary).toMatch(confirm);
        expect(summary).toMatch(
          en ? /immigration must approve/i : /persetujuan imigrasi/i,
        );
        expect(summary).not.toMatch(/several times|beberapa kali/i);
        expect(summary).toMatch(/180/);
        if (days > 180)
          expect(summary).toMatch(
            en
              ? /longer than the initial stay/i
              : /melebihi masa tinggal awal/i,
          );
        if (days > 60 && days <= 180) {
          const guidance = en
            ? `For this ${days}-day visit, ask Immigration about the 180-day C12 option.`
            : `Untuk kunjungan ${days} hari ini, tanyakan kepada Imigrasi tentang opsi C12 selama 180 hari.`;
          expect(card).toHaveTextContent(guidance);
          expect(summary).toContain(guidance);
          const oldInstruction =
            /request the 180-day|mengajukan opsi C12 selama 180/i;
          expect(card).not.toHaveTextContent(oldInstruction);
          expect(summary).not.toMatch(oldInstruction);
        }
        expect(r).toEqual(copy);
      },
    );
    it.each([
      "missing",
      "short",
      "long",
      "denied",
      "unknown",
      "inconsistent",
      "duration",
    ])("avoids a blanket extension promise with a %s policy", async (kind) => {
      const r = fixture("C12"),
        candidate = r.display.candidates[0],
        p = candidate.stay_policy;
      if (kind === "missing") Reflect.deleteProperty(p, "extension");
      if (kind === "short") p.stay.minimum_days = 30;
      if (kind === "long") p.stay.maximum_days = 120;
      if (kind === "denied") p.extension.allowed = false;
      if (kind === "unknown") p.extension.status = "UNKNOWN";
      if (kind === "inconsistent") p.extension.days_per_extension = 15;
      if (kind === "duration") candidate.selected_duration_days = 60;
      const card = show(r, 181);
      expect(card.querySelector('a[href*="344251"]')).toBeNull();
      for (const text of [card.textContent, await copied()]) {
        expect(text).toMatch(unverified);
        expect(text).not.toMatch(
          /several times|beberapa kali|a further 180|180 hari lagi|12 months|12 bulan/i,
        );
      }
    });
    it.each([60, 180, 181, 360])(
      "separates the annual application from fees for extending a %i-day plan",
      async (days) => {
        const card = show(fixture("D12"), days);
        expect(card).toHaveTextContent(
          en ? "Visa application price" : "Harga pengajuan visa",
        );
        expect(card).not.toHaveTextContent(/all-inclusive/i);
        for (const value of [
          card.querySelector(".oracle-price")?.textContent,
          await copied(),
        ]) {
          expect(value).toMatch(term);
          expect(value).toMatch(fees);
          expect(value).toContain(en ? "1,234,567" : "1.234.567");
        }
        expect(card).toHaveTextContent(/ITAS/);
      },
    );
    it.each(["extension", "two years", "category", "duplicate"])(
      "withholds an unbound D12 amount instead of selling it as the initial application (%s)",
      async (kind) => {
        const r = fixture("D12");
        const q = r.decision.quotes[0];
        if (kind === "extension") q.pricing_key.item_key = "D12 Extension";
        if (kind === "two years")
          q.pricing_key.item_key = "D12 Business Investigation (2 Years)";
        if (kind === "category") q.pricing_key.category = "other";
        if (kind === "duplicate")
          r.decision.quotes.push({
            ...q,
            quote_id: "66666666-6666-4666-8666-666666666666",
            amount: 5555555,
          });
        const card = show(r, 181);
        for (const text of [card.textContent, await copied()]) {
          expect(text).not.toMatch(
            /1[,.]234[,.]567|5[,.]555[,.]555|all-inclusive/i,
          );
          expect(text).not.toMatch(term);
          expect(text).toMatch(
            en
              ? /quote|price on consultation/i
              : /penawaran|harga melalui konsultasi/i,
          );
          expect(text).toMatch(fees);
        }
      },
    );
    it.each([
      "duration",
      "extension required",
      "ended",
      "at boundary",
      "future",
      "invalid expiry",
      "unavailable",
      "duplicate row",
    ])(
      "withholds the D12 total and annual label for conflicting evidence (%s)",
      async (kind) => {
        const r = fixture("D12");
        const q = r.decision.quotes[0];
        const c = r.display.candidates[0];
        if (kind === "duration" || kind === "extension required") {
          c.selected_duration_days = 730;
          c.extension_required = kind === "extension required";
          c.duration_options = [
            {
              days: 730,
              amount_idr: q.amount,
              pricing_key: q.pricing_key,
              selected: true,
              status: "AVAILABLE",
              reason_code: "PRICE_AVAILABLE",
            },
          ];
        }
        if (kind === "ended") q.valid_until = "2026-08-03T03:59:59Z";
        if (kind === "at boundary") q.valid_until = TEST_NOW;
        if (kind === "invalid expiry") q.valid_until = "invalid";
        if (kind === "future") q.quoted_at = "2026-08-03T04:00:01Z";
        if (kind === "unavailable") Reflect.set(q, "status", "UNAVAILABLE");
        if (kind === "duplicate row")
          r.decision.quotes.push({
            ...q,
            quote_id: "66666666-6666-4666-8666-666666666666",
            row_sha256: "d".repeat(64),
            pricing_key: { ...q.pricing_key, item_key: "D12 Extension" },
          });
        if (
          !["unavailable", "invalid expiry", "duplicate row"].includes(kind)
        ) {
          expect(parseVisaOracleEvaluateResponse(r)).toEqual(r);
        }
        const before = structuredClone(r);
        const outcome = buildEngineOutcome(r);
        if (outcome.state !== "SUPPORTED_CANDIDATES")
          throw Error("decision changed");
        const [candidate] = outcome.candidates;
        expect(candidate.priceScope).toBeUndefined();
        expect(candidate.price.status).toBe("UNAVAILABLE");
        expect(candidate.duration).toBeUndefined();
        const card = show(r, 181);
        for (const value of [card.textContent, await copied()]) {
          expect(value).not.toMatch(
            /1[,.]234[,.]567|2-year stay permit|izin tinggal 2 tahun/i,
          );
          expect(value).not.toMatch(term);
          expect(value).toMatch(fees);
        }
        expect(r).toEqual(before);
      },
    );
    it.each([
      "wrong start",
      "C1 terms",
      "reversed",
      "denied",
      "short extension",
      "unverified",
      "missing",
    ])(
      "withholds a D12 fee when its stay evidence does not match the documented option (%s)",
      async (kind) => {
        const r = fixture("D12");
        const c = r.display.candidates[0];
        const stay = c.stay_policy.stay;
        const ext = c.stay_policy.extension;
        if (kind === "wrong start") stay.minimum_days = stay.maximum_days = 90;
        if (kind === "C1 terms") {
          stay.minimum_days = stay.maximum_days = 60;
          ext.days_per_extension = 60;
          ext.maximum_extensions = 2;
        }
        if (kind === "reversed") stay.maximum_days = 90;
        if (kind === "denied") ext.allowed = false;
        if (kind === "short extension") ext.days_per_extension = 60;
        if (kind === "unverified") ext.status = "UNKNOWN";
        if (kind === "missing") Reflect.deleteProperty(c, "stay_policy");
        c.tagline = {
          en: "Your extension is guaranteed.",
          id: "Perpanjangan Anda dijamin.",
        };
        const before = structuredClone(r);
        const card = show(r, 181);
        for (const value of [card.textContent, await copied()]) {
          expect(value).not.toMatch(
            /1[,.]234[,.]567|guaranteed|dijamin|360|(?:60|90)-day stay|izin tinggal (?:60|90) hari/i,
          );
          expect(value).not.toMatch(term);
          expect(value).toMatch(
            en ? /verify the D12 stay/i : /memastikan masa tinggal D12/i,
          );
          expect(value).toMatch(en ? /Immigration/i : /Imigrasi/i);
          expect(value).toMatch(en ? /quote/i : /penawaran/i);
        }
        expect(r).toEqual(before);
      },
    );
    it("keeps a current D12 quote with an explicit end time", async () => {
      const r = fixture("D12");
      r.decision.quotes[0].valid_until = "2026-08-03T04:00:01Z";
      const card = show(parseVisaOracleEvaluateResponse(r), 181);
      for (const value of [card.textContent, await copied()]) {
        expect(value).toMatch(term);
        expect(value).toContain(en ? "1,234,567" : "1.234.567");
      }
    });
    it("labels the price as an application total, including when it is free", async () => {
      const r = fixture("D12");
      r.decision.quotes[0].amount = 0;
      const card = show(r, 180);
      expect(card).toHaveTextContent(
        en ? "Visa application price" : "Harga pengajuan visa",
      );
      for (const text of [card.textContent, await copied()]) {
        expect(text).toMatch(term);
        expect(text).toMatch(fees);
        expect(text).toMatch(en ? /Free/ : /Gratis/);
        expect(text).not.toMatch(/all-inclusive/i);
      }
    });
    it.each(["category", "item", "quote"])(
      "does not infer an annual application from a different %s",
      async (field) => {
        const r = fixture("D12");
        if (field === "category")
          r.decision.quotes[0].pricing_key.category = "other";
        if (field === "item")
          r.decision.quotes[0].pricing_key.item_key += " extension";
        if (field === "quote") r.decision.quotes = [];
        const card = show(r, 181);
        for (const text of [card.textContent, await copied()]) {
          expect(text).not.toMatch(term);
          if (field !== "quote") expect(text).toMatch(fees);
          else expect(text).not.toMatch(/1[,.]234[,.]567/);
        }
      },
    );
    it("keeps the separate business example conditional and rules out direct conversion", () => {
      render(
        <D12VisitOption
          language={language}
          facts={{
            category: "business",
            wants_onshore_conversion: "yes",
            stay_days: "121",
          }}
        />,
      );
      const option = screen.getByRole("complementary");
      expect(option).toHaveTextContent(
        en ? /general information/i : /informasi umum/i,
      );
      expect(option).toHaveTextContent(
        en ? /cannot.*ITAS/i : /tidak dapat.*ITAS/i,
      );
      expect(option).toHaveTextContent(
        en ? /immigration approves/i : /imigrasi menyetujui/i,
      );
    });
  },
);
