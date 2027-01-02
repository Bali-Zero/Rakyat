import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render } from "@testing-library/react";
import React from "react";

let mockLang = "en";
vi.mock("@/hooks/useLanguage", () => ({
  useLanguage: () => ({ language: mockLang }),
}));

import { CountdownChip } from "./CountdownChip";
import {
  BROWSER_ZONES,
  asBrowserIn,
} from "@/app/(workspace)/clients/[id]/components/browserTimeZone.testutil";

// 2026-12-10 12:00 WITA
const NOW = "2026-12-10T04:00:00Z";

function chip(date: string, mode?: "age") {
  return render(<CountdownChip date={date} mode={mode} />).container;
}

describe("CountdownChip day basis (WITA)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(NOW));
    mockLang = "en";
  });
  afterEach(() => vi.useRealTimers());

  it("reads a past date as N d overdue with no minus sign", () => {
    expect(chip("2026-12-07T00:00:00+00:00").textContent).toBe("3d overdue");
    expect(chip("2026-12-09T00:00:00+00:00").textContent).toBe("1d overdue");
  });

  it.each(BROWSER_ZONES)("names the due day under the pointer in %s", (tz) => {
    const shown = asBrowserIn(tz, () => chip("2027-01-01T00:00:00+00:00"));
    expect(shown.firstChild).toHaveAttribute("title", "January 1, 2027");
  });

  it("reads today, tomorrow and a future date", () => {
    expect(chip("2026-12-10T00:00:00+00:00").textContent).toBe("today");
    expect(chip("2026-12-11T00:00:00+00:00").textContent).toBe("tomorrow");
    expect(chip("2026-12-13T00:00:00+00:00").textContent).toBe("⏰ 3d left");
  });

  it("does not call a due day overdue at 22:00 WITA (Math.round drift)", () => {
    vi.setSystemTime(new Date("2026-12-10T14:00:00Z"));
    expect(chip("2026-12-10T00:00:00+00:00").textContent).toBe("today");
  });

  it("localises both chip words and the date title (it, id, ru)", () => {
    mockLang = "it";
    const it = chip("2026-12-07T00:00:00+00:00");
    expect(it.textContent).toBe("scaduto da 3 g");
    expect(it.querySelector("span")?.getAttribute("title")).toMatch(/dicembre/);
    mockLang = "id";
    const id = chip("2026-12-13T00:00:00+00:00");
    expect(id.textContent).toBe("⏰ 3 hari lagi");
    expect(id.querySelector("span")?.getAttribute("title")).toMatch(/Desember/);
    mockLang = "ru";
    const ruOneYear = chip("2027-12-12T00:00:00+00:00");
    expect(ruOneYear.textContent).toBe("Осталось 1 г.");
    const ruLong = chip("2032-12-10T00:00:00+00:00");
    expect(ruLong.textContent).toBe("Осталось 6 л.");
  });

  it("uses singular agreement for 1 year spans in IT and FR", () => {
    mockLang = "it";
    expect(chip("2027-12-12T00:00:00+00:00").textContent).toBe(
      "1 anno rimasto",
    );
    mockLang = "fr";
    expect(chip("2027-12-12T00:00:00+00:00").textContent).toBe("1 an restant");
  });

  it("localises age mode past 7 days with singular and Russian plural forms", () => {
    mockLang = "it";
    expect(chip("2026-11-01T00:00:00+00:00", "age").textContent).toBe(
      "1 mese fa",
    );
    expect(chip("2026-09-01T00:00:00+00:00", "age").textContent).toBe(
      "3 mesi fa",
    );
    mockLang = "ru";
    expect(chip("2024-12-01T00:00:00+00:00", "age").textContent).toBe(
      "2 г. назад",
    );
    expect(chip("2021-12-01T00:00:00+00:00", "age").textContent).toBe(
      "5 л. назад",
    );
  });
});
