import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LOCALES, type Locale } from "@/i18n/types";
import { PrivacyChangeNotice } from "./PrivacyChangeNotice";
import { policyPath } from "./policy/path";

const STARTS: Record<Locale, [next: string, done: string]> = {
  en: [
    "From 16 January 2027 this page changes:",
    "On 16 January 2027 this page changed:",
  ],
  id: [
    "Mulai 16 Januari 2027 halaman ini berubah:",
    "Pada 16 Januari 2027 halaman ini telah berubah:",
  ],
  it: [
    "Dal 16 gennaio 2027 questa pagina cambia:",
    "Il 16 gennaio 2027 questa pagina è cambiata:",
  ],
  ru: [
    "С 16 января 2027 года эта страница меняется:",
    "16 января 2027 года эта страница изменилась:",
  ],
  fr: [
    "À partir du 16 janvier 2027, cette page change :",
    "Le 16 janvier 2027, cette page a changé :",
  ],
};

const at = (baliTime: string) =>
  vi.setSystemTime(new Date(`${baliTime}+08:00`));

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

describe.each(LOCALES)("the privacy change notice in %s", (locale) => {
  const [next, done] = STARTS[locale];

  it.each([
    ["2027-01-15T23:59:59", next],
    ["2027-01-16T00:00:00", done],
    ["2027-02-15T23:59:59", done],
  ])("at %s in Bali reads true", (time, start) => {
    at(time);
    const { container } = render(<PrivacyChangeNotice locale={locale} />);
    expect(container.textContent?.startsWith(start)).toBe(true);
    expect(container.firstElementChild).not.toHaveClass("invisible");
  });

  it("is gone after 15 February", () => {
    at("2027-02-16T00:00:00");
    const { container } = render(<PrivacyChangeNotice locale={locale} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("links to the privacy page in the portal, which it names", () => {
    at("2027-01-10T12:00:00");
    render(<PrivacyChangeNotice locale={locale} portal />);
    const link = screen.getByRole("link");
    expect(link).toHaveAttribute("href", policyPath(locale));
    expect(link).not.toHaveTextContent(next);
  });
});
