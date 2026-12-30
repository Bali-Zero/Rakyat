import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import {
  buildVideoHubJsonLd,
  formatTimestamp,
  getAllVideoShorts,
  getVideoShortChannel,
  type ResolvedVideoShort,
} from "@/lib/video-shorts";

const ORIGIN = "https://balizero.com";

export const metadata: Metadata = {
  title: "Bali Regulatory Video Briefings",
  description:
    "Watch short Bali Zero regulatory briefings on KITAS, visas, PT PMA company setup, Coretax filing, and Bali villa zoning, with full transcripts.",
  alternates: {
    canonical: `${ORIGIN}/v`,
  },
  openGraph: {
    type: "website",
    locale: "en_US",
    siteName: "Bali Zero",
    url: `${ORIGIN}/v`,
    title: "Bali Regulatory Video Briefings | Bali Zero",
    description:
      "Concise regulatory briefings on Indonesian visas, PT PMA company setup, Coretax compliance, and Bali villa zoning, with captions and transcripts.",
    images: [{ url: `${ORIGIN}/static/og-image.jpg`, width: 1200, height: 630 }],
  },
};

interface BriefingGroup {
  id: string;
  eyebrow: string;
  heading: string;
  description: string;
  items: ResolvedVideoShort[];
}

function buildGroups(shorts: readonly ResolvedVideoShort[]): BriefingGroup[] {
  const baliFirm = shorts
    .filter((s) => s.series === "the-bali-firm")
    .sort((a, b) => (a.episodeNumber ?? 0) - (b.episodeNumber ?? 0));
  const enVisa = shorts.filter(
    (s) => getVideoShortChannel(s) === "en" && s.funnel === "visa",
  );
  const enProperty = shorts.filter(
    (s) => getVideoShortChannel(s) === "en" && s.funnel === "property",
  );
  const enCorporateTax = shorts.filter(
    (s) =>
      getVideoShortChannel(s) === "en" &&
      s.series !== "the-bali-firm" &&
      (s.funnel === "kbli" || s.funnel === "tax"),
  );
  const idBriefings = shorts.filter((s) => getVideoShortChannel(s) === "id");
  const b2bBriefings = shorts.filter((s) => getVideoShortChannel(s) === "b2b");

  return [
    {
      id: "the-bali-firm",
      eyebrow: "Bali Zero Originals · Serialized Drama",
      heading: "The Bali Firm — Episode 01 Trilogy",
      description:
        "Follow Part 1 through Part 3 to see how zero-sales PT PMA filings, undocumented shareholder transfers, and third-party foreign wires trigger real Indonesian tax exposure.",
      items: baliFirm,
    },
    {
      id: "visa",
      eyebrow: "Immigration & Stay Permits",
      heading: "Visa & KITAS Briefings (EN)",
      description:
        "Clear rules for Remote Worker E33G, Investor E28A, Working E23, Dependent E31B, C2 Business Visa, and C7A Performer permits.",
      items: enVisa,
    },
    {
      id: "property",
      eyebrow: "Land, Zoning & Villa Licensing",
      heading: "Property & Zoning Briefings (EN)",
      description:
        "RDTR Pink vs Green zoning, Hak Milik nominee traps, sublease SLF compliance, BPN SKPT checks, and road servitude deeds.",
      items: enProperty,
    },
    {
      id: "tax",
      eyebrow: "PT PMA & Coretax",
      heading: "Company & Tax Compliance Briefings (EN)",
      description:
        "KBLI 2025 activity code rules, annual Coretax SPT deadlines, tax penalty remission scope, and PT PMA setup essentials.",
      items: enCorporateTax,
    },
    {
      id: "id",
      eyebrow: "Bahasa Indonesia",
      heading: "Ringkasan Regulasi (Bahasa Indonesia)",
      description:
        "Penjelasan singkat aturan PBG/SLF, pelaporan Coretax, LKPM, KBLI, dan izin tinggal investor maupun pekerja asing.",
      items: idBriefings,
    },
    {
      id: "b2b",
      eyebrow: "Advisors & Brokers",
      heading: "B2B Partner Briefings",
      description:
        "Due-diligence briefs built for real estate brokers, developers, architects, villa operators, and notaries across Bali.",
      items: b2bBriefings,
    },
  ].filter((group) => group.items.length > 0);
}

export default function VideoBriefingsHubPage() {
  const allShorts = getAllVideoShorts();
  const groups = buildGroups(allShorts);

  return (
    <div className="bg-[var(--r19-paper)] text-[var(--r19-ink)]">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: serializeJsonLd(buildVideoHubJsonLd(allShorts, ORIGIN)),
        }}
      />

      <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8 py-12 sm:py-16">
        <nav
          aria-label="Breadcrumb"
          className="mb-6 flex items-center gap-2 text-xs text-[var(--r19-muted)]"
        >
          <Link href="/" className="hover:underline underline-offset-4">
            Home
          </Link>
          <span aria-hidden="true">/</span>
          <span aria-current="page" className="font-medium text-[var(--r19-ink)]">
            Video Briefings
          </span>
        </nav>

        <header className="mb-10 max-w-3xl space-y-4">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--r19-copper)]">
            Kerobokan Desk · Video Library
          </p>
          <h1
            className="text-3xl sm:text-4xl font-medium tracking-tight leading-tight text-[var(--r19-ink)]"
            style={{ fontFamily: "var(--font-serif)" }}
          >
            Bali Regulatory Video Briefings
          </h1>
          <p className="text-base leading-relaxed text-[var(--r19-muted)]">
            Every briefing pairs a focused regulatory video with statutory references and a full
            transcript for fast verification across visas, PT PMA companies, taxes, and Bali property.
          </p>

          <nav
            aria-label="Briefing categories"
            className="flex flex-wrap gap-2 pt-2"
          >
            {groups.map((group) => (
              <a
                key={group.id}
                href={`#${group.id}`}
                className="rounded-full border border-[var(--r19-line)] bg-[var(--r19-surface)] px-3.5 py-1.5 text-xs font-medium text-[var(--r19-ink)] hover:border-[var(--r19-copper)] transition-colors"
              >
                {group.heading} ({group.items.length})
              </a>
            ))}
          </nav>
        </header>

        <div className="space-y-14">
          {groups.map((group) => (
            <section
              key={group.id}
              id={group.id}
              aria-labelledby={`heading-${group.id}`}
              className="scroll-mt-24 space-y-6"
            >
              <div className="border-b border-[var(--r19-line)] pb-4">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--r19-copper)]">
                  {group.eyebrow}
                </p>
                <h2
                  id={`heading-${group.id}`}
                  className="mt-1 text-2xl font-medium tracking-tight text-[var(--r19-ink)]"
                  style={{ fontFamily: "var(--font-serif)" }}
                >
                  {group.heading}
                </h2>
                <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-[var(--r19-muted)]">
                  {group.description}
                </p>
              </div>

              <ul className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
                {group.items.map((item) => {
                  const isWide = item.aspectRatio === "16:9";
                  return (
                    <li key={item.slug}>
                      <article className="h-full flex flex-col rounded-xl border border-[var(--r19-line)] bg-[var(--r19-surface)] overflow-hidden transition-shadow hover:shadow-md">
                        <Link
                          href={`/v/${item.slug}`}
                          className="group flex flex-1 flex-col focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--r19-copper)]"
                        >
                          <div
                            className={`relative w-full ${isWide ? "aspect-video" : "aspect-[9/16] max-h-[300px]"} overflow-hidden`}
                            style={{ background: "var(--surface-ink, #0a0a0a)" }}
                          >
                            {item.posterUrl ? (
                              <Image
                                src={item.posterUrl}
                                alt={`${item.title} video briefing poster`}
                                width={isWide ? 640 : 360}
                                height={isWide ? 360 : 640}
                                sizes="(max-width: 640px) 100vw, (max-width: 1024px) 50vw, 33vw"
                                className="w-full h-full object-cover transition-transform duration-300 group-hover:scale-[1.02]"
                              />
                            ) : (
                              <div
                                className="w-full h-full flex flex-col justify-between p-5"
                                style={{ color: "var(--r19-cta-ink, #ffffff)" }}
                              >
                                <span className="text-[11px] font-semibold uppercase tracking-[0.12em] opacity-80">
                                  {item.tag}
                                </span>
                                <p className="text-base font-medium leading-snug">
                                  {item.headline}
                                </p>
                                <span className="text-[11px] uppercase tracking-[0.14em] opacity-65">
                                  Bali Zero Briefing
                                </span>
                              </div>
                            )}
                            <span
                              className="absolute bottom-2.5 right-2.5 rounded px-2 py-0.5 text-[11px] font-semibold tabular-nums"
                              style={{
                                background: "var(--surface-ink, #0a0a0a)",
                                color: "var(--r19-cta-ink, #ffffff)",
                              }}
                            >
                              {formatTimestamp(item.durationSec)}
                            </span>
                          </div>

                          <div className="flex flex-1 flex-col justify-between p-5 space-y-3">
                            <div>
                              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--r19-copper)]">
                                {item.tag}
                              </p>
                              <h3 className="mt-1 text-base font-medium leading-snug text-[var(--r19-ink)] group-hover:underline underline-offset-4">
                                {item.title}
                              </h3>
                              <p className="mt-1.5 text-sm leading-relaxed text-[var(--r19-muted)]">
                                {item.description}
                              </p>
                            </div>
                            <span className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--r19-copper)]">
                              Watch briefing & transcript →
                            </span>
                          </div>
                        </Link>
                      </article>
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
