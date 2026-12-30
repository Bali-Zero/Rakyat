import rawManifest from "@/data/video-manifest.json";
import type { Funnel } from "@/lib/whatsapp-utm";

export type VideoAspectRatio = "9:16" | "16:9";
export type VideoLanguage = "en" | "id";
export type VideoChannel = "b2b" | "id" | "en";
export type VideoSeries = "visa-oracle" | "real-estate" | "villa-delulu" | "the-bali-firm";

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
  uploadDate?: string;
  series?: VideoSeries;
  seriesTitle?: string;
  episodeNumber?: number;
  episodeTotal?: number;
  socialLinks?: {
    youtube?: string;
    instagram?: string;
  };
  featuredOnService?: boolean;
  citations?: string[];
  chapters?: VideoChapter[];
}

export interface ResolvedVideoShort extends Omit<VideoShortEntry, "embedUrl" | "uploadDate" | "series" | "seriesTitle" | "episodeNumber" | "episodeTotal" | "featuredOnService" | "socialLinks"> {
  aspectRatio: VideoAspectRatio;
  inLanguage: VideoLanguage;
  videoUrl: string | null;
  posterUrl: string | null;
  captionsUrl: string | null;
  embedUrl: string | null;
  uploadDate: string | null;
  series: VideoSeries | null;
  seriesTitle: string | null;
  episodeNumber: number | null;
  episodeTotal: number | null;
  socialLinks: {
    youtube: string | null;
    instagram: string | null;
  };
  featuredOnService: boolean;
  citations: string[];
  chapters: VideoChapter[];
}

export interface SeriesNavigation {
  series: VideoSeries;
  seriesTitle: string;
  episodes: ResolvedVideoShort[];
  prev: ResolvedVideoShort | null;
  next: ResolvedVideoShort | null;
}

const ALLOWED_MEDIA_ORIGINS = new Set([
  "https://storage.googleapis.com",
  "https://media.balizero.com",
]);
const ALLOWED_EMBED_ORIGINS = new Set([
  "https://www.youtube-nocookie.com",
  "https://www.youtube.com",
]);
const ALLOWED_YOUTUBE_LINK_ORIGINS = new Set([
  "https://www.youtube.com",
  "https://youtu.be",
]);
const ALLOWED_INSTAGRAM_LINK_ORIGINS = new Set([
  "https://www.instagram.com",
]);
export const PARTNER_REF_PATTERN = /^[A-Za-z0-9_-]{2,32}$/;

function decodeSegmentStrict(segment: string): string | null {
  let current = segment;
  for (let i = 0; i < 4; i += 1) {
    if (/%(?![0-9a-fA-F]{2})/.test(current)) return null;
    let next: string;
    try {
      next = decodeURIComponent(current);
    } catch {
      return null;
    }
    if (/[\x00-\x1f\x7f]/.test(next)) return null;
    if (next === current) return current;
    current = next;
  }
  if (/%(?![0-9a-fA-F]{2})/.test(current)) return null;
  if (/%[0-9a-fA-F]{2}/.test(current)) {
    try {
      if (decodeURIComponent(current) !== current) return null;
    } catch {
      return null;
    }
  }
  return /[\x00-\x1f\x7f]/.test(current) ? null : current;
}

export function isSafePublicPath(rawPath: string): boolean {
  if (!rawPath || /[\x00-\x1f\x7f\s\\?#]/.test(rawPath)) return false;
  for (const segment of rawPath.split("/")) {
    if (!segment) continue;
    const decoded = decodeSegmentStrict(segment);
    if (decoded === null) return false;
    for (const part of decoded.split(/[\\/]/)) {
      const norm = part.normalize("NFKC").toLowerCase();
      if (
        norm === "." ||
        norm === ".." ||
        norm === "portal" ||
        norm.includes("r2.cloudflarestorage.com")
      ) {
        return false;
      }
    }
  }
  return true;
}

/** Validate a resolved media URL for public playback, JSON-LD, or Video Sitemap emission. */
export function isAllowedPublicMediaUrl(
  rawUrl: string | null | undefined,
  options: { allowStaticPath?: boolean; allowSameOriginPath?: boolean } = {},
): boolean {
  if (typeof rawUrl !== "string") return false;
  const trimmed = rawUrl.trim();
  if (!trimmed || /[\x00-\x1f\x7f\s\\?#]/.test(trimmed)) return false;
  if (trimmed.startsWith("//")) return false;

  if (trimmed.startsWith("/")) {
    if (options.allowSameOriginPath) {
      return trimmed.length > 1 && isSafePublicPath(trimmed);
    }
    if (options.allowStaticPath) {
      return (
        trimmed.startsWith("/static/") &&
        trimmed.length > "/static/".length &&
        isSafePublicPath(trimmed)
      );
    }
    return false;
  }

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return false;
  }

  if (parsed.protocol !== "https:") return false;
  if (parsed.username !== "" || parsed.password !== "") return false;
  if (parsed.port !== "") return false;
  if (parsed.search !== "" || parsed.hash !== "") return false;
  if (!ALLOWED_MEDIA_ORIGINS.has(parsed.origin)) return false;

  const rawPath = trimmed.slice(parsed.origin.length);
  if (!rawPath.startsWith("/") || rawPath.length <= 1) return false;
  if (!isSafePublicPath(rawPath) || !isSafePublicPath(parsed.pathname)) {
    return false;
  }
  return true;
}

/** Resolve a manifest media path against allowlisted CDN origins, full R2/GCS HTTPS URLs, or same-origin "/". */
export function resolveMediaUrl(
  relativePath: string,
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
): string | null {
  const trimmedPath = relativePath.trim();
  if (!trimmedPath || /[\x00-\x1f\x7f\s\\?#]/.test(trimmedPath)) return null;
  if (trimmedPath.startsWith("/static/")) {
    return isAllowedPublicMediaUrl(trimmedPath, { allowStaticPath: true })
      ? trimmedPath
      : null;
  }
  if (trimmedPath.startsWith("https://")) {
    if (!isAllowedPublicMediaUrl(trimmedPath)) return null;
    try {
      return new URL(trimmedPath).toString();
    } catch {
      return null;
    }
  }
  if (trimmedPath.includes("://") || trimmedPath.startsWith("//")) {
    return null;
  }
  const cleanRel = trimmedPath.replace(/^\/+/, "");
  if (!cleanRel || !isSafePublicPath(`/${cleanRel}`) || !cdnBase?.trim()) {
    return null;
  }
  const trimmedBase = cdnBase.trim().replace(/\/+$/, "");
  if (/[\x00-\x1f\x7f\s\\?#]/.test(trimmedBase)) return null;
  const joined = `${trimmedBase}/${cleanRel}`;
  if (trimmedBase.startsWith("/")) {
    return isAllowedPublicMediaUrl(joined, { allowSameOriginPath: true })
      ? joined
      : null;
  }
  if (!isAllowedPublicMediaUrl(joined)) return null;
  try {
    return new URL(joined).toString();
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

function resolveSocialLink(raw: string | undefined | null, allowed: Set<string>): string | null {
  if (!raw?.trim()) return null;
  try {
    const parsed = new URL(raw.trim());
    if (parsed.protocol !== "https:" || parsed.username !== "" || parsed.password !== "" || parsed.port !== "") {
      return null;
    }
    if (!allowed.has(parsed.origin) || parsed.pathname === "/") return null;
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
  const isWide = short.aspectRatio === "16:9";
  return {
    "@context": "https://schema.org",
    "@type": "VideoObject",
    name: short.title,
    description: short.description,
    duration: `PT${short.durationSec}S`,
    inLanguage: short.inLanguage,
    url: pageUrl,
    mainEntityOfPage: { "@type": "WebPage", "@id": pageUrl },
    isAccessibleForFree: true,
    width: isWide ? 1920 : 1080,
    height: isWide ? 1080 : 1920,
    ...(short.uploadDate ? { uploadDate: short.uploadDate } : {}),
    ...(short.videoUrl ? { contentUrl: short.videoUrl, encodingFormat: "video/mp4" } : {}),
    ...(short.embedUrl ? { embedUrl: short.embedUrl } : {}),
    ...(short.posterUrl
      ? { thumbnailUrl: [short.posterUrl.startsWith("/") ? `${origin}${short.posterUrl}` : short.posterUrl] }
      : {}),
    transcript: short.transcript.join(" "),
    ...(short.series && short.seriesTitle && short.episodeNumber !== null
      ? {
          partOfSeries: {
            "@type": "CreativeWorkSeries",
            name: short.seriesTitle,
            url: `${origin}/v#${short.series}`,
          },
          episodeNumber: short.episodeNumber,
        }
      : {}),
    ...(short.citations.length > 0 ? { citation: short.citations } : {}),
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
    publisher: {
      "@type": "Organization",
      "@id": `${origin}/#organization`,
      name: "Bali Zero",
      url: origin,
    },
  };
}

export function buildVideoBreadcrumbJsonLd(
  short: Pick<ResolvedVideoShort, "slug" | "title">,
  origin = "https://balizero.com",
): Record<string, unknown> {
  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: [
      {
        "@type": "ListItem",
        position: 1,
        name: "Home",
        item: origin,
      },
      {
        "@type": "ListItem",
        position: 2,
        name: "Video Briefings",
        item: `${origin}/v`,
      },
      {
        "@type": "ListItem",
        position: 3,
        name: short.title,
        item: `${origin}/v/${short.slug}`,
      },
    ],
  };
}

export function buildVideoHubJsonLd(
  shorts: readonly Pick<ResolvedVideoShort, "slug" | "title">[],
  origin = "https://balizero.com",
): Record<string, unknown> {
  const hubUrl = `${origin}/v`;
  return {
    "@context": "https://schema.org",
    "@type": "CollectionPage",
    "@id": hubUrl,
    url: hubUrl,
    name: "Bali Zero Regulatory Video Briefings",
    description:
      "Concise regulatory briefings on Indonesian visas, KITAS rules, PT PMA company setup, Coretax compliance, and Bali villa zoning.",
    publisher: {
      "@type": "Organization",
      "@id": `${origin}/#organization`,
      name: "Bali Zero",
      url: origin,
    },
    mainEntity: {
      "@type": "ItemList",
      numberOfItems: shorts.length,
      itemListElement: shorts.map((short, index) => ({
        "@type": "ListItem",
        position: index + 1,
        name: short.title,
        url: `${origin}/v/${short.slug}`,
      })),
    },
  };
}

function escapeXml(raw: string): string {
  return raw
    .replace(/[\x00-\x08\x0B\x0C\x0E-\x1F]/g, "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

function resolveAbsoluteUrl(url: string, origin: string): string {
  if (url.startsWith("/")) return `${origin.replace(/\/+$/, "")}${url}`;
  return url;
}

export interface VideoSitemapVideo {
  title: string;
  description: string;
  videoUrl: string | null;
  posterUrl: string | null;
  durationSec: number;
  uploadDate: string | null;
  tags?: readonly string[];
}

export interface VideoSitemapPage {
  pagePath: string;
  videos: readonly VideoSitemapVideo[];
}

function isValidSitemapPagePath(pagePath: string): boolean {
  if (typeof pagePath !== "string") return false;
  if (!pagePath.startsWith("/") || pagePath.startsWith("//")) return false;
  return isSafePublicPath(pagePath);
}

function isValidSitemapVideo(video: VideoSitemapVideo): boolean {
  if (!video.uploadDate?.trim()) return false;
  if (!Number.isFinite(video.durationSec) || video.durationSec <= 0) return false;
  if (!isAllowedPublicMediaUrl(video.videoUrl)) return false;
  if (!isAllowedPublicMediaUrl(video.posterUrl, { allowStaticPath: true })) {
    return false;
  }
  return true;
}

function renderVideoSitemapElement(
  video: VideoSitemapVideo,
  cleanOrigin: string,
): string {
  const thumbUrl = resolveAbsoluteUrl(video.posterUrl!, cleanOrigin);
  const title =
    video.title.length > 100 ? `${video.title.slice(0, 97)}...` : video.title;
  const description =
    video.description.length > 2048
      ? video.description.slice(0, 2048)
      : video.description;
  const duration = Math.max(1, Math.round(video.durationSec));
  const tags = (video.tags ?? []).slice(0, 3);

  return [
    "    <video:video>",
    `      <video:thumbnail_loc>${escapeXml(thumbUrl)}</video:thumbnail_loc>`,
    `      <video:title>${escapeXml(title)}</video:title>`,
    `      <video:description>${escapeXml(description)}</video:description>`,
    `      <video:content_loc>${escapeXml(video.videoUrl!)}</video:content_loc>`,
    `      <video:duration>${duration}</video:duration>`,
    `      <video:publication_date>${escapeXml(video.uploadDate!)}</video:publication_date>`,
    "      <video:family_friendly>yes</video:family_friendly>",
    "      <video:live>no</video:live>",
    ...tags.map((tag) => `      <video:tag>${escapeXml(tag)}</video:tag>`),
    "    </video:video>",
  ].join("\n");
}

/** Build a Google Video Sitemap XML feed containing only public HTTPS videos with poster & uploadDate. */
export function buildVideoSitemapXml(
  shorts: readonly ResolvedVideoShort[],
  origin = "https://balizero.com",
  extraPages: readonly VideoSitemapPage[] = [],
): string {
  const cleanOrigin = origin.replace(/\/+$/, "");

  const shortNodes = shorts
    .filter((short) =>
      isValidSitemapVideo({
        title: short.title,
        description: short.description,
        videoUrl: short.videoUrl,
        posterUrl: short.posterUrl,
        durationSec: short.durationSec,
        uploadDate: short.uploadDate,
      }),
    )
    .map((short) => {
      const pageUrl = `${cleanOrigin}/v/${short.slug}`;
      return [
        "  <url>",
        `    <loc>${escapeXml(pageUrl)}</loc>`,
        renderVideoSitemapElement(
          {
            title: short.title,
            description: short.description,
            videoUrl: short.videoUrl,
            posterUrl: short.posterUrl,
            durationSec: short.durationSec,
            uploadDate: short.uploadDate,
            tags: [short.funnel, short.inLanguage, short.series ?? "briefing"],
          },
          cleanOrigin,
        ),
        "  </url>",
      ].join("\n");
    });

  const extraNodes = extraPages.flatMap((page) => {
    if (!isValidSitemapPagePath(page.pagePath)) return [];
    const validVideos = page.videos.filter(isValidSitemapVideo);
    if (validVideos.length === 0) return [];
    const pageUrl = `${cleanOrigin}${page.pagePath}`;
    return [
      [
        "  <url>",
        `    <loc>${escapeXml(pageUrl)}</loc>`,
        ...validVideos.map((v) => renderVideoSitemapElement(v, cleanOrigin)),
        "  </url>",
      ].join("\n"),
    ];
  });

  const urlNodes = [...shortNodes, ...extraNodes].join("\n");

  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:video="http://www.google.com/schemas/sitemap-video/1.1">',
    urlNodes,
    "</urlset>",
    "",
  ].join("\n");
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
    uploadDate: entry.uploadDate?.trim() || null,
    series: entry.series ?? null,
    seriesTitle: entry.seriesTitle?.trim() || null,
    episodeNumber: typeof entry.episodeNumber === "number" ? entry.episodeNumber : null,
    episodeTotal: typeof entry.episodeTotal === "number" ? entry.episodeTotal : null,
    socialLinks: {
      youtube: resolveSocialLink(entry.socialLinks?.youtube, ALLOWED_YOUTUBE_LINK_ORIGINS),
      instagram: resolveSocialLink(entry.socialLinks?.instagram, ALLOWED_INSTAGRAM_LINK_ORIGINS),
    },
    featuredOnService: entry.featuredOnService ?? false,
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
      !entry.code.startsWith("B2B-") &&
      (!entry.series || entry.featuredOnService),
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

export function getSeriesNavigation(
  current: Pick<ResolvedVideoShort, "slug" | "series" | "seriesTitle" | "episodeNumber">,
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
): SeriesNavigation | null {
  if (!current.series || current.episodeNumber === null) return null;
  const episodes = getAllVideoShorts(cdnBase)
    .filter((entry) => entry.series === current.series && entry.episodeNumber !== null)
    .sort((a, b) => (a.episodeNumber ?? 0) - (b.episodeNumber ?? 0));
  if (episodes.length === 0) return null;
  const idx = episodes.findIndex((entry) => entry.slug === current.slug);
  if (idx === -1) return null;
  const title = current.seriesTitle ?? episodes[0].seriesTitle ?? current.series;
  return {
    series: current.series,
    seriesTitle: title,
    episodes,
    prev: idx > 0 ? episodes[idx - 1] : null,
    next: idx < episodes.length - 1 ? episodes[idx + 1] : null,
  };
}

export function getRelatedVideoShorts(
  current: Pick<ResolvedVideoShort, "slug" | "code" | "inLanguage" | "funnel"> & {
    series?: VideoSeries | null;
  },
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
  limit = 8,
): ResolvedVideoShort[] {
  const channel = getVideoShortChannel(current);
  const sameChannel = getAllVideoShorts(cdnBase).filter(
    (entry) => entry.slug !== current.slug && getVideoShortChannel(entry) === channel,
  );
  const sameSeries = current.series
    ? sameChannel
        .filter((entry) => entry.series === current.series)
        .sort((a, b) => (a.episodeNumber ?? 0) - (b.episodeNumber ?? 0))
    : [];
  const sameSeriesSlugs = new Set(sameSeries.map((entry) => entry.slug));
  const sameFunnel = sameChannel.filter(
    (entry) => entry.funnel === current.funnel && !sameSeriesSlugs.has(entry.slug),
  );
  const otherFunnels = sameChannel.filter(
    (entry) => entry.funnel !== current.funnel && !sameSeriesSlugs.has(entry.slug),
  );
  return [...sameSeries, ...sameFunnel, ...otherFunnels].slice(0, limit);
}
