import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { CHAPTERS } from "@/components/book/book-data";
import { I18nProvider } from "@/i18n";
import * as bookRoot from "./page";
import * as bookChapter from "./[chapter]/page";

vi.mock("next/image", () => ({
  default: (props: Record<string, unknown>) => (
    <img alt={String(props.alt ?? "")} src={String(props.src ?? "")} />
  ),
}));

describe("BZ-009: /book and /book/[chapter] self-canonicals and semantic H1", () => {
  it("/book declares its own canonical URL and preserves openGraph type/siteName", () => {
    const meta = (
      bookRoot as {
        metadata?: {
          alternates?: { canonical?: string };
          openGraph?: { url?: string; type?: string; siteName?: string };
        };
      }
    ).metadata;
    expect(meta?.alternates?.canonical).toBe("https://balizero.com/book");
    expect(meta?.openGraph?.url).toBe("https://balizero.com/book");
    expect(meta?.openGraph?.type).toBe("website");
    expect(meta?.openGraph?.siteName).toBe("Bali Zero");
  });

  it("/book/[chapter] declares a chapter-specific self-canonical and og:url", async () => {
    for (const chapter of CHAPTERS) {
      const meta = await bookChapter.generateMetadata({
        params: Promise.resolve({ chapter: chapter.id }),
      });
      expect(meta.alternates?.canonical).toBe(
        `https://balizero.com/book/${chapter.id}`,
      );
      expect(meta.openGraph?.url).toBe(
        `https://balizero.com/book/${chapter.id}`,
      );
    }
  });

  it("/book renders a single semantic <h1> heading on initial SSR", () => {
    const html = renderToString(
      <I18nProvider>{bookRoot.default()}</I18nProvider>,
    );
    const doc = new DOMParser().parseFromString(html, "text/html");
    const h1s = doc.querySelectorAll("h1");
    expect(h1s.length).toBe(1);
    expect(h1s[0].textContent?.trim().length).toBeGreaterThan(3);
  });
});
