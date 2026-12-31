import { render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ArticleListItem } from "@/lib/blog/types";
import { KeepReading } from "./KeepReading";

const article = {
  slug: "kitas-costs",
  title: "KITAS costs",
  excerpt: "What it costs.",
  category: "visas",
  coverImage: "/static/cover.jpg",
  publishedAt: new Date("2026-01-02"),
  readingTime: 4,
} as ArticleListItem;

it.each([
  ["en", "Keep reading", "/visas/kitas-costs"],
  ["it", "Continua a leggere", "/it/visas/kitas-costs"],
] as const)(
  "links the %s article under a named section",
  (locale, name, href) => {
    render(<KeepReading articles={[article]} locale={locale} />);
    const section = screen.getByRole("region", { name });
    expect(section).toHaveAttribute("lang", locale);
    const link = within(section).getByRole("link", { name: /KITAS costs/ });
    expect(link).toHaveAttribute("href", href);
    expect(link).toHaveTextContent("4 min read");
  },
);

it("marks a title that was never translated with its own language", () => {
  render(
    <KeepReading articles={[{ ...article, titleLocale: "en" }]} locale="fr" />,
  );
  expect(screen.getByRole("heading", { level: 3 })).toHaveAttribute(
    "lang",
    "en",
  );
});
