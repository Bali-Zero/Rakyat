import rawManifest from "@/data/video-manifest.json";
import type { Funnel } from "@/lib/whatsapp-utm";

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
}

export interface ResolvedVideoShort extends VideoShortEntry {
  videoUrl: string | null;
  posterUrl: string | null;
  captionsUrl: string | null;
}

const ALLOWED_MEDIA_ORIGINS = new Set(["https://storage.googleapis.com"]);

/**
 * Resolve a manifest-relative media path against an allowed HTTPS CDN base
 * (configured via NEXT_PUBLIC_SHORTS_CDN_BASE) or same-origin "/" path.
 * Returns null when no CDN base is configured so pages degrade cleanly to
 * the editorial briefing card and transcript instead of requesting a 404.
 */
export function resolveMediaUrl(
  relativePath: string,
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
): string | null {
  const cleanRel = relativePath.replace(/^\/+/, "");
  if (!cleanRel || !cdnBase?.trim()) return null;

  const trimmed = cdnBase.trim().replace(/\/+$/, "");
  if (
    trimmed.startsWith("/") &&
    !trimmed.startsWith("//") &&
    !trimmed.startsWith("/\\")
  ) {
    return `${trimmed}/${cleanRel}`;
  }

  try {
    const parsed = new URL(trimmed);
    if (!ALLOWED_MEDIA_ORIGINS.has(parsed.origin)) return null;
    return `${trimmed}/${cleanRel}`;
  } catch {
    return null;
  }
}

const ENTRIES = rawManifest as VideoShortEntry[];

export function getAllVideoShorts(
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
): ResolvedVideoShort[] {
  return ENTRIES.map((entry) => ({
    ...entry,
    videoUrl: resolveMediaUrl(entry.videoPath, cdnBase),
    posterUrl: resolveMediaUrl(entry.posterPath, cdnBase),
    captionsUrl: resolveMediaUrl(entry.captionsPath, cdnBase),
  }));
}

export function getVideoShortBySlug(
  slug: string,
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
): ResolvedVideoShort | null {
  const entry = ENTRIES.find((item) => item.slug === slug);
  if (!entry) return null;
  return {
    ...entry,
    videoUrl: resolveMediaUrl(entry.videoPath, cdnBase),
    posterUrl: resolveMediaUrl(entry.posterPath, cdnBase),
    captionsUrl: resolveMediaUrl(entry.captionsPath, cdnBase),
  };
}

export function getVideoShortsForService(
  serviceSlug: string,
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
): ResolvedVideoShort[] {
  const targetHref = `/services/${serviceSlug}`;
  return getAllVideoShorts(cdnBase).filter(
    (entry) => entry.serviceHref === targetHref,
  );
}

export function getVideoShortsBySlugs(
  slugs: readonly string[],
  cdnBase = process.env.NEXT_PUBLIC_SHORTS_CDN_BASE,
): ResolvedVideoShort[] {
  const bySlug = new Map(
    getAllVideoShorts(cdnBase).map((entry) => [entry.slug, entry]),
  );
  return slugs
    .map((slug) => bySlug.get(slug))
    .filter((entry): entry is ResolvedVideoShort => Boolean(entry));
}
