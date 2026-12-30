import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { buildEngineOutcome } from "../_lib/engine-adapter";
import { compareVisits } from "../_lib/visit-diff";
import {
  makeVisaOracleResponse,
  TEST_NOW,
} from "../_lib/visa-oracle-test-fixture";
import { VisitMap } from "./VisitMap";

const now = Date.parse(TEST_NOW);
function visit(
  days: number,
  overrides: Record<string, unknown> = {},
  direct = true,
) {
  const r = makeVisaOracleResponse();
  const c = r.display.candidates[0];
  Object.assign(c.stay_policy!.extension!, overrides);
  if (direct)
    Object.assign(r.sources[0], {
      title: "Tourist visit (C1)",
      authority_type: "OFFICIAL_PORTAL",
      canonical_url:
        "https://www.imigrasi.go.id/id/detail-visa/c1-visa-kunjungan-wisata",
    });
  const facts = {
    stay_days: String(days),
    category: "tourism",
    trip_scope: "single",
    entry_pattern: "SINGLE",
  };
  const outcome = buildEngineOutcome(r, { facts });
  if (outcome.state !== "SUPPORTED_CANDIDATES") throw Error("fixture");
  return { outcome, facts };
}
function compare(p: ReturnType<typeof visit>, q: ReturnType<typeof visit>) {
  return compareVisits(p.outcome, q.outcome, p.facts, q.facts, "en", now);
}
describe("a change inside the C1 extension period", () => {
  it.each([
    [61, 121, 1, 2],
    [120, 121, 1, 2],
    [61, 180, 1, 2],
    [180, 120, 2, 1],
    [121, 61, 2, 1],
  ])("distinguishes the minimum for %i and %i days", (a, b, old, current) => {
    const rows = compare(visit(a), visit(b));
    expect(rows).toEqual([
      {
        label: "C1 · Extensions",
        before: expect.stringContaining("At least " + old + " extension"),
        after: expect.stringContaining("At least " + current + " extension"),
      },
    ]);
    expect(JSON.stringify(rows)).not.toMatch(/IDR|Rp|guaranteed|approved\./);
  });
  it.each([
    [61, 120],
    [121, 180],
    [179, 180],
    [121, 121],
  ])("does not invent a change between %i and %i days", (a, b) => {
    expect(compare(visit(a), visit(b))).toEqual([]);
  });
  it.each(["en", "id"] as const)(
    "shows each approval, the law and the source record separately in %s",
    (language) => {
      render(
        <VisitMap
          {...visit(121)}
          previous={visit(61)}
          language={language}
          now={now}
          edit={vi.fn()}
        />,
      );
      const table = within(screen.getByRole("table"));
      const group = table.getByRole("rowheader");
      const columns = table.getAllByRole("columnheader");
      for (const [i, cell] of table.getAllByRole("cell").entries()) {
        const ids = cell.getAttribute("headers")?.split(" ") ?? [];
        expect(ids.map((id) => document.getElementById(id))).toEqual([
          group,
          columns[i],
        ]);
      }
      expect(
        table.getByText(
          language === "en"
            ? /At least 1 extension\./
            : /Minimal 1 kali perpanjangan\./,
        ),
      ).toBeVisible();
      expect(
        table.getByText(
          language === "en"
            ? /At least 2 extensions\./
            : /Minimal 2 kali perpanjangan\./,
        ),
      ).toBeVisible();
      expect(table.getAllByText(/approval|persetujuan/i)).toHaveLength(2);
      expect(screen.getByText(/Quote needed|Minta penawaran/)).toBeVisible();
      fireEvent.click(screen.getByText(/Sources|Sumber/));
      expect(screen.getByRole("link", { name: /95\(3\)/ })).toHaveAttribute(
        "href",
        "https://peraturan.bpk.go.id/Download/344251/Permenkumham%20Nomor%2011%20Tahun%202024.pdf#page=30",
      );
      expect(screen.getByRole("region")).toHaveTextContent(
        /2024-05-03.*2026-12-29/,
      );
      expect(screen.getByRole("region")).toHaveTextContent(
        /Source record from|Catatan sumber sejak/,
      );
      expect(
        screen.getByRole("link", { name: "Tourist visit (C1)" }),
      ).toHaveAttribute(
        "href",
        "https://www.imigrasi.go.id/id/detail-visa/c1-visa-kunjungan-wisata",
      );
    },
  );
  it.each(["en", "id"] as const)(
    "narrows the empty comparison when the record is only general in %s",
    (language) => {
      render(
        <VisitMap
          {...visit(121, {}, false)}
          previous={visit(61)}
          language={language}
          now={now}
          edit={vi.fn()}
        />,
      );
      expect(screen.queryByRole("table")).toBeNull();
      expect(screen.getByRole("status")).toHaveTextContent(
        /how many extensions|jumlah perpanjangan/,
      );
      expect(screen.getByRole("status")).not.toHaveTextContent(
        /stay conditions|ketentuan tinggal/,
      );
      expect(screen.queryByText(/95\(3\)/)).toBeNull();
    },
  );
  it("requires compatible and directly cited evidence on both sides", () => {
    const a = visit(61),
      b = visit(121);
    for (const bad of [
      visit(61, {}, false),
      visit(61, { maximum_extensions: 3 }),
      visit(61, { days_per_extension: 61 }),
      visit(61, { maximum_extensions: 1.5 }),
      visit(61, { days_per_extension: Number.MAX_SAFE_INTEGER }),
    ]) {
      expect(compare(bad, b)).toEqual([]);
      expect(compare(b, bad)).toEqual([]);
    }
    const p = a.outcome.candidates[0];
    for (const modified of [
      { id: "different-version" },
      { decisionReasons: [] },
    ]) {
      expect(
        compare(
          {
            ...a,
            outcome: { ...a.outcome, candidates: [{ ...p, ...modified }] },
          },
          b,
        ),
      ).toEqual([]);
    }
    expect(
      compare(
        {
          ...a,
          outcome: {
            ...a.outcome,
            sources: [...a.outcome.sources, ...a.outcome.sources],
          },
        },
        b,
      ),
    ).toEqual([]);
  });
  it("never amounts to approval when outside the verified terms", () => {
    for (const q of [
      visit(181),
      visit(121, { status: "UNKNOWN" }),
      visit(121, { allowed: false }),
      visit(121, { maximum_extensions: 0 }),
      visit(121, { days_per_extension: null }),
    ]) {
      expect(JSON.stringify(compare(visit(61), q))).not.toMatch(/At least/);
    }
  });
  it.each(["bad", "", "2026-99-99T12:00:00Z"])(
    "withholds the minimum for an unreadable source date %j",
    (date) => {
      const current = visit(121);
      const outcome = {
        ...current.outcome,
        sources: current.outcome.sources.map((s) => ({
          ...s,
          observedAtIso: date,
        })),
      };
      render(
        <VisitMap
          {...current}
          outcome={outcome}
          previous={visit(61)}
          language="en"
          now={now}
          edit={vi.fn()}
        />,
      );
      expect(screen.queryByRole("table")).toBeNull();
      expect(screen.getByRole("status")).toHaveTextContent(
        /how many extensions/,
      );
      expect(screen.queryByText(/95\(3\)/)).toBeNull();
    },
  );
  it("uses UTC for source-record dates and distinguishes the two legal references", () => {
    const current = visit(180);
    const outcome = {
      ...current.outcome,
      sources: current.outcome.sources.map((s) => ({
        ...s,
        effectiveAtIso: "2025-01-02T00:01:00+08:00",
      })),
    };
    render(
      <VisitMap
        {...current}
        outcome={outcome}
        previous={visit(61)}
        language="en"
        now={now}
        edit={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByText(/Sources/));
    expect(screen.getByRole("region")).toHaveTextContent(
      "Source record from 2025-01-01",
    );
    expect(screen.getByRole("link", { name: /99\(1\)\(d\)/ })).toHaveAttribute(
      "href",
      "https://peraturan.bpk.go.id/Download/330147/Permenkumham%20Nomor%2022%20Tahun%202023.pdf#page=58",
    );
    expect(screen.getByRole("region")).toHaveTextContent(
      "Effective 2023-08-24",
    );
  });
  it("ignores an outcome paired with the wrong stay, a lapsed result and a different trip", () => {
    const a = visit(61),
      b = visit(121);
    expect(
      compare({ ...a, facts: { ...a.facts, stay_days: "88" } }, b),
    ).toEqual([]);
    expect(
      compare({ ...a, facts: { ...a.facts, category: "business" } }, b),
    ).toBe("facts");
    expect(
      compareVisits(
        a.outcome,
        b.outcome,
        a.facts,
        b.facts,
        "en",
        now + 1800000,
      ),
    ).toBe("expired");
  });
});
