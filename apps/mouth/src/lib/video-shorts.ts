import rawManifest from "@/data/video-manifest.json";
import type { Funnel } from "@/lib/whatsapp-utm";

export type VideoAspectRatio = "9:16" | "16:9";
export type VideoLanguage = "en" | "id";
export type VideoChannel = "b2b" | "id" | "en";

export const PARTNER_QR_CARD_PDF_PATH = "partners/bali-zero-b2b-qr-pocket-card-10x15cm.pdf";
export const PARTNER_QR_CARD_PDF_FALLBACK =
  "https://storage.googleapis.com/balizero-public-media/partners/bali-zero-b2b-qr-pocket-card-10x15cm.pdf";

export interface VideoChapter {
  name: string;
  startOffset: number;
  endOffset: number;
}

export interface VideoShortEntry {
  code: string;
  slug: string;
  deskRef: string;
  tag: string;
  title: string;
  headline: string;
  description: string;
  actionCue: string;
  durationSec: number;
  funnel: Funnel;
  serviceHref: string;
  serviceLabel: string;
  secondaryHref: string;
  secondaryLabel: string;
  whatsappGreeting: string;
  videoPath: string;
  posterPath: string;
  captionsPath: string;
  transcript: string[];
  aspectRatio?: VideoAspectRatio;
  inLanguage?: VideoLanguage;
  embedUrl?: string;
  citations?: string[];
  chapters?: VideoChapter[];
}

export interface ResolvedVideoShort extends Omit<VideoShortEntry, "embedUrl"> {
  aspectRatio: VideoAspectRatio;
  inLanguage: VideoLanguage;
  videoUrl: string | null;
  posterUrl: string | null;
  captionsUrl: string | null;
  embedUrl: string | null;
  citations: string[];
  chapters: VideoChapter[];
}

const ALLOWED_MEDIA_ORIGINS = new Set(["https://storage.googleapis.com"]);
const ALLOWED_EMBED_ORIGINS = new Set([
  "https://www.youtube-nocookie.com",
  "https://www.youtube.com",
]);
export const PARTNER_REF_PATTERN = /^[A-Za-z0-9_-]{2,32}$/;

/** Resolve a manifest media path against storage.googleapis.com or same-origin "/". */
export function resolveMediaUrl(
  relativePath: string,
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
): string | null {
  if (relativePath.startsWith("/static/") && !relativePath.includes("..")) return relativePath;
  const cleanRel = relativePath.replace(/^\/+/, "");
  if (!cleanRel || !cdnBase?.trim()) return null;
  const trimmed = cdnBase.trim().replace(/\/+$/, "");
  if (trimmed.startsWith("/") && !trimmed.startsWith("//") && !trimmed.startsWith("/\\")) {
    return `${trimmed}/${cleanRel}`;
  }
  try {
    const parsed = new URL(trimmed);
    return ALLOWED_MEDIA_ORIGINS.has(parsed.origin) ? `${trimmed}/${cleanRel}` : null;
  } catch {
    return null;
  }
}

export function resolveEmbedUrl(raw?: string | null): string | null {
  if (!raw?.trim()) return null;
  try {
    const parsed = new URL(raw.trim());
    if (!ALLOWED_EMBED_ORIGINS.has(parsed.origin) || !parsed.pathname.startsWith("/embed/")) {
      return null;
    }
    return parsed.toString();
  } catch {
    return null;
  }
}

export function sanitizePartnerRef(raw: string | string[] | null | undefined): string | null {
  const candidate = Array.isArray(raw) ? raw[0] : raw;
  if (typeof candidate !== "string") return null;
  const trimmed = candidate.trim();
  return PARTNER_REF_PATTERN.test(trimmed) ? trimmed.toUpperCase() : null;
}

export function appendPartnerRef(href: string, partnerRef: string | null): string {
  const cleanRef = sanitizePartnerRef(partnerRef);
  if (!cleanRef || !href.startsWith("/") || href.startsWith("//") || href.startsWith("/\\")) {
    return href;
  }
  const parsed = new URL(href, "https://balizero.com");
  parsed.searchParams.set("ref", cleanRef);
  return `${parsed.pathname}${parsed.search}${parsed.hash}`;
}

export function buildPartnerWhatsAppGreeting(greeting: string, partnerRef: string | null): string {
  const cleanRef = sanitizePartnerRef(partnerRef);
  return cleanRef ? `${greeting} [Partner Ref: ${cleanRef}]` : greeting;
}

export function getVideoShortChannel(
  entry: Pick<VideoShortEntry, "code" | "inLanguage">,
): VideoChannel {
  if (entry.code.startsWith("B2B-")) return "b2b";
  return (entry.inLanguage ?? "en") === "id" ? "id" : "en";
}

/** Build a clean, zero-PII WhatsApp share draft for partners to forward with their referral link. */
export function buildPartnerClientMessage(
  short: Pick<VideoShortEntry, "title" | "description" | "inLanguage">,
  generatedUrl: string,
): string {
  if ((short.inLanguage ?? "en") === "id") {
    return `Ringkasan regulasi singkat Bali Zero (${short.title}): ${short.description} Cek detail dan jadwal konsultasi di ${generatedUrl}`;
  }
  return `Quick 2026 Bali regulatory briefing from Bali Zero (${short.title}): ${short.description} Review the full note here before deciding next steps: ${generatedUrl}`;
}

export function formatTimestamp(seconds: number): string {
  const safe = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0;
  return `${Math.floor(safe / 60)}:${String(safe % 60).padStart(2, "0")}`;
}

export function buildVideoJsonLd(
  short: ResolvedVideoShort,
  origin = "https://balizero.com",
): Record<string, unknown> {
  const pageUrl = `${origin}/v/${short.slug}`;
  return {
    "@context": "https://schema.org",
    "@type": "VideoObject",
    name: short.title,
    description: short.description,
    duration: `PT${short.durationSec}S`,
    inLanguage: short.inLanguage,
    url: pageUrl,
    ...(short.videoUrl ? { contentUrl: short.videoUrl } : {}),
    ...(short.embedUrl ? { embedUrl: short.embedUrl } : {}),
    ...(short.posterUrl ? { thumbnailUrl: [short.posterUrl.startsWith("/") ? `${origin}${short.posterUrl}` : short.posterUrl] } : {}),
    transcript: short.transcript.join(" "),
    ...(short.chapters.length > 0
      ? {
          hasPart: short.chapters.map((chapter) => ({
            "@type": "Clip",
            name: chapter.name,
            startOffset: chapter.startOffset,
            endOffset: chapter.endOffset,
            url: `${pageUrl}?t=${chapter.startOffset}`,
          })),
        }
      : {}),
    publisher: { "@type": "Organization", name: "Bali Zero", url: origin },
  };
}

const ENTRIES = rawManifest as VideoShortEntry[];

function resolveEntry(
  entry: VideoShortEntry,
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
): ResolvedVideoShort {
  return {
    ...entry,
    aspectRatio: entry.aspectRatio ?? "9:16",
    inLanguage: entry.inLanguage ?? "en",
    videoUrl: resolveMediaUrl(entry.videoPath, cdnBase),
    posterUrl: resolveMediaUrl(entry.posterPath, cdnBase),
    captionsUrl: resolveMediaUrl(entry.captionsPath, cdnBase),
    embedUrl: resolveEmbedUrl(entry.embedUrl),
    citations: entry.citations ?? [],
    chapters: entry.chapters ?? [],
  };
}

export function getAllVideoShorts(cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE): ResolvedVideoShort[] {
  return ENTRIES.map((entry) => resolveEntry(entry, cdnBase));
}

export function getVideoShortBySlug(
  slug: string,
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
): ResolvedVideoShort | null {
  const entry = ENTRIES.find((item) => item.slug === slug);
  return entry ? resolveEntry(entry, cdnBase) : null;
}

export function getVideoShortsForService(
  serviceSlug: string,
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
): ResolvedVideoShort[] {
  const targetHref = `/services/${serviceSlug}`;
  return getAllVideoShorts(cdnBase).filter(
    (entry) =>
      entry.serviceHref === targetHref &&
      entry.inLanguage === "en" &&
      !entry.code.startsWith("B2B-"),
  );
}

export function getVideoShortsBySlugs(
  slugs: readonly string[],
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
): ResolvedVideoShort[] {
  const bySlug = new Map(getAllVideoShorts(cdnBase).map((entry) => [entry.slug, entry]));
  return slugs
    .map((slug) => bySlug.get(slug))
    .filter((entry): entry is ResolvedVideoShort => Boolean(entry));
}

export function getRelatedVideoShorts(
  current: Pick<ResolvedVideoShort, "slug" | "code" | "inLanguage" | "funnel">,
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
  limit = 8,
): ResolvedVideoShort[] {
  const channel = getVideoShortChannel(current);
  const sameChannel = getAllVideoShorts(cdnBase).filter(
    (entry) => entry.slug !== current.slug && getVideoShortChannel(entry) === channel,
  );
  const sameFunnel = sameChannel.filter((entry) => entry.funnel === current.funnel);
  const otherFunnels = sameChannel.filter((entry) => entry.funnel !== current.funnel);
  return [...sameFunnel, ...otherFunnels].slice(0, limit);
}
