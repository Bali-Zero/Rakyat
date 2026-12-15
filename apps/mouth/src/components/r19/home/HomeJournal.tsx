import { getAllArticles, getPinnedMdxArticles } from "@/lib/blog/articles";
import homepageLayout from "@/content/homepage-layout.json";
import Link from "next/link";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { Journal } from "./Journal";
import {
  insightSlots,
  selectInsightArticles,
  selectJournalArticles,
} from "./journal/adapter";
import type { JournalArticle } from "./journal/types";

const BASE_URL = process.env.NEXT_PUBLIC_PUBLIC_URL || "https://balizero.com";

/**
 * The homepage changes when the stories it shows change, so its WebPage
 * dateModified is the newest date among those stories. No stories, or none
 * with a valid date, means no block: the date is never invented.
 */
function HomeWebPageJsonLd({
  shown,
}: Readonly<{ shown: readonly JournalArticle[] }>) {
  const dates = shown
    .map((article) => article.date?.iso)
    .filter((iso): iso is string => typeof iso === "string")
    .sort();
  const newest: string | undefined = dates[dates.length - 1];
  if (!newest) return null;
  const schema = {
    "@context": "https://schema.org",
    "@type": "WebPage",
    "@id": `${BASE_URL}/#webpage`,
    url: BASE_URL,
    name: "Bali Zero",
    isPartOf: { "@id": `${BASE_URL}/#website` },
    dateModified: newest,
  };
  return (
    <script
      id="home-webpage-jsonld"
      type="application/ld+json"
      dangerouslySetInnerHTML={{ __html: serializeJsonLd(schema) }}
    />
  );
}

export async function HomeJournal() {
  let articles: ReturnType<typeof selectJournalArticles> = [];
  let insights: ReturnType<typeof selectInsightArticles> = [];
  let status: "ready" | "empty" | "unavailable" = "empty";
  try {
    const result = await getAllArticles({});
    articles = selectJournalArticles(result.articles, homepageLayout);
    status = articles.length ? "ready" : "empty";
  } catch {
    // Handle reader/adapter failure here; React rendering stays outside the catch.
    status = "unavailable";
  }
  if (status === "ready") {
    try {
      // Pins come from their own MDX files, never from the feed or the backend.
      const layout: Record<string, string> = homepageLayout;
      const pins = await getPinnedMdxArticles(
        insightSlots.map((slot) => layout[slot]),
      );
      insights = selectInsightArticles(
        pins,
        layout,
        articles.map((article) => article.slug),
      );
    } catch {
      insights = [];
    }
  }
  return (
    <>
      {status === "ready" && (
        <HomeWebPageJsonLd shown={[...articles, ...insights]} />
      )}
      <Journal
        articles={articles}
        insights={insights}
        status={status}
        indexHref="/news"
      />
    </>
  );
}

export function JournalPending() {
  return (
    <div className="wrap">
      <section
        className="journal"
        aria-busy="true"
        aria-label="The Bali Zero Journal"
      >
        <h2>The Bali Zero Journal</h2>
        {/* Streamed into the server HTML before the stories resolve, so it
            must read as content, not as a placeholder: a crawler kept
            "Loading the latest stories…" as homepage copy. */}
        <p>
          <Link className="textlink" href="/news">
            Read the latest stories in the Journal{" "}
            <span aria-hidden="true">↗</span>
          </Link>
        </p>
      </section>
    </div>
  );
}
