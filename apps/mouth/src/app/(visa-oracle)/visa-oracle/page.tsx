import { cookies } from "next/headers";
import { OracleShell } from "./_components/OracleShell";
import {
  INTERNAL_ACCESS_COOKIE,
  verifyInternalAccessToken,
} from "./_lib/internal-access";
import { parseOracleLocale } from "./_lib/oracle-locale";

/**
 * Reading the internal-access cookie opts this route into per-request
 * rendering. That is deliberate: deciding on the SERVER is what makes the
 * gate unforgeable (a client-side probe would either race the interview or
 * be patchable in the browser), and the page's work is client-side anyway,
 * so the server render stays cheap.
 */
export const dynamic = "force-dynamic";

export default async function VisaOraclePage({
  searchParams,
}: {
  searchParams: Promise<{ lang?: string }>;
}) {
  const cookieStore = await cookies();
  const internalMode = verifyInternalAccessToken(
    cookieStore.get(INTERNAL_ACCESS_COOKIE)?.value,
  );
  const { lang } = await searchParams;
  const initialLanguage = parseOracleLocale(lang);

  return (
    <>
      <OracleShell
        internalMode={internalMode}
        initialLanguage={initialLanguage}
      />
      <section
        aria-labelledby="visa-oracle-guide-heading"
        style={{
          background: "#f7f5ef",
          color: "#16231c",
          borderTop: "1px solid rgba(22, 35, 28, 0.12)",
          padding: "3rem clamp(1rem, 4vw, 3rem)",
        }}
      >
        <div style={{ maxWidth: "46rem", margin: "0 auto" }}>
          <h2
            id="visa-oracle-guide-heading"
            style={{
              fontFamily: "var(--font-serif)",
              fontSize: "1.6rem",
              fontWeight: 500,
              margin: "0 0 0.75rem",
            }}
          >
            How Bali Zero Visa Oracle Works
          </h2>
          <p style={{ margin: "0 0 1.25rem", lineHeight: 1.65 }}>
            Visa Oracle maps Indonesian short-stay visit visas (B1 e-VOA, C1,
            C2) and long-stay KITAS options (E23/E25B Work, E28A Investor, E31B
            Spouse, E31E Dependent, E33 Second Home, E33G Remote Worker) based on
            stay purpose, sponsor structure, and passport validity.
          </p>
          <h3 style={{ fontSize: "1.05rem", fontWeight: 600, margin: "0 0 0.5rem" }}>
            What to prepare before starting
          </h3>
          <ul style={{ margin: "0 0 1.25rem", paddingLeft: "1.25rem", lineHeight: 1.65 }}>
            <li>
              Passport validity (at least 6 months; ideally a passport that covers the whole duration of the permit).
            </li>
            <li>Expected stay length, whether you are onshore or offshore, and any sponsoring PT PMA or Indonesian family tie.</li>
            <li>Income or investment documentation if screening for E33G, E33 Second Home, E28A, or Golden Visa.</li>
          </ul>
          <p style={{ margin: "0 0 1.5rem", fontSize: "0.92rem", lineHeight: 1.6 }}>
            <strong>Automated check limitations:</strong> Interactive results
            provide structured pre-screening only and do not constitute formal
            immigration sponsorship or a legal determination. Indonesian rules
            (including UU 63/2024 and Permenkumham 22/2023) require case-by-case review of
            supporting civil documents before filing on evisa.imigrasi.go.id.
          </p>
          <h3 style={{ fontSize: "1.05rem", fontWeight: 600, margin: "0 0 0.75rem" }}>
            Frequently Asked Questions
          </h3>
          <dl style={{ margin: 0, lineHeight: 1.6 }}>
            <dt style={{ fontWeight: 600 }}>Does an onshore C1/B211A allow remote work?</dt>
            <dd style={{ margin: "0.25rem 0 1rem" }}>
              No. Visit visas cover tourism, meetings, or social stays; remote
              workers earning USD 60,000+/year for an overseas employer use the
              E33G Remote Worker KITAS.
            </dd>
            <dt style={{ fontWeight: 600 }}>Are family KITAS visas coded E26/E32 or E31B/E31E?</dt>
            <dd style={{ margin: "0.25rem 0 1rem" }}>
              Under Indonesia&apos;s current visa index classification, spouse
              KITAS is indexed as E31B and child/dependent KITAS as E31E.
            </dd>
            <dt style={{ fontWeight: 600 }}>When does Indonesian tax residency trigger for KITAS holders?</dt>
            <dd style={{ margin: "0.25rem 0 0" }}>
              Holding a KITAS does not automatically create tax residency: SPDN
              triggers at more than 183 days in 12 months, domicile, or documented intent
              to reside, subject to applicable DTA tie-breaker clauses.
            </dd>
          </dl>
        </div>
      </section>
    </>
  );
}
