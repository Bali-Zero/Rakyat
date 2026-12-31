import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { WhatsAppLeadButton } from "@/components/lead/WhatsAppLeadButton";
import { ZeroVideoPlayer } from "@/components/video/ZeroVideoPlayer";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import {
  appendPartnerRef,
  buildPartnerWhatsAppGreeting,
  buildVideoBreadcrumbJsonLd,
  buildVideoJsonLd,
  formatTimestamp,
  getAllVideoShorts,
  getRelatedVideoShorts,
  getSeriesNavigation,
  getVideoShortBySlug,
  getVideoShortChannel,
  sanitizePartnerRef,
} from "@/lib/video-shorts";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

const ORIGIN = "https://balizero.com";

export function generateStaticParams(): { slug: string }[] {
  return getAllVideoShorts().map((short) => ({ slug: short.slug }));
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const short = getVideoShortBySlug(slug);
  if (!short) {
    return { title: "Briefing Not Found", robots: { index: false, follow: false } };
  }

  const canonicalUrl = `${ORIGIN}/v/${short.slug}`;
  const isWide = short.aspectRatio === "16:9";
  return {
    title: short.title,
    description: short.description,
    alternates: {
      canonical: canonicalUrl,
    },
    openGraph: {
      type: "video.other",
      locale: short.inLanguage === "id" ? "id_ID" : "en_US",
      siteName: "Bali Zero",
      url: canonicalUrl,
      title: `${short.title} | Bali Zero`,
      description: short.description,
      ...(short.posterUrl
        ? {
            images: [{
              url: short.posterUrl.startsWith("/") ? `${ORIGIN}${short.posterUrl}` : short.posterUrl,
              width: short.posterUrl.startsWith("/static/") ? 1200 : isWide ? 1920 : 1080,
              height: short.posterUrl.startsWith("/static/") ? 630 : isWide ? 1080 : 1920,
            }],
          }
        : {}),
      ...(short.videoUrl
        ? {
            videos: [{
              url: short.videoUrl,
              secureUrl: short.videoUrl,
              type: "video/mp4",
              width: isWide ? 1920 : 1080,
              height: isWide ? 1080 : 1920,
            }],
          }
        : {}),
    },
  };
}

export default async function VideoShortPage({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string }>;
  searchParams?: Promise<{ ref?: string | string[] }>;
}) {
  const { slug } = await params;
  const short = getVideoShortBySlug(slug);
  if (!short) notFound();

  const partnerRef = sanitizePartnerRef((searchParams ? await searchParams : undefined)?.ref);
  const channel = getVideoShortChannel(short);
  const seriesNav = getSeriesNavigation(short);
  const related = getRelatedVideoShorts(short);
  const relatedHeading =
    channel === "b2b"
      ? "More Partner Co-Sell Briefings"
      : channel === "id"
        ? "Ringkasan Regulasi Lainnya"
        : "More Desk Briefings";
  const primaryHref = short.serviceHref === "/property/eligibility"
    ? appendPartnerRef(short.serviceHref, partnerRef)
    : short.serviceHref;
  const secondaryHref = short.secondaryHref === "/property/eligibility"
    ? appendPartnerRef(short.secondaryHref, partnerRef)
    : short.secondaryHref;
  const waFallback = buildWhatsAppLink(
    short.funnel,
    buildPartnerWhatsAppGreeting(short.whatsappGreeting, partnerRef),
  );
  const isWide = short.aspectRatio === "16:9";

  return (
    <div className="mx-auto max-w-5xl px-4 sm:px-6 py-10 sm:py-14">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: serializeJsonLd(buildVideoJsonLd(short, ORIGIN)) }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: serializeJsonLd(buildVideoBreadcrumbJsonLd(short, ORIGIN)) }}
      />

      <nav aria-label="Breadcrumb" className="mb-6 flex flex-wrap items-center gap-2 text-xs opacity-75">
        <Link href="/" className="hover:underline underline-offset-4">
          Home
        </Link>
        <span aria-hidden="true">/</span>
        <Link href="/v" className="hover:underline underline-offset-4">
          Video Briefings
        </Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page" className="font-medium opacity-100">
          {short.title}
        </span>
      </nav>

      {partnerRef ? (
        <div role="note" className="mb-6 inline-flex flex-wrap items-center gap-2 rounded-xl border border-current/20 bg-current/[0.04] px-4 py-2 text-xs font-medium">
          <span>Referral code attached: {partnerRef} — verify all payment details directly with Bali Zero.</span>
        </div>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-start">
        <div className={isWide ? "lg:col-span-6" : "lg:col-span-5"}>
          <ZeroVideoPlayer
            priority
            defaultOpenTranscript
            title={short.title}
            tag={short.tag}
            headline={short.headline}
            actionCue={short.actionCue}
            durationSec={short.durationSec}
            videoUrl={short.videoUrl}
            posterUrl={short.posterUrl}
            captionsUrl={short.captionsUrl}
            transcript={short.transcript}
            aspectRatio={short.aspectRatio}
            inLanguage={short.inLanguage}
            embedUrl={short.embedUrl}
          />
        </div>

        <div className={`${isWide ? "lg:col-span-6" : "lg:col-span-7"} space-y-6`}>
          <div className="inline-flex items-center gap-2 rounded-full border border-current/20 px-3 py-1 text-xs font-semibold tracking-wider uppercase">
            <span>{short.tag}</span>
          </div>

          <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight leading-tight [text-wrap:balance]">
            {short.headline}
          </h1>

          <p className="text-base sm:text-lg leading-relaxed opacity-85 [text-wrap:pretty]">
            {short.description}
          </p>

          {short.chapters.length > 0 ? (
            <section aria-label="Briefing chapters" className="rounded-2xl border border-current/15 bg-current/[0.02] p-5 space-y-3">
              <h2 className="text-xs font-bold uppercase tracking-wider opacity-75">Chapters</h2>
              <ol className="space-y-2 text-sm">
                {short.chapters.map((ch) => (
                  <li key={`${ch.startOffset}-${ch.name}`} className="flex items-baseline gap-3">
                    <span className="font-mono text-xs opacity-70 tabular-nums shrink-0">{formatTimestamp(ch.startOffset)}</span>
                    <span className="leading-snug">{ch.name}</span>
                  </li>
                ))}
              </ol>
            </section>
          ) : null}

          {short.citations.length > 0 ? (
            <section aria-label="Statutory references" className="space-y-2.5">
              <h2 className="text-xs font-bold uppercase tracking-wider opacity-75">Statutory References</h2>
              <ul className="flex flex-wrap gap-2">
                {short.citations.map((citation) => (
                  <li key={citation} className="rounded-lg border border-current/20 bg-current/[0.03] px-3 py-1 text-xs font-medium">
                    {citation}
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          <div className="rounded-2xl border border-current/15 bg-current/[0.03] p-5 space-y-4">
            <h2 className="text-sm font-bold uppercase tracking-wider opacity-75">Next Step</h2>
            <p className="text-sm sm:text-base leading-relaxed [text-wrap:pretty]">{short.actionCue}</p>

            <div className="flex flex-wrap gap-3 pt-1">
              <WhatsAppLeadButton
                source="cta_handoff"
                resultHash={`video-${short.slug}`}
                fallbackHref={waFallback}
                context={{
                  video_slug: short.slug,
                  video_code: short.code,
                  funnel: short.funnel,
                  desk_ref: short.deskRef,
                  ...(partnerRef ? { partner_ref: partnerRef } : {}),
                }}
                whatsappContext={[
                  { label: "Briefing", value: short.title },
                  { label: "Topic", value: short.tag },
                  ...(partnerRef ? [{ label: "Partner Ref", value: partnerRef }] : []),
                ]}
                className="min-h-[44px] inline-flex items-center justify-center rounded-xl bg-[#25D366] text-[var(--accent-whatsapp-ink)] font-semibold px-5 py-2.5 text-sm transition-opacity hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#25D366]"
              >
                Ask Our Team on WhatsApp
              </WhatsAppLeadButton>

              <Link href={primaryHref} className="min-h-[44px] inline-flex items-center justify-center rounded-xl border border-current/25 px-5 py-2.5 text-sm font-semibold hover:bg-current/[0.06] focus-visible:outline-2 focus-visible:outline-offset-2">
                {short.serviceLabel}
              </Link>

              {short.secondaryHref !== short.serviceHref ? (
                <Link href={secondaryHref} className="min-h-[44px] inline-flex items-center justify-center rounded-xl border border-current/15 px-4 py-2.5 text-sm font-medium opacity-85 hover:opacity-100 focus-visible:outline-2 focus-visible:outline-offset-2">
                  {short.secondaryLabel}
                </Link>
              ) : null}
            </div>

            {short.secondaryHref !== "/partner-program" ? (
              <p className="text-xs opacity-75 pt-1">
                Sharing with a client?{" "}
                <Link href="/partner-program" className="underline underline-offset-4 hover:opacity-100">
                  Generate a Co-Sell Partner link →
                </Link>
              </p>
            ) : null}
          </div>

          {seriesNav && seriesNav.episodes.length > 1 ? (
            <nav
              aria-label="Episode navigation"
              className="rounded-2xl border border-current/15 bg-current/[0.03] p-5 space-y-4"
            >
              <div className="space-y-1">
                <p className="text-[11px] font-bold uppercase tracking-wider opacity-70">
                  {seriesNav.seriesTitle}
                </p>
                <p className="text-sm font-semibold">
                  Part {short.episodeNumber} of {short.episodeTotal ?? seriesNav.episodes.length}
                </p>
              </div>
              <ol className="flex flex-wrap gap-2">
                {seriesNav.episodes.map((ep) => {
                  const isCurrent = ep.slug === short.slug;
                  return (
                    <li key={ep.slug}>
                      <Link
                        href={appendPartnerRef(`/v/${ep.slug}`, partnerRef)}
                        aria-current={isCurrent ? "page" : undefined}
                        className={
                          isCurrent
                            ? "inline-flex items-center rounded-lg border border-current px-3 py-1.5 text-xs font-bold"
                            : "inline-flex items-center rounded-lg border border-current/20 px-3 py-1.5 text-xs font-medium opacity-80 hover:opacity-100 hover:bg-current/[0.05]"
                        }
                      >
                        Part {ep.episodeNumber}
                      </Link>
                    </li>
                  );
                })}
              </ol>
              <div className="flex flex-wrap items-center justify-between gap-3 pt-1 text-xs font-semibold">
                {seriesNav.prev ? (
                  <Link
                    href={appendPartnerRef(`/v/${seriesNav.prev.slug}`, partnerRef)}
                    className="underline underline-offset-4 hover:opacity-80"
                  >
                    ← Previous Episode (Part {seriesNav.prev.episodeNumber})
                  </Link>
                ) : (
                  <span className="opacity-70">Series opener</span>
                )}
                {seriesNav.next ? (
                  <Link
                    href={appendPartnerRef(`/v/${seriesNav.next.slug}`, partnerRef)}
                    className="underline underline-offset-4 hover:opacity-80"
                  >
                    Next Episode (Part {seriesNav.next.episodeNumber}) →
                  </Link>
                ) : (
                  <span className="opacity-70">Episode finale</span>
                )}
              </div>
              {short.socialLinks.youtube || short.socialLinks.instagram ? (
                <div className="flex flex-wrap gap-3 border-t border-current/10 pt-3 text-xs font-medium">
                  {short.socialLinks.youtube ? (
                    <a
                      href={short.socialLinks.youtube}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline underline-offset-4 opacity-85 hover:opacity-100"
                    >
                      Watch on YouTube ↗
                    </a>
                  ) : null}
                  {short.socialLinks.instagram ? (
                    <a
                      href={short.socialLinks.instagram}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline underline-offset-4 opacity-85 hover:opacity-100"
                    >
                      Watch on Instagram ↗
                    </a>
                  ) : null}
                </div>
              ) : null}
            </nav>
          ) : null}

          <section aria-label="More desk briefings" className="pt-4 space-y-3">
            <h2 className="text-sm font-bold uppercase tracking-wider opacity-75">{relatedHeading}</h2>
            <ul className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {related.map((item) => (
                <li key={item.slug}>
                  <Link
                    href={appendPartnerRef(`/v/${item.slug}`, partnerRef)}
                    className="block rounded-xl border border-current/15 p-3.5 hover:bg-current/[0.04] transition-colors focus-visible:outline-2 focus-visible:outline-offset-2"
                  >
                    <span className="block text-[11px] font-bold tracking-wider uppercase opacity-70">{item.tag}</span>
                    <span className="mt-1 block text-sm font-semibold leading-snug">{item.title}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
}
