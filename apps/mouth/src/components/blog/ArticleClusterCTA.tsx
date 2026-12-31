"use client";

import Link from "next/link";
import {
  findClusterBySlug,
  getCluster,
  type ArticleRef,
} from "@/data/clusters";
import { normalizeCategory } from "@/lib/blog/categories";

interface ArticleClusterCTAProps {
  /** Slug of the currently rendered article (pillar or spoke). */
  slug?: string;
  /** Optional explicit cluster ID (e.g. "c6-vat-ppn") used by MDX callers without slug. */
  cluster?: string;
}

/** Deterministic FNV-1a 32-bit hash for hydration-safe spoke selection. */
function hashString(input: string): number {
  let hash = 0x811c9dc5;
  for (let i = 0; i < input.length; i++) {
    hash ^= input.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return hash >>> 0;
}

/**
 * Picks up to `count` deterministic sibling spokes for `currentSlug`,
 * excluding `currentSlug` itself so SSR and client hydration always match.
 */
function selectDeterministicSpokes(
  spokes: readonly ArticleRef[],
  currentSlug: string,
  count: number,
): ArticleRef[] {
  const candidates = spokes.filter((s) => s.slug !== currentSlug);
  if (candidates.length <= count) return candidates;
  return [...candidates]
    .sort((a, b) => {
      const ha = hashString(`${currentSlug}:${a.slug}`);
      const hb = hashString(`${currentSlug}:${b.slug}`);
      return ha !== hb ? ha - hb : a.slug.localeCompare(b.slug);
    })
    .slice(0, count);
}

function canonicalArticleHref(ref: ArticleRef): string {
  return `/${normalizeCategory(ref.category)}/${ref.slug}`;
}

/** Maximum number of spoke links shown below the pillar. */
const MAX_SPOKES = 3;

export function ArticleClusterCTA({
  slug,
  cluster: clusterId,
}: ArticleClusterCTAProps) {
  const cluster =
    (slug ? findClusterBySlug(slug) : undefined) ??
    (clusterId ? getCluster(clusterId) : undefined);

  // Return nothing when neither slug nor cluster resolves to a known cluster
  if (!cluster) return null;

  const displayedSpokes = selectDeterministicSpokes(
    cluster.spokes,
    slug ?? cluster.id,
    MAX_SPOKES,
  );

  const pillar = cluster.pillar;
  const pillarHref = canonicalArticleHref(pillar);

  return (
    <div className="my-8 rounded-xl border border-white/10 bg-white/5 p-6">
      {/* Section label */}
      <p className="mb-4 text-xs font-semibold uppercase tracking-widest text-white/40">
        More in this series — {cluster.title}
      </p>

      {/* Pillar article link */}
      <div className="mb-4 flex items-start gap-2">
        <span className="mt-0.5 shrink-0 rounded bg-[#d4845a]/20 px-2 py-0.5 text-[10px] font-bold uppercase text-[#d4845a]">
          Pillar
        </span>
        <Link
          href={pillarHref}
          className="text-base font-semibold text-white transition-colors hover:text-[#d4845a]"
        >
          {pillar.title}
        </Link>
      </div>

      {/* Divider */}
      <hr className="mb-4 border-white/10" />

      {/* Spoke article links */}
      <ul>
        {displayedSpokes.map((spoke) => {
          const spokeHref = canonicalArticleHref(spoke);
          return (
            <li
              key={spoke.slug}
              className="border-b border-white/5 py-2 last:border-0"
            >
              <Link
                href={spokeHref}
                className="group flex items-center justify-between"
              >
                <span className="text-sm text-white/70 transition-colors group-hover:text-white">
                  {spoke.title}
                </span>
                <span className="text-white/30 transition-colors group-hover:text-[#d4845a]">
                  →
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
