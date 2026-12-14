import type { Metadata } from "next";
import { FunnelFrame } from "@balizero/core";
import { GOOGLE_RATING, GOOGLE_REVIEW_COUNT } from "@/lib/trust-figures";
import { PropertyEligibilityBody } from "@/components/funnel/PropertyEligibilityBody";
import { ServiceVideoBriefings } from "@/components/video/ServiceVideoBriefings";
import styles from "./r19-funnel-frame.module.css";

export const metadata: Metadata = {
  title: "Property Eligibility Check — Bali Zoning & Buyer Eligibility",
};

export default function PropertyPage() {
  return (
    <div className={styles.scope}>
      <FunnelFrame
        funnel="property"
        sessionId="SSR"
        trust={{
          rating: GOOGLE_RATING,
          reviewCount: GOOGLE_REVIEW_COUNT,
        }}
      >
        <header style={{ marginBottom: "var(--space-6)" }}>
          <p
            style={{
              fontSize: "11px",
              fontWeight: 600,
              textTransform: "uppercase",
              letterSpacing: "0.28em",
              color: "var(--r19-copper, var(--accent-funnel))",
              margin: "0 0 var(--space-2)",
            }}
          >
            Property Check
          </p>
          <h1
            style={{
              fontFamily: "var(--font-serif)",
              fontWeight: 500,
              fontSize: "2rem",
              letterSpacing: "-0.01em",
              margin: 0,
            }}
          >
            Property Eligibility Check
          </h1>
          <p
            style={{
              color: "var(--text-secondary)",
              margin: "var(--space-2) 0 0",
              maxWidth: "56ch",
            }}
          >
            Check a plot&rsquo;s zoning, what may be built there and what a
            buyer like you can do with it, then talk it through with us.
          </p>
        </header>
        <PropertyEligibilityBody />
        <section
          aria-labelledby="property-eligibility-guide-heading"
          style={{
            marginTop: "var(--space-8, 2.5rem)",
            paddingTop: "var(--space-6, 1.75rem)",
            borderTop: "1px solid var(--border-subtle, rgba(0, 0, 0, 0.12))",
            maxWidth: "56ch",
          }}
        >
          <h2
            id="property-eligibility-guide-heading"
            style={{
              fontFamily: "var(--font-serif)",
              fontWeight: 500,
              fontSize: "1.4rem",
              margin: "0 0 0.75rem",
            }}
          >
            How Bali Property Eligibility Screening Works
          </h2>
          <p style={{ color: "var(--text-secondary)", lineHeight: 1.65, margin: "0 0 1rem" }}>
            This pre-screening cross-references a plot&apos;s RDTR spatial zoning
            with buyer structure (Indonesian citizen WNI, foreign individual
            WNA, or PT PMA) and intended land use (own residence, restaurant,
            retail, office, or rental).
          </p>
          <h3 style={{ fontSize: "1rem", fontWeight: 600, margin: "0 0 0.4rem" }}>
            Documents to prepare
          </h3>
          <ul style={{ color: "var(--text-secondary)", lineHeight: 1.65, paddingLeft: "1.25rem", margin: "0 0 1rem" }}>
            <li>Exact plot coordinates or Bali RTRW/RDTR zone parcel reference.</li>
            <li>Current land certificate copy (SHM, HGB, Hak Pakai, or Hak Sewa lease chain).</li>
            <li>Intended buyer vehicle (personal WNI/WNA vs PT PMA + KBLI codes) and activity plan.</li>
          </ul>
          <p style={{ color: "var(--text-secondary)", fontSize: "0.92rem", lineHeight: 1.6, margin: "0 0 1.25rem" }}>
            <strong>Scope &amp; legal limits:</strong> Automated zone lookups are
            indicative only and do not verify BPN title encumbrances, road-width
            access, sempadan setbacks, PBG/SLF status, or notarized lease
            enforceability. Always complete formal legal due diligence with an
            Indonesian PPAT notary before signing.
          </p>
          <h3 style={{ fontSize: "1rem", fontWeight: 600, margin: "0 0 0.6rem" }}>
            Frequently Asked Questions
          </h3>
          <dl style={{ margin: 0, lineHeight: 1.6, color: "var(--text-secondary)" }}>
            <dt style={{ fontWeight: 600, color: "var(--text-primary)" }}>
              Can a foreigner own freehold (Hak Milik) land in Bali?
            </dt>
            <dd style={{ margin: "0.2rem 0 0.85rem" }}>
              No. Hak Milik (SHM) is restricted to Indonesian citizens. Foreigners
              typically acquire long-term leasehold (Hak Sewa, commonly 25–30
              years initial + notarized renewal terms) or residential Hak Pakai.
            </dd>
            <dt style={{ fontWeight: 600, color: "var(--text-primary)" }}>
              What is the maximum statutory lifecycle of commercial HGB under PP 18/2021?
            </dt>
            <dd style={{ margin: "0.2rem 0 0.85rem" }}>
              For HGB on state or HPL land under PP 18/2021, the statutory grant,
              extension, and renewal cycle is 30 + 20 + 30 years (up to 80 years
              total, subject to verification at each stage).
            </dd>
            <dt style={{ fontWeight: 600, color: "var(--text-primary)" }}>
              Does green-zone zoning ever allow commercial villa development?
            </dt>
            <dd style={{ margin: "0.2rem 0 0" }}>
              Protected agricultural (Pangan/LP2B) and green belt zones generally
              prohibit commercial construction and PBG building approvals.
            </dd>
          </dl>
        </section>

        <div style={{ marginTop: "var(--space-8, 2rem)" }}>
          <ServiceVideoBriefings
            variant="inline"
            slugs={[
              "pbg-slf-commercial-sequence",
              "kkpr-first-gate-before-pbg",
              "yellow-zone-nominee-trap",
              "bali-sublease-yellow-zone-pbjt-traps",
              "green-belt-rice-field-lease",
              "nominee-hak-milik-trap",
            ]}
          />
        </div>
      </FunnelFrame>
    </div>
  );
}
