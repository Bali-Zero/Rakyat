import { isAllowedPublicMediaUrl } from "@/lib/video-shorts";

export interface TeamTrailer {
  id: string;
  slug: string;
  title: string;
  description: string;
  videoUrl: string;
  posterUrl: string;
  durationSec: number;
  width: 1080;
  height: 1920;
  inLanguage: "id";
  uploadDate: string;
  tags: readonly string[];
}

export interface PublicTeamMemberSchemaInput {
  slug?: string;
  name: string;
  role: string;
  photo?: string;
  trailer?: TeamTrailer;
}

const CERTIFIED_TEAM_TRAILERS: readonly TeamTrailer[] = [
  {
    id: "TRL-ADIT-01",
    slug: "adit",
    title: "Adit — The Direktur (PT PMA & Licensing)",
    description:
      "20-second Indonesian introduction with Adit, Director at Bali Zero, overseeing PT PMA incorporation, risk-based OSS licensing, and corporate structuring in Bali.",
    videoUrl:
      "https://media.balizero.com/team/trailers/TRL-ADIT-01_the-direktur_Social_1080x1920.mp4",
    posterUrl:
      "https://media.balizero.com/team/trailers/covers/TRL-ADIT-01_cover_4x5.jpg",
    durationSec: 20,
    width: 1080,
    height: 1920,
    inLanguage: "id",
    uploadDate: "2026-12-14T22:00:00+08:00",
    tags: ["team", "id", "company-setup"],
  },
  {
    id: "TRL-ANGEL-01",
    slug: "angel",
    title: "Angel — Tax Protocol (Corporate & Individual Tax)",
    description:
      "21-second Indonesian introduction with Angel, Tax Supervisor at Bali Zero, leading Coretax reporting, monthly SPT compliance, and tax supervision in Bali.",
    videoUrl:
      "https://media.balizero.com/team/trailers/TRL-ANGEL-01_tax-protocol_Social_1080x1920.mp4",
    posterUrl:
      "https://media.balizero.com/team/trailers/covers/TRL-ANGEL-01_cover_4x5.jpg",
    durationSec: 21,
    width: 1080,
    height: 1920,
    inLanguage: "id",
    uploadDate: "2026-12-14T22:00:00+08:00",
    tags: ["team", "id", "tax-supervision"],
  },
  {
    id: "TRL-ARI-01",
    slug: "ari",
    title: "Ari — The Bridge (Tax & Setup)",
    description:
      "20-second Indonesian introduction with Ari, Tax Responsible at Bali Zero, connecting PT PMA company setup and tax compliance in Bali.",
    videoUrl:
      "https://media.balizero.com/team/trailers/TRL-ARI-01_the-bridge_Social_1080x1920.mp4",
    posterUrl:
      "https://media.balizero.com/team/trailers/covers/TRL-ARI-01_cover_4x5.jpg",
    durationSec: 21,
    width: 1080,
    height: 1920,
    inLanguage: "id",
    uploadDate: "2026-12-14T02:39:00+08:00",
    tags: ["team", "id", "tax-setup"],
  },
  {
    id: "TRL-ASYA-01",
    slug: "asya",
    title: "Asya Nadia — Keeper of the Vault (HR & Accounting)",
    description:
      "20-second Indonesian introduction with Asya Nadia, HR & Accounting at Bali Zero, keeping monthly books and team records in order.",
    videoUrl:
      "https://media.balizero.com/team/trailers/TRL-ASYA-01_keeper-of-the-vault_Social_1080x1920.mp4",
    posterUrl:
      "https://media.balizero.com/team/trailers/covers/TRL-ASYA-01_cover_4x5.jpg",
    durationSec: 20,
    width: 1080,
    height: 1920,
    inLanguage: "id",
    uploadDate: "2026-12-14T02:39:00+08:00",
    tags: ["team", "id", "accounting"],
  },
  {
    id: "TRL-CANDRA-01",
    slug: "candra",
    title: "Candra — Deadline 15 (Monthly Tax Compliance)",
    description:
      "20-second Indonesian introduction with Candra, Tax Consultant at Bali Zero, tracking monthly Indonesian corporate tax filing deadlines.",
    videoUrl:
      "https://media.balizero.com/team/trailers/TRL-CANDRA-01_deadline-15_Social_1080x1920.mp4",
    posterUrl:
      "https://media.balizero.com/team/trailers/covers/TRL-CANDRA-01_cover_4x5.jpg",
    durationSec: 21,
    width: 1080,
    height: 1920,
    inLanguage: "id",
    uploadDate: "2026-12-14T02:39:00+08:00",
    tags: ["team", "id", "tax"],
  },
  {
    id: "TRL-DAMAR-01",
    slug: "damar",
    title: "Damar — Speedrunner (Setup & Execution)",
    description:
      "21-second Indonesian introduction with Damar, Junior Consultant at Bali Zero, focused on responsive file preparation and execution.",
    videoUrl:
      "https://media.balizero.com/team/trailers/TRL-DAMAR-01_speedrunner_Social_1080x1920.mp4",
    posterUrl:
      "https://media.balizero.com/team/trailers/covers/TRL-DAMAR-01_cover_4x5.jpg",
    durationSec: 21,
    width: 1080,
    height: 1920,
    inLanguage: "id",
    uploadDate: "2026-12-14T02:39:00+08:00",
    tags: ["team", "id", "setup"],
  },
  {
    id: "TRL-DEWAYU-01",
    slug: "dewaayu",
    title: "Dewa Ayu — 183 Days (Tax Residency & Compliance)",
    description:
      "20-second Indonesian introduction with Dewa Ayu, Tax Consultant at Bali Zero, advising on Indonesia's 183-day tax residency rule and compliance.",
    videoUrl:
      "https://media.balizero.com/team/trailers/TRL-DEWAYU-01_183-days_Social_1080x1920.mp4",
    posterUrl:
      "https://media.balizero.com/team/trailers/covers/TRL-DEWAYU-01_cover_4x5.jpg",
    durationSec: 20,
    width: 1080,
    height: 1920,
    inLanguage: "id",
    uploadDate: "2026-12-14T02:39:00+08:00",
    tags: ["team", "id", "tax-residency"],
  },
  {
    id: "TRL-KADEK-01",
    slug: "kadek",
    title: "Kadek — Coretax Shield (Tax Compliance)",
    description:
      "21-second Indonesian introduction with Kadek, Tax Consultant at Bali Zero, guiding corporate and individual tax reporting under Coretax.",
    videoUrl:
      "https://media.balizero.com/team/trailers/TRL-KADEK-01_coretax-shield_Social_1080x1920.mp4",
    posterUrl:
      "https://media.balizero.com/team/trailers/covers/TRL-KADEK-01_cover_4x5.jpg",
    durationSec: 21,
    width: 1080,
    height: 1920,
    inLanguage: "id",
    uploadDate: "2026-12-14T02:39:00+08:00",
    tags: ["team", "id", "coretax"],
  },
  {
    id: "TRL-KRISNA-01",
    slug: "krisna",
    title: "Krisna — The Veteran (Visa & Company Setup)",
    description:
      "21-second Indonesian introduction with Krisna, Senior Consultant at Bali Zero, handling Indonesian visa, KITAS, and licensing files beyond NIB.",
    videoUrl:
      "https://media.balizero.com/team/trailers/TRL-KRISNA-01_the-veteran_Social_1080x1920.mp4",
    posterUrl:
      "https://media.balizero.com/team/trailers/covers/TRL-KRISNA-01_cover_4x5.jpg",
    durationSec: 21,
    width: 1080,
    height: 1920,
    inLanguage: "id",
    uploadDate: "2026-12-14T02:39:00+08:00",
    tags: ["team", "id", "immigration"],
  },
  {
    id: "TRL-SUBHI-01",
    slug: "subhi",
    title: "Subhi — The Decoder (Regulatory Intelligence & AI)",
    description:
      "20-second Indonesian introduction with Subhi at Bali Zero, translating Indonesian regulatory rules into clear operational guidance.",
    videoUrl:
      "https://media.balizero.com/team/trailers/TRL-SUBHI-01_the-decoder_Social_1080x1920.mp4",
    posterUrl:
      "https://media.balizero.com/team/trailers/covers/TRL-SUBHI-01_cover_4x5.jpg",
    durationSec: 20,
    width: 1080,
    height: 1920,
    inLanguage: "id",
    uploadDate: "2026-12-14T02:39:00+08:00",
    tags: ["team", "id", "regulatory"],
  },
  {
    id: "TRL-SURYA-01",
    slug: "surya",
    title: "Surya — Zero Green Zone (Zoning & Setup)",
    description:
      "20-second Indonesian introduction with Surya, Senior Consultant at Bali Zero, emphasizing land zoning checks before signing in Bali.",
    videoUrl:
      "https://media.balizero.com/team/trailers/TRL-SURYA-01_zero-green-zone_Social_1080x1920.mp4",
    posterUrl:
      "https://media.balizero.com/team/trailers/covers/TRL-SURYA-01_cover_4x5.jpg",
    durationSec: 20,
    width: 1080,
    height: 1920,
    inLanguage: "id",
    uploadDate: "2026-12-14T02:39:00+08:00",
    tags: ["team", "id", "property-zoning"],
  },
];

export function isValidTeamTrailer(trailer: TeamTrailer): boolean {
  if (!trailer.uploadDate?.trim()) return false;
  if (!Number.isFinite(trailer.durationSec) || trailer.durationSec < 1) {
    return false;
  }
  if (!isAllowedPublicMediaUrl(trailer.videoUrl)) return false;
  if (!isAllowedPublicMediaUrl(trailer.posterUrl)) return false;
  return true;
}

const TRAILER_BY_SLUG: ReadonlyMap<string, TeamTrailer> = new Map(
  CERTIFIED_TEAM_TRAILERS.filter(isValidTeamTrailer).map((trailer) => [
    trailer.slug,
    trailer,
  ]),
);

export function getTeamTrailerBySlug(slug: string): TeamTrailer | undefined {
  if (typeof slug !== "string") return undefined;
  const trailer = TRAILER_BY_SLUG.get(slug.trim().toLowerCase());
  return trailer && isValidTeamTrailer(trailer) ? trailer : undefined;
}

export function getAllTeamTrailers(): readonly TeamTrailer[] {
  return Array.from(TRAILER_BY_SLUG.values());
}

function sanitizePersonSlug(
  member: Pick<PublicTeamMemberSchemaInput, "slug" | "name">,
  usedSlugs: Set<string>,
): string {
  const source = member.slug?.trim() || member.name.trim();
  const base =
    source
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "member";
  let candidate = base;
  let counter = 2;
  while (usedSlugs.has(candidate)) {
    candidate = `${base}-${counter}`;
    counter += 1;
  }
  usedSlugs.add(candidate);
  return candidate;
}

/** Build an E-E-A-T JSON-LD @graph linking /team ProfilePage, BreadcrumbList, Persons, and certified VideoObjects. */
export function buildTeamPageJsonLd(
  members: readonly PublicTeamMemberSchemaInput[],
  origin = "https://balizero.com",
): Record<string, unknown> {
  const cleanOrigin = origin.replace(/\/+$/, "");
  const pageUrl = `${cleanOrigin}/team`;
  const webPageId = `${pageUrl}#webpage`;
  const orgRef = {
    "@type": "Organization",
    "@id": `${cleanOrigin}/#organization`,
    name: "Bali Zero",
    url: cleanOrigin,
  };
  const usedSlugs = new Set<string>();

  const personNodes: Array<Record<string, unknown>> = [];
  const videoNodes: Array<Record<string, unknown>> = [];

  for (const member of members) {
    const personSlug = sanitizePersonSlug(member, usedSlugs);
    const personId = `${pageUrl}#${personSlug}`;
    const validTrailer =
      member.trailer && isValidTeamTrailer(member.trailer)
        ? member.trailer
        : undefined;
    const trailerId = validTrailer ? `${pageUrl}#trailer-${validTrailer.slug}` : undefined;
    const photoUrl =
      member.photo &&
      isAllowedPublicMediaUrl(member.photo, { allowStaticPath: true })
        ? member.photo.startsWith("/")
          ? `${cleanOrigin}${member.photo}`
          : member.photo
        : undefined;

    personNodes.push({
      "@type": "Person",
      "@id": personId,
      name: member.name,
      jobTitle: member.role,
      worksFor: { "@id": `${cleanOrigin}/#organization` },
      ...(photoUrl ? { image: photoUrl } : {}),
      ...(trailerId ? { subjectOf: { "@id": trailerId } } : {}),
    });

    if (validTrailer && trailerId) {
      videoNodes.push({
        "@type": "VideoObject",
        "@id": trailerId,
        name: validTrailer.title,
        description: validTrailer.description,
        uploadDate: validTrailer.uploadDate,
        duration: `PT${Math.max(1, Math.round(validTrailer.durationSec))}S`,
        contentUrl: validTrailer.videoUrl,
        thumbnailUrl: [validTrailer.posterUrl],
        encodingFormat: "video/mp4",
        width: validTrailer.width,
        height: validTrailer.height,
        inLanguage: validTrailer.inLanguage,
        isAccessibleForFree: true,
        url: pageUrl,
        mainEntityOfPage: { "@id": webPageId },
        publisher: orgRef,
        about: { "@id": personId },
      });
    }
  }

  return {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "ProfilePage",
        "@id": webPageId,
        url: pageUrl,
        name: "Our Expert Team | Bali Zero",
        isPartOf: { "@id": `${cleanOrigin}/#website` },
        about: { "@id": `${cleanOrigin}/#organization` },
        mainEntity: {
          "@type": "ItemList",
          numberOfItems: personNodes.length,
          itemListElement: personNodes.map((person, index) => ({
            "@type": "ListItem",
            position: index + 1,
            item: { "@id": person["@id"] },
          })),
        },
      },
      {
        "@type": "BreadcrumbList",
        itemListElement: [
          {
            "@type": "ListItem",
            position: 1,
            name: "Home",
            item: cleanOrigin,
          },
          {
            "@type": "ListItem",
            position: 2,
            name: "Team",
            item: pageUrl,
          },
        ],
      },
      ...personNodes,
      ...videoNodes,
    ],
  };
}
