import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LOCALES, type Locale } from "@/i18n/types";
import { PrivacyChangeNotice } from "./PrivacyChangeNotice";

const STARTS: Record<Locale, [page: string, path: string]> = {
  en: ["This page changed in January 2027: it says", "/privacy"],
  id: ["Halaman ini berubah pada Januari 2027: isinya", "/id/privacy"],
  it: ["Questa pagina è cambiata a gennaio 2027: dice", "/it/privacy"],
  ru: ["Эта страница изменилась в январе 2027 года: в ней", "/ru/privacy"],
  fr: ["Cette page a changé en janvier 2027 : elle", "/fr/privacy"],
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
  const [start, path] = STARTS[locale];

  it("is there until 15 February", () => {
    at("2027-02-15T23:59:59");
    const { container } = render(<PrivacyChangeNotice locale={locale} />);
    expect(container.textContent?.startsWith(start)).toBe(true);
    expect(container.firstElementChild).not.toHaveClass("invisible");
  });

  it("is gone after it", () => {
    at("2027-02-16T00:00:00");
    const { container } = render(<PrivacyChangeNotice locale={locale} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("names the privacy page in the portal and links to it in the same language", () => {
    at("2027-01-10T12:00:00");
    render(<PrivacyChangeNotice locale={locale} portal />);
    const link = screen.getByRole("link");
    expect(link).toHaveAttribute("href", path);
    expect(link).not.toHaveTextContent(start);
  });
});
