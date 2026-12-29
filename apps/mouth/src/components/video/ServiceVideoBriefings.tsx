import Link from "next/link";
import { ZeroVideoPlayer } from "@/components/video/ZeroVideoPlayer";
import {
  getVideoShortsBySlugs,
  getVideoShortsForService,
  type ResolvedVideoShort,
} from "@/lib/video-shorts";

export interface ServiceVideoBriefingsProps {
  /** Match all manifest briefings whose serviceHref is /services/<serviceSlug>. */
  serviceSlug?: string;
  /** Explicit ordered list of video slugs to render (overrides serviceSlug). */
  slugs?: readonly string[];
  /** Visual framing: full-bleed banded section (default) or compact inline block. */
  variant?: "section" | "inline";
}

function resolveItems(
  serviceSlug?: string,
  slugs?: readonly string[],
): ResolvedVideoShort[] {
  if (slugs && slugs.length > 0) {
    return getVideoShortsBySlugs(slugs);
  }
  if (serviceSlug) {
    return getVideoShortsForService(serviceSlug);
  }
  return [];
}

export function ServiceVideoBriefings({
  serviceSlug,
  slugs,
  variant = "section",
}: ServiceVideoBriefingsProps) {
  const items = resolveItems(serviceSlug, slugs);
  if (items.length === 0) return null;

  const isSingle = items.length === 1;
  const headingText = isSingle
    ? "20-Second Desk Briefing"
    : "20-Second Desk Briefings";

  const body = isSingle ? (
    <div
      className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center rounded-xl p-6 md:p-8"
      style={{
        background: "var(--r19-surface)",
        border: "1px solid var(--r19-line)",
      }}
    >
      <div className="lg:col-span-5">
        <ZeroVideoPlayer
          title={items[0].title}
          tag={items[0].tag}
          headline={items[0].headline}
          actionCue={items[0].actionCue}
          durationSec={items[0].durationSec}
          videoUrl={items[0].videoUrl}
          posterUrl={items[0].posterUrl}
          captionsUrl={items[0].captionsUrl}
          transcript={items[0].transcript}
          aspectRatio={items[0].aspectRatio}
          inLanguage={items[0].inLanguage}
          priority={false}
        />
      </div>

      <div className="lg:col-span-7 space-y-4">
        <p
          className="text-xs font-semibold uppercase tracking-[0.16em]"
          style={{ color: "var(--r19-copper)" }}
        >
          {items[0].tag}
        </p>
        <h2
          className="tracking-tight"
          style={{
            fontFamily: "var(--font-serif)",
            fontWeight: 500,
            fontSize: "clamp(22px, 2.4vw, 30px)",
            lineHeight: 1.15,
            color: "var(--r19-ink, var(--text-primary))",
          }}
        >
          {items[0].headline}
        </h2>
        <p
          className="text-base leading-relaxed"
          style={{ color: "var(--r19-muted, var(--text-secondary))" }}
        >
          {items[0].description}
        </p>
        <p
          className="text-sm leading-relaxed rounded-lg px-4 py-3"
          style={{
            background: "var(--r19-wash)",
            borderLeft: "3px solid var(--r19-copper)",
            color: "var(--r19-ink, var(--text-primary))",
          }}
        >
          {items[0].actionCue}
        </p>
        <div className="pt-2 flex flex-wrap items-center gap-6">
          <Link
            href={`/v/${items[0].slug}`}
            className="inline-flex items-center gap-2 text-sm font-medium transition-opacity hover:opacity-75"
            style={{ color: "var(--r19-copper)" }}
          >
            Open standalone briefing page →
          </Link>
          <Link
            href="/v"
            className="inline-flex items-center gap-2 text-sm font-medium transition-opacity hover:opacity-75"
            style={{ color: "var(--r19-muted, var(--text-secondary))" }}
          >
            Browse all video briefings →
          </Link>
        </div>
      </div>
    </div>
  ) : (
    <>
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p
            className="text-xs font-semibold uppercase tracking-[0.16em] mb-2"
            style={{ color: "var(--r19-copper)" }}
          >
            From the Kerobokan Desk
          </p>
          <h2
            className="tracking-tight"
            style={{
              fontFamily: "var(--font-serif)",
              fontWeight: 500,
              fontSize: "clamp(22px, 2.2vw, 28px)",
              color: "var(--r19-ink, var(--text-primary))",
            }}
          >
            {headingText}
          </h2>
        </div>
        <Link
          href="/v"
          className="inline-flex items-center gap-1.5 text-sm font-medium transition-opacity hover:opacity-75"
          style={{ color: "var(--r19-copper)" }}
        >
          Browse all video briefings →
        </Link>
      </div>

      <div
        className={`grid grid-cols-1 ${items.length === 2 ? "md:grid-cols-2" : "md:grid-cols-3"} gap-8`}
      >
        {items.map((item) => (
          <article
            key={item.slug}
            className="flex flex-col rounded-xl p-5"
            style={{
              background: "var(--r19-surface)",
              border: "1px solid var(--r19-line)",
            }}
          >
            <ZeroVideoPlayer
              title={item.title}
              tag={item.tag}
              headline={item.headline}
              actionCue={item.actionCue}
              durationSec={item.durationSec}
              videoUrl={item.videoUrl}
              posterUrl={item.posterUrl}
              captionsUrl={item.captionsUrl}
              transcript={item.transcript}
              aspectRatio={item.aspectRatio}
              inLanguage={item.inLanguage}
              priority={false}
            />
            <div className="mt-4 flex flex-1 flex-col justify-between space-y-3">
              <div>
                <p
                  className="text-[11px] font-semibold uppercase tracking-[0.12em] mb-1"
                  style={{ color: "var(--r19-copper)" }}
                >
                  {item.tag}
                </p>
                <h3
                  className="text-base font-medium leading-snug mb-1.5"
                  style={{ color: "var(--r19-ink, var(--text-primary))" }}
                >
                  {item.title}
                </h3>
                <p
                  className="text-sm leading-relaxed"
                  style={{ color: "var(--r19-muted, var(--text-secondary))" }}
                >
                  {item.actionCue}
                </p>
              </div>
              <Link
                href={`/v/${item.slug}`}
                className="inline-flex items-center gap-1.5 text-sm font-medium transition-opacity hover:opacity-75"
                style={{ color: "var(--r19-copper)" }}
              >
                Open full briefing →
              </Link>
            </div>
          </article>
        ))}
      </div>
    </>
  );

  if (variant === "inline") {
    return (
      <section aria-label={headingText} className="pb-16 md:pb-24">
        {body}
      </section>
    );
  }

  return (
    <section
      aria-label={headingText}
      style={{ borderBottom: "1px solid var(--border-subtle)" }}
    >
      <div className="max-w-[1400px] mx-auto px-6 lg:px-8 py-16">{body}</div>
    </section>
  );
}
