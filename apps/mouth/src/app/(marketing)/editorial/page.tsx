import type { Metadata } from "next";
import Link from "next/link";
import { R19HomeProvider } from "@/components/r19/R19Presentation";
import { R19_VARS } from "@/components/r19/presentation";
import { SiteHeader } from "@/components/r19/home/Entry";
import { Footer } from "@/components/r19/home/Footer";
import { ZantaraFAB } from "@/components/site/ZantaraFAB";
import {
  formatEditorialAlt,
  formatEditorialDate,
  getLatestDailyEditorial,
  getMoodTheme,
} from "@/lib/editorial/daily";
import {
  getEditorialArchive,
  sourceArticleExists,
} from "@/lib/editorial/archive.server";
import "@/components/r19/home/home.css";

export const revalidate = 60;

export function generateMetadata(): Metadata {
  const latest = getLatestDailyEditorial();
  return {
    title: `${latest.title} | Bali Zero Daily Editorial`,
    description: latest.deck,
    alternates: {
      canonical: "https://balizero.com/editorial",
    },
    openGraph: {
      title: latest.title,
      description: latest.deck,
      url: "https://balizero.com/editorial",
      images: [
        {
          url: `https://balizero.com${latest.cover.src}`,
          width: 1200,
          height: 630,
          alt: formatEditorialAlt(latest.cover.alt),
        },
      ],
    },
  };
}

export default function DailyEditorialPage() {
  const latest = getLatestDailyEditorial();
  const archive = getEditorialArchive();
  const mood = getMoodTheme(latest.mood);

  return (
    <R19HomeProvider>
      <div
        id="top"
        data-presentation="r19"
        style={
          {
            ...R19_VARS,
            "--font-sans": '"R19 Home Manrope", Arial, sans-serif',
            "--font-serif": '"R19 Home Fraunces", Georgia, serif',
          } as React.CSSProperties
        }
      >
        <div data-r19-home>
          <SiteHeader />
          <main id="main-content" tabIndex={-1}>
            <article
              className="wrap"
              style={{ maxWidth: 940, padding: "48px 0 80px" }}
            >
              <div
                style={{
                  borderTop: `3px solid ${mood.accentLight}`,
                  paddingTop: 20,
                  marginBottom: 24,
                }}
              >
                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "center",
                    gap: 12,
                    marginBottom: 14,
                    fontSize: 12,
                  }}
                >
                  <span
                    className="eyebrow"
                    style={{ color: mood.accentLight, fontWeight: 700 }}
                  >
                    {latest.eyebrow}
                  </span>
                  <span
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 6,
                      padding: "3px 10px",
                      borderRadius: 999,
                      fontSize: 11,
                      fontWeight: 700,
                      textTransform: "uppercase",
                      letterSpacing: "0.08em",
                      background: mood.badgeBgLight,
                      color: mood.badgeInkLight,
                      border: `1px solid ${mood.borderLight}`,
                    }}
                  >
                    {latest.mood_label || mood.label}
                  </span>
                  <span style={{ color: "#435464" }}>
                    {formatEditorialDate(latest.date)} ·{" "}
                    {latest.reading_time_min} min read · {latest.byline}
                  </span>
                </div>

                <h1
                  style={{
                    fontFamily: "var(--font-serif)",
                    fontSize: "clamp(32px, 4vw, 52px)",
                    lineHeight: 1.08,
                    letterSpacing: "-0.025em",
                    marginBottom: 16,
                    color: "#1D2C3B",
                  }}
                >
                  {latest.title}
                </h1>
                <p
                  style={{
                    fontSize: 19,
                    lineHeight: 1.5,
                    color: "#435464",
                    maxWidth: "66ch",
                  }}
                >
                  {latest.deck}
                </p>
              </div>

              <figure style={{ margin: "0 0 32px" }}>
                <img
                  src={latest.cover.src}
                  alt={formatEditorialAlt(latest.cover.alt)}
                  width={1200}
                  height={630}
                  style={{
                    width: "100%",
                    height: "auto",
                    aspectRatio: "1200 / 630",
                    objectFit: "cover",
                    border: `1px solid ${mood.borderLight}`,
                  }}
                />
                <figcaption
                  style={{
                    marginTop: 10,
                    fontSize: 13,
                    lineHeight: 1.45,
                    color: "#435464",
                  }}
                >
                  {latest.cover.caption} · {latest.cover.credit}
                </figcaption>
              </figure>

              <div
                style={{
                  display: "grid",
                  gap: 20,
                  fontSize: 17,
                  lineHeight: 1.72,
                  color: "#1D2C3B",
                  maxWidth: "68ch",
                }}
              >
                {latest.paragraphs.map((paragraph, index) => (
                  <p key={index} style={{ color: "#1D2C3B", margin: 0 }}>
                    {paragraph}
                  </p>
                ))}
              </div>

              <section
                aria-label="Actionable takeaways"
                style={{
                  marginTop: 36,
                  padding: 24,
                  background: mood.surfaceTintLight,
                  border: `1px solid ${mood.borderLight}`,
                  borderLeft: `4px solid ${mood.accentLight}`,
                }}
              >
                <h2
                  style={{
                    fontFamily: "var(--font-serif)",
                    fontSize: 24,
                    marginBottom: 14,
                    color: "#1D2C3B",
                  }}
                >
                  What to act on today
                </h2>
                <ul
                  style={{
                    margin: 0,
                    paddingLeft: 18,
                    display: "grid",
                    gap: 10,
                    fontSize: 15,
                    lineHeight: 1.55,
                    color: "#1D2C3B",
                  }}
                >
                  {latest.takeaways.map((item) => (
                    <li key={item.label}>
                      <strong style={{ color: mood.accentLight }}>
                        {item.label}:
                      </strong>{" "}
                      {item.detail}
                    </li>
                  ))}
                </ul>
              </section>

              <section
                aria-label="Verified primary coverage"
                style={{
                  marginTop: 36,
                  paddingTop: 22,
                  borderTop: "1px solid #DAD8D1",
                }}
              >
                <h2
                  style={{
                    fontFamily: "var(--font-serif)",
                    fontSize: 22,
                    marginBottom: 12,
                    color: "#1D2C3B",
                  }}
                >
                  Today&apos;s underlying reporting
                </h2>
                <ul
                  style={{
                    margin: 0,
                    padding: 0,
                    listStyle: "none",
                    display: "grid",
                    gap: 10,
                  }}
                >
                  {latest.sources.map((src) => {
                    const live = sourceArticleExists(src.category, src.slug);
                    return (
                      <li
                        key={src.slug}
                        style={{
                          padding: "10px 0",
                          borderBottom: "1px solid #DAD8D1",
                        }}
                      >
                        {live ? (
                          <Link
                            href={src.url}
                            style={{
                              fontSize: 15,
                              fontWeight: 600,
                              color: "#1D2C3B",
                            }}
                          >
                            {src.title} →
                          </Link>
                        ) : (
                          <div
                            style={{
                              display: "flex",
                              flexWrap: "wrap",
                              alignItems: "center",
                              gap: 10,
                            }}
                          >
                            <span
                              style={{
                                fontSize: 15,
                                fontWeight: 600,
                                color: "#1D2C3B",
                              }}
                            >
                              {src.title}
                            </span>
                            <Link
                              href="/news"
                              style={{
                                fontSize: 12,
                                fontWeight: 600,
                                color: "#435464",
                              }}
                            >
                              Queued for Journal · Browse latest →
                            </Link>
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </section>

              {archive.length > 1 && (
                <section
                  aria-label="Editorial archive"
                  style={{
                    marginTop: 36,
                    paddingTop: 22,
                    borderTop: "1px solid #DAD8D1",
                  }}
                >
                  <h2
                    style={{
                      fontFamily: "var(--font-serif)",
                      fontSize: 22,
                      marginBottom: 12,
                      color: "#1D2C3B",
                    }}
                  >
                    Recent editions
                  </h2>
                  <ul
                    style={{
                      margin: 0,
                      padding: 0,
                      listStyle: "none",
                      display: "grid",
                      gap: 8,
                    }}
                  >
                    {archive.map((ed) => (
                      <li
                        key={ed.date}
                        style={{ fontSize: 14, color: "#435464" }}
                      >
                        <strong style={{ color: "#1D2C3B" }}>{ed.date}</strong>{" "}
                        · {ed.mood_label} — {ed.title}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </article>
          </main>
          <Footer />
        </div>
        <ZantaraFAB />
      </div>
    </R19HomeProvider>
  );
}
