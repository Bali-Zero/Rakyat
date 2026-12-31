import type { Metadata } from "next";
import { BreadcrumbJsonLd } from "@/components/seo";

const CLOCK_TITLE = "Visa Stay Calculator & Overstay Clock | Bali Zero";
const CLOCK_DESCRIPTION =
  "Track your Bali stay duration, visa expiration dates, and extension deadlines automatically.";

export const metadata: Metadata = {
  title: CLOCK_TITLE,
  description: CLOCK_DESCRIPTION,
  alternates: {
    canonical: "https://balizero.com/visa/clock",
  },
  openGraph: {
    type: "website",
    siteName: "Bali Zero",
    url: "https://balizero.com/visa/clock",
    title: CLOCK_TITLE,
    description: CLOCK_DESCRIPTION,
    images: [
      {
        url: "/static/og-image.jpg",
        width: 1024,
        height: 1024,
        alt: "Bali Zero Visa Stay Calculator & Overstay Clock",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    site: "@balizero",
    creator: "@balizero",
    title: CLOCK_TITLE,
    description: CLOCK_DESCRIPTION,
    images: ["/static/og-image.jpg"],
  },
};

export default function VisaClockLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <>
      <BreadcrumbJsonLd
        items={[
          { name: "Home", url: "https://balizero.com" },
          { name: "Visa Services", url: "https://balizero.com/services/visa" },
          {
            name: "Visa Stay Calculator",
            url: "https://balizero.com/visa/clock",
          },
        ]}
      />
      {children}
    </>
  );
}
