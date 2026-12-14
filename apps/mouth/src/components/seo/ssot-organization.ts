import { WA_NUMBER } from "@/lib/whatsapp-utm";

export const SSOT_FOUNDING_DATE = "2006";

export const SSOT_ADDRESS = {
  "@type": "PostalAddress",
  streetAddress: "Jalan Raya Anyar No. 2, Kerobokan, Kec. Kuta Utara",
  addressLocality: "Badung",
  addressRegion: "Bali",
  postalCode: "80361",
  addressCountry: "ID",
} as const;

export const SSOT_PARENT_ORG = {
  "@type": "Organization",
  legalName: "CV BAYU SANTERO",
  foundingDate: "2006",
} as const;

export const SSOT_SUB_ORGS = [
  {
    "@type": "Organization",
    legalName: "PT BALI NOL IMPRESARIAT",
    foundingDate: "2020",
  },
  {
    "@type": "Organization",
    legalName: "PT BALI NOL KONSULTAN",
    foundingDate: "2022",
  },
  {
    "@type": "Organization",
    legalName: "PT BAYU BALI NOL",
    foundingDate: "2025",
  },
] as const;

export const SSOT_TELEPHONE = `+${WA_NUMBER}`;

export const SSOT_CONTACT_POINTS = [
  {
    "@type": "ContactPoint",
    contactType: "customer support",
    telephone: SSOT_TELEPHONE,
    email: "zantara@balizero.com",
    availableLanguage: ["en", "id", "it", "ru", "fr"],
  },
  {
    "@type": "ContactPoint",
    contactType: "general inquiries",
    email: "info@balizero.com",
  },
] as const;
