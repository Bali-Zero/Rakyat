import type { Metadata } from "next";
import { NavShell, BZLogo } from "@balizero/core";
import { HeaderWhatsAppCTA } from "@/components/funnel/HeaderWhatsAppCTA";
import { MobileNav } from "@/components/site/MobileNav";
import { getFunnelNavItems } from "@/components/funnel/funnel-nav";
import { Footer } from "@/components/site/Footer";
import { R19Presentation } from "@/components/r19/R19Presentation";

const baseUrl = process.env.NEXT_PUBLIC_PUBLIC_URL || "https://balizero.com";
const TITLE = "B2B Partner Program — Bali Co-Sell Desk";
const DESCRIPTION =
  "Co-sell program for Bali property agencies, architects, villa managers, and notaries. Run plot zoning checks, share branded briefings, and track referrals.";

export const metadata: Metadata = {
  title: TITLE,
  description: DESCRIPTION,
  alternates: {
    canonical: "https://balizero.com/partner-program",
  },
  openGraph: {
    type: "website",
    locale: "en_US",
    alternateLocale: ["id_ID"],
    url: `${baseUrl}/partner-program`,
    title: TITLE,
    description: DESCRIPTION,
    siteName: "Bali Zero",
    images: [{ url: `${baseUrl}/static/og-image.jpg`, width: 1200, height: 630, alt: "Bali Zero B2B Partner Program", type: "image/jpeg" }],
  },
};

export default function PartnerProgramLayout({ children }: { children: React.ReactNode }) {
  const navItems = [...getFunnelNavItems("property"), { label: "Property", href: "/property/eligibility" }];
  return (
    <R19Presentation force>
      <div className="min-h-screen flex flex-col">
        <NavShell
          variant="paper"
          logo={<BZLogo variant="full" />}
          items={navItems}
          slotAfter={<MobileNav items={navItems} funnel="property" paper />}
          actions={<HeaderWhatsAppCTA funnel="property" />}
        />
        <main
          className="mx-auto max-w-6xl w-full px-4 pb-14 sm:px-6 lg:px-8 flex-1"
          style={{ paddingTop: "calc(var(--public-header-height, 72px) + 24px)" }}
        >
          {children}
        </main>
        <Footer funnel="property" />
      </div>
    </R19Presentation>
  );
}
