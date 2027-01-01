import type { Metadata, Viewport } from "next";
import "./oracle.css";

// Route-local pre-paint bootstrap. The root layout uses the same raw-script
// pattern because App Router's beforeInteractive scripts can land too late to
// prevent a first-frame theme flash. This only writes an oracle-namespaced
// hint; it never changes the site's global data-theme.
const oracleThemeInitScript = `(function(){var t='light';try{var s=localStorage.getItem('visa-oracle-theme');if(s==='light'||s==='dark'){t=s;}else if(typeof matchMedia==='function'&&matchMedia('(prefers-color-scheme: dark)').matches){t='dark';}}catch(e){try{if(typeof matchMedia==='function'&&matchMedia('(prefers-color-scheme: dark)').matches){t='dark';}}catch(_){}}document.documentElement.setAttribute('data-oracle-theme-bootstrap',t);})();`;

export const viewport: Viewport = { themeColor: "#363a3e" };

// Ratified for public indexing on 2027-01-01 (Zero, Decision #5): DPIA v2 §8
// was signed by Zero on 2026-08-23, ENFORCE has been live in production since
// 2026-09-06, signed RulePack seq-39 is active with E30 prices defined, and
// Zero explicitly authorized indexing `/visa-oracle`. Child routes
// `/visa-oracle/privacy` and `/visa-oracle/unlock` keep their own explicit
// `robots: { index: false, follow: false }` declarations so they stay out of
// search indexes independently of this layout.
export const metadata: Metadata = {
  title: "Visa Oracle",
  // The root manifest launches the portal. Use the existing network-only
  // worker and let the next navigation pick up updates without reloading
  // an interview in progress or storing answers and quotes in Cache Storage.
  manifest: "/static/visa-oracle/manifest.webmanifest",
  appleWebApp: {
    capable: true,
    title: "Visa Oracle",
    statusBarStyle: "default",
  },
  description:
    "Bilingual decision support for Indonesian visa pathways, backed by deterministic evaluation and dated sources.",
  alternates: { canonical: "https://balizero.com/visa-oracle" },
  robots: {
    index: true,
    follow: true,
    googleBot: {
      index: true,
      follow: true,
      "max-video-preview": -1,
      "max-image-preview": "large",
      "max-snippet": -1,
    },
  },
};

export default function VisaOracleLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <>
      <script dangerouslySetInnerHTML={{ __html: oracleThemeInitScript }} />
      {children}
    </>
  );
}
