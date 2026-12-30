import type { Metadata } from "next";

export const metadata: Metadata = {
  title: { absolute: "Terms of Service — Bali Zero — Visa" },
  description:
    "Terms and conditions for using Bali Zero — Visa, an AI-powered Indonesian visa guidance tool.",
  robots: { index: false, follow: false },
};

export default function TermsPage() {
  return (
    <div
      className="max-w-3xl mx-auto py-8"
      style={{ color: "var(--text-primary)" }}
    >
      <h1
        className="text-3xl font-bold mb-2"
        style={{ color: "var(--accent-funnel-text)" }}
      >
        Terms of Service — Bali Zero — Visa
      </h1>
      <p className="text-sm mb-10" style={{ color: "var(--text-secondary)" }}>
        Last updated: April 2026
      </p>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          1. Informational Only
        </h2>
        <p style={{ color: "var(--text-secondary)" }}>
          Bali Zero — Visa provides general informational guidance about
          Indonesian immigration. This is not legal advice. Immigration
          regulations change frequently and information presented here may not
          reflect the most recent changes.
        </p>
      </section>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          2. No Guarantee
        </h2>
        <p style={{ color: "var(--text-secondary)" }}>
          While we base our information on 68,000+ legal documents and current
          regulations, we cannot guarantee accuracy or completeness. Always
          verify with official sources or a licensed immigration consultant
          before making any decisions.
        </p>
      </section>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          3. Licensed Immigration Consultancy
        </h2>
        <p style={{ color: "var(--text-secondary)" }}>
          Bali Zero is a licensed immigration consultancy registered in
          Indonesia, not a law firm. While our team provides professional
          immigration services, the AI-powered Bali Zero — Visa tool offers
          general guidance only and does not constitute formal legal counsel.
        </p>
      </section>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          4. Limitation of Liability
        </h2>
        <p style={{ color: "var(--text-secondary)" }}>
          Bali Zero and its employees are not liable for any decisions made
          based on Visa Oracle&apos;s recommendations. Use the information at
          your own discretion and risk.
        </p>
      </section>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          5. Service Pricing
        </h2>
        <p style={{ color: "var(--text-secondary)" }}>
          Prices shown are all-inclusive: government fees and the Bali Zero
          service are included in the price shown. Prices are subject to change
          without notice. Indonesian authorities set their own fees and may
          change them; the price confirmed when you book applies.
        </p>
      </section>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          6. Changes
        </h2>
        <p style={{ color: "var(--text-secondary)" }}>
          We may update these terms at any time. Continued use of Bali Zero —
          Visa after changes constitutes your acceptance of the updated terms.
        </p>
      </section>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          7. Contact
        </h2>
        <p style={{ color: "var(--text-secondary)" }}>
          For questions about these terms, reach us at{" "}
          <a
            href="mailto:zantara@balizero.com"
            className="underline hover:opacity-80 transition-opacity"
            style={{ color: "var(--accent-funnel-text)" }}
          >
            zantara@balizero.com
          </a>
          . We are located in Canggu, Bali, Indonesia.
        </p>
      </section>
    </div>
  );
}
