import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { getAllCodes, getBaliCensus, getSections } from "@/lib/kbli-data";
import { baliBlockedHint } from "@/lib/kbli-bali-block";
import { KBLISearch } from "@/components/kbli/KBLISearch";
import { KBLISectorBrowser } from "@/components/kbli/KBLISectorBrowser";
import { ZantaraChat } from "@/components/kbli/ZantaraChat";
import { KBLIPersonaDoors } from "@/components/kbli/KBLIPersonaDoors";
import { KBLIBreadcrumbJsonLd } from "@/components/kbli/KBLIStructuredData";
import { FunnelFrame } from "@balizero/core";
import { GOOGLE_RATING, GOOGLE_REVIEW_COUNT } from "@/lib/trust-figures";

export const metadata: Metadata = {
  title: "KBLI 2025 Navigator — Indonesia Business Classification Guide",
  description:
    "Navigate Indonesia's 1,559 KBLI 2025 business codes. PMA investment rules, licensing requirements, and 2020→2025 transition mapping. Powered by Zantara AI.",
  openGraph: {
    title: "KBLI 2025 Navigator — Zantara by Bali Zero",
    description:
      "The definitive guide to Indonesia's KBLI 2025 business classification. 1,559 codes, PMA rules, and AI-powered analysis.",
    type: "website",
    url: "https://balizero.com/kbli",
    siteName: "Bali Zero",
    images: [
      {
        url: "/static/og-image.jpg",
        width: 1024,
        height: 1024,
        alt: "KBLI 2025 Navigator — Indonesia Business Classification Guide | Bali Zero",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    site: "@balizero",
    creator: "@balizero",
    title: "KBLI 2025 Navigator — Zantara by Bali Zero",
    description:
      "Navigate Indonesia's 1,559 KBLI 2025 business codes. PMA investment rules, licensing requirements, and 2020→2025 transition mapping.",
  },
  alternates: {
    canonical: "https://balizero.com/kbli",
  },
};

export default async function KBLIHomePage({
  searchParams,
}: {
  searchParams: Promise<{ q?: string }>;
}) {
  const { q } = await searchParams;
  const initialQuery = q ? decodeURIComponent(q) : "";
  const sections = getSections().filter((s) => s.codeCount > 0);
  const allCodes = getAllCodes();
  const codeCount = allCodes.length.toLocaleString("en-US");
  // Added 2026-09-16 (W-J B1 disclose): the trust-bar stat now reads the
  // canonical Bali status census (`getBaliCensus()`), not the served subset
  // (`allCodes` withholds `baliL4` on most unlocated records) — the served
  // subset alone used to understate the true population ("~1%"/14 of 1559
  // vs. the working census of 135, already published on the honest-map
  // article at /business/the-honest-map-blocked-bali-codes).
  const baliCensus = getBaliCensus();
  const baliBlockedPct = Math.round(
    (baliCensus.filter((c) => c.blocked).length / baliCensus.length) * 100,
  );

  return (
    <FunnelFrame
      funnel="kbli"
      sessionId="SSR"
      trust={{
        rating: GOOGLE_RATING,
        reviewCount: GOOGLE_REVIEW_COUNT,
      }}
    >
      <KBLIBreadcrumbJsonLd
        items={[
          { name: "Home", url: "https://balizero.com" },
          { name: "KBLI Navigator", url: "https://balizero.com/kbli" },
        ]}
      />
      <div data-presentation="r19" className="space-y-16">
        {/* ── HERO ── */}
        <div className="relative -mx-4 overflow-hidden rounded-3xl sm:-mx-6 lg:-mx-8 bg-[var(--kbli-ink)]">
          {/* Balinese ornamental pattern */}
          <div
            className="hidden lg:block absolute inset-0 opacity-[0.02]"
            style={{
              backgroundImage: `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='200' height='200'%3E%3Crect width='200' height='200' fill='none'/%3E%3Crect x='0' y='0' width='200' height='200' fill='none' stroke='var(--kbli-bg-surface)' stroke-width='0.5'/%3E%3Ccircle cx='100' cy='100' r='50' fill='none' stroke='var(--kbli-bg-surface)' stroke-width='0.5'/%3E%3Ccircle cx='100' cy='100' r='30' fill='none' stroke='var(--kbli-bg-surface)' stroke-width='0.5'/%3E%3Ccircle cx='100' cy='100' r='8' fill='none' stroke='var(--kbli-bg-surface)' stroke-width='0.5'/%3E%3Ccircle cx='100' cy='100' r='2' fill='var(--kbli-bg-surface)'/%3E%3Cpath d='M100,50 Q120,70 100,90 Q80,70 100,50Z' fill='none' stroke='var(--kbli-bg-surface)' stroke-width='0.5'/%3E%3Cpath d='M100,150 Q120,130 100,110 Q80,130 100,150Z' fill='none' stroke='var(--kbli-bg-surface)' stroke-width='0.5'/%3E%3Cpath d='M50,100 Q70,120 90,100 Q70,80 50,100Z' fill='none' stroke='var(--kbli-bg-surface)' stroke-width='0.5'/%3E%3Cpath d='M150,100 Q130,120 110,100 Q130,80 150,100Z' fill='none' stroke='var(--kbli-bg-surface)' stroke-width='0.5'/%3E%3C/svg%3E")`,
              backgroundSize: "200px 200px",
            }}
          />
          {/* Vignette */}
          <div
            className="absolute inset-0 opacity-[0.02]"
            style={{
              background:
                "radial-gradient(ellipse 80% 70% at 50% 50%, transparent 30%, color-mix(in srgb, var(--kbli-ink) 90%, transparent) 100%)",
            }}
          />
          {/* Ambient orbs — subtle red and white for Indonesian flag feel */}
          <div
            className="hidden lg:block absolute top-[-15%] left-[10%] w-[500px] h-[500px] rounded-full opacity-[0.02] blur-[120px]"
            style={{
              background: "radial-gradient(circle, #D01033, transparent)",
            }}
          />
          <div
            className="hidden lg:block absolute top-[-10%] right-[15%] w-[400px] h-[400px] rounded-full opacity-[0.02] blur-[100px]"
            style={{
              background: "radial-gradient(circle, #ffffff, transparent)",
            }}
          />
          <div
            className="hidden lg:block absolute bottom-[-15%] right-[-5%] w-[350px] h-[350px] rounded-full opacity-[0.02] blur-[100px]"
            style={{
              background: "radial-gradient(circle, #D01033, transparent)",
            }}
          />

          <div className="relative z-10 flex flex-col lg:flex-row items-center lg:items-start justify-between gap-8 px-5 py-10 sm:px-12 sm:py-20 lg:px-16 lg:py-24">
            {/* Left column */}
            <div className="flex flex-col items-center lg:items-start text-center lg:text-left max-w-xl">
              {/* Bali Zero branding */}
              <div className="flex items-center gap-3 mb-8">
                <Image
                  src="/assets/logo/balizero-logo-clean.png"
                  alt="Bali Zero"
                  width={48}
                  height={48}
                  className="rounded-full"
                />
                <div className="text-[13px] font-semibold text-[var(--accent-whatsapp-ink)] leading-tight tracking-wide">
                  <span className="block">We don&apos;t sell services.</span>
                  <span className="block text-[var(--accent-whatsapp-ink)]">
                    We offer intelligence.
                  </span>
                </div>
              </div>

              {/* Main title — KBLI 2025 on one line, Montserrat, Indonesian flag effect */}
              <h1 className="text-5xl sm:text-6xl lg:text-7xl font-extrabold tracking-tight leading-none kbli-flag-title">
                KBLI 2025
              </h1>

              {/* Subtitle */}
              <p className="mt-5 text-xl sm:text-2xl text-[var(--accent-whatsapp-ink)] font-light tracking-tight">
                Your{" "}
                <em className="text-[var(--accent-whatsapp-ink)] font-medium not-italic">
                  Indonesian
                </em>{" "}
                Business Codes
              </p>

              {/* Inline stats */}
              <p className="mt-3 text-sm text-[var(--accent-whatsapp-ink)] tracking-wide">
                {codeCount} codes&ensp;&middot;&ensp;22
                sectors&ensp;&middot;&ensp;PMA rules
              </p>

              {/* CTA — glassmorphism button */}
              <Link
                href="#search"
                className="mt-8 inline-flex items-center gap-2 rounded-xl bg-[var(--kbli-bg-surface)] backdrop-blur-md border border-[color:var(--border-strong)] px-7 py-3.5 text-sm font-bold text-white transition-all duration-300 hover:bg-[#D01033]/90 hover:border-accent-sand active:scale-[0.98]"
              >
                Explore All KBLI Sectors &rarr;
              </Link>
            </div>

            {/* Right column — 3D tilted tablet with video (lg+ only) */}
            <div className="hidden lg:flex flex-shrink-0 items-center justify-center flex-1 max-w-[580px] relative">
              {/* Glow behind tablet */}
              <div
                className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[320px] h-[320px] blur-[80px] pointer-events-none"
                style={{
                  background: "none",
                }}
              />
              <div
                className="relative z-10 transition-transform duration-[400ms]"
                style={{
                  transform:
                    "perspective(1000px) rotateY(-12deg) rotateX(4deg) rotate(-3deg)",
                  transformStyle: "preserve-3d",
                  filter:
                    "drop-shadow(0 40px 60px rgba(0,0,0,0.6)) drop-shadow(0 0 30px rgba(208,16,51,0.08))",
                }}
              >
                {/* Tablet frame — glassmorphism */}
                <div
                  className="rounded-[36px] border border-[var(--border)] bg-[var(--kbli-bg-surface)] backdrop-blur-xl p-[18px] "
                  style={{ width: 442 }}
                >
                  {/* Camera */}
                  <div className="flex justify-center py-1.5 pb-2.5">
                    <div className="w-2 h-2 rounded-full bg-[var(--kbli-bg-surface)]" />
                  </div>
                  {/* Screen — an editorial still, deliberately NOT a UI mock-up
                      and NOT a video. What stood here was a <video> whose src
                      was /videos/kbli-demo.mp4, a path that never existed in
                      public/ (the real dir is public/video/, singular), so
                      production served a broken player with visible controls.
                      The asset is encoded at exactly 812x572 — the 406x286
                      screen at 2x — so the browser is never left to guess a
                      crop. No `priority`: the parent column is `hidden lg:flex`,
                      so on phones this never enters the viewport and the default
                      lazy loading keeps its ~109KB off a surface that cannot
                      display it. */}
                  <div
                    className="rounded-[18px] bg-slate-50 overflow-hidden"
                    style={{ height: 286 }}
                  >
                    <Image
                      src="/images/kbli-navigator-hero.jpg"
                      alt="Aerial view of Bali rice terraces and commercial workshops illustrating KBLI land zoning"
                      width={812}
                      height={572}
                      className="w-full h-full object-cover"
                    />
                  </div>
                  {/* Home bar */}
                  <div className="flex justify-center pt-2.5 pb-1.5">
                    <div className="w-[60px] h-1 rounded-sm bg-[var(--kbli-bg-surface)]" />
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <KBLIPersonaDoors />

        {/* ── TRUST BAR ── */}
        <div className="flex flex-wrap items-center justify-center gap-4 sm:gap-6 mt-8">
          {[
            { num: codeCount, label: "KBLI Codes" },
            { num: "22", label: "Industry Sectors" },
            {
              num: `~${baliBlockedPct}%`,
              label: "Blocked in Bali",
              hint: baliBlockedHint(allCodes, baliCensus),
            },
            { num: "AI", label: "Powered by Zantara" },
          ].map((t) => (
            <div
              key={t.label}
              title={"hint" in t ? t.hint : undefined}
              className="text-center px-6 py-4 rounded-2xl bg-[var(--kbli-bg-surface)] backdrop-blur-xl border border-[var(--border)] transition-all duration-300 hover:bg-white/[0.05] hover:border-white/[0.1] "
            >
              <div className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
                {t.num}
              </div>
              <div className="mt-1 text-[10px] font-bold uppercase tracking-[0.12em] text-zinc-400">
                {t.label}
              </div>
            </div>
          ))}
        </div>

        {/* ── SEARCH ── */}
        <div
          id="search"
          className="sticky top-14 z-40 -mx-4 px-4 py-4 backdrop-blur-2xl bg-[var(--background)] border border-[var(--border)] sm:-mx-6 sm:px-6 lg:-mx-8 lg:px-8 rounded-3xl mb-8"
        >
          <KBLISearch
            autoFocus
            initialQuery={initialQuery}
            quickFilters={[
              "Restaurant",
              "Tech",
              "Real Estate",
              "Retail",
              "Manufacturing",
            ]}
          />
        </div>

        {/* ── SECTORS ── */}
        <section>
          <h2 className="mb-4 text-xl font-semibold text-[var(--foreground)]">
            Browse by Sector
          </h2>
          <KBLISectorBrowser sections={sections} />
        </section>

        {/* ── ZANTARA AI ── */}
        <section>
          <ZantaraChat
            opener="I'm Zantara, your KBLI expert. Ask me anything about Indonesian business codes — which ones you need, PMA rules, what changed in 2025, or how to set up in Bali."
            suggestions={[
              "What KBLI do I need for a restaurant in Bali?",
              "Can foreigners own a villa rental business?",
              "What changed from KBLI 2020 to 2025?",
              "What's the difference between 55101 and 55203?",
            ]}
          />
        </section>

        {/* ── DECODER, FOREIGN OWNERSHIP INDEX & BUILDER LINKS ── */}
        <nav
          aria-label="KBLI tools and company setup"
          className="space-y-2 mt-4"
        >
          <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
            Comparing PT PMA foreign ownership caps and Bali zoning posture across
            all {codeCount} codes?{" "}
            <Link
              href="/kbli/foreign-ownership-index"
              className="underline underline-offset-2"
              style={{ color: "var(--text-primary)" }}
            >
              Open KBLI 2025 Foreign Ownership Index →
            </Link>
          </p>

          <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
            Not sure which code fits your business?{" "}
            <Link
              href="/kbli/decoder"
              className="underline underline-offset-2"
              style={{ color: "var(--text-primary)" }}
            >
              Try KBLI Decoder →
            </Link>
          </p>

          <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
            Setting up a PT PMA?{" "}
            <Link
              href="/kbli/builder"
              className="underline underline-offset-2"
              style={{ color: "var(--text-primary)" }}
            >
              Try KBLI Builder →
            </Link>{" "}
            or review our{" "}
            <Link
              href="/services/company"
              className="underline underline-offset-2"
              style={{ color: "var(--text-primary)" }}
            >
              PT PMA Company Setup Service →
            </Link>
          </p>
        </nav>
      </div>
    </FunnelFrame>
  );
}
