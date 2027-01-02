import type { Metadata } from "next";

export const metadata: Metadata = {
  alternates: {
    canonical: "https://balizero.com/cookies",
  },
  title: "Cookie Policy",
  robots: { index: false, follow: false },
};

export default function CookiePage() {
  return (
    <div
      className="max-w-3xl mx-auto px-6 md:px-10"
      style={{
        padding:
          "clamp(56px, 7vw, 96px) clamp(24px, 4vw, 40px) clamp(48px, 6vw, 80px)",
        fontVariantLigatures: "none",
      }}
    >
      <div
        className="text-[11px] font-semibold uppercase tracking-[0.28em] mb-4"
        style={{ color: "var(--text-tertiary)" }}
      >
        Legal · Last updated January 2027
      </div>

      <h1
        className="font-extrabold tracking-tight mb-10"
        style={{
          fontSize: "clamp(30px, 4.5vw, 52px)",
          lineHeight: 1.08,
          color: "var(--text-primary)",
        }}
      >
        Cookie Policy
      </h1>

      <div style={{ color: "var(--text-secondary)", maxWidth: "72ch" }}>
        <p
          className="text-[15px] leading-relaxed mb-8 font-medium"
          style={{ color: "var(--text-primary)" }}
        >
          We use cookies to keep the site working, to remember your choices and
          to understand how people use it. Here is what we set and why.
        </p>

        <div className="mb-8">
          <table
            className="w-full text-[13px]"
            style={{ borderCollapse: "collapse" }}
          >
            <thead>
              <tr style={{ borderBottom: "1px solid var(--border-subtle)" }}>
                <th
                  className="text-left py-3 pr-4 font-bold"
                  style={{ color: "var(--text-primary)" }}
                >
                  Cookie
                </th>
                <th
                  className="text-left py-3 font-bold"
                  style={{ color: "var(--text-primary)" }}
                >
                  Purpose
                </th>
              </tr>
            </thead>
            <tbody>
              {[
                [
                  "nz_access_token",
                  "Essential",
                  "while your sign-in lasts",
                  "Keeps you signed in on our client portal and internal pages",
                ],
                [
                  "nz_csrf_token",
                  "Essential",
                  "while your sign-in lasts",
                  "Checks that a request comes from our own page",
                ],
                [
                  "garuda_session",
                  "Essential",
                  "until you close the browser",
                  "Keeps you signed in to your Visa on Arrival request",
                ],
                [
                  "garuda_result_session",
                  "Essential",
                  "until you close the browser",
                  "Shows the result of your Visa on Arrival check only to you",
                ],
                [
                  "garuda_magic_pending",
                  "Essential",
                  "10 minutes",
                  "Finishes the sign-in when you open the link in our email",
                ],
                [
                  "bz_assessment_session / bz_tax_iv",
                  "Essential",
                  "12 hours",
                  "Keeps a job candidate signed in during our tests",
                ],
                [
                  "vo_internal",
                  "Essential",
                  "30 days",
                  "Opens pages that only our team can see",
                ],
                [
                  "bz_lang",
                  "Preferences",
                  "1 year",
                  "The language of our client portal",
                ],
                [
                  "bz_voa_lang",
                  "Preferences",
                  "1 hour",
                  "The language you asked for in the Visa on Arrival check",
                ],
                [
                  "bz_session",
                  "Statistics",
                  "30 days",
                  "A random number for your visit to balizero.com: which pages you open and which site or campaign you came from. When you write to us or sign in, it tells us which page brought you",
                ],
                [
                  "_ga / _ga_*",
                  "Statistics",
                  "up to 2 years",
                  "Google Analytics: page views and traffic sources, with anonymized IP",
                ],
              ].map(([name, type, dur, purpose]) => (
                <tr
                  key={name}
                  style={{
                    borderBottom:
                      "1px solid color-mix(in srgb, var(--border-subtle) 50%, transparent)",
                  }}
                >
                  <td className="py-2.5 pr-4 align-top">
                    <span
                      className="font-mono text-[12px] break-words"
                      style={{ color: "var(--r19-copper)" }}
                    >
                      {name}
                    </span>
                    <span className="block">
                      {type} · {dur}
                    </span>
                  </td>
                  <td className="py-2.5 align-top">{purpose}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <p className="text-[13px] leading-relaxed mb-8">
          Cookie lifetime is how long the cookie stays in your browser; how long
          we keep analytics data is set out in our Privacy Policy.
        </p>

        <section
          className="py-8"
          style={{ borderTop: "1px solid var(--border-subtle)" }}
        >
          <h2
            className="text-xl font-bold tracking-tight mb-3"
            style={{ color: "var(--text-primary)" }}
          >
            Managing cookies
          </h2>
          <p className="text-[14px] leading-relaxed">
            Essential cookies cannot be disabled without breaking login. On our
            client portal (my.balizero.com), Google Analytics cookies stay off.
            On balizero.com, Google Analytics storage and our own bz_session are
            on by default, and advertising storage is always off. You can delete
            these cookies at any time in your browser settings or contact us; on
            balizero.com they will be set again on your next visit.
          </p>
          <p className="text-[14px] leading-relaxed mt-4">
            Some pages also keep small notes in your browser without a cookie:
            your language and colors, the articles you liked, the boxes you
            ticked in a list, a chat you started, messages you pinned, and the
            answers you give to our visa tools. They stay on your device until
            they expire, or until you clear the data of our site in your browser
            settings.
          </p>
        </section>

        <div
          className="mt-4 p-5 rounded-xl text-[13px]"
          style={{
            background:
              "color-mix(in srgb, var(--text-tertiary) 8%, transparent)",
            border: "1px solid var(--border-subtle)",
            color: "var(--text-tertiary)",
          }}
        >
          For questions, contact{" "}
          <a
            href="mailto:privacy@balizero.com"
            style={{ color: "var(--r19-copper)" }}
          >
            privacy@balizero.com
          </a>
          . See also our{" "}
          <a href="/privacy" style={{ color: "var(--r19-copper)" }}>
            Privacy Policy
          </a>
          .
        </div>
      </div>
    </div>
  );
}
