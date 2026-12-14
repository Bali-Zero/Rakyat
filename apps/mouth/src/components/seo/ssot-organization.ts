import { WA_NUMBER } from "@/lib/whatsapp-utm";

export const SSOT_FOUNDING_DATE = "2006";
export const SSOT_LEGAL_NAME = "PT Bayu Bali Nol";
export const SSOT_DESCRIPTION =
  "Born out of CV Bayu Santero (founded 2006 in Kerobokan, Bali), PT Bayu Bali Nol trading as Bali Zero provides visa, immigration, PT PMA company setup, tax, and property consulting services in Indonesia.";

export const SSOT_ADDRESS = {
  "@type": "PostalAddress",
  streetAddress: "Jalan Raya Anyar No. 2, Kerobokan, Kec. Kuta Utara",
  addressLocality: "Badung",
  addressRegion: "Bali",
  postalCode: "80361",
  addressCountry: "ID",
} as const;

export const SSOT_TELEPHONE = `+${WA_NUMBER}`;

export const SSOT_CONTACT_POINTS = [
  {
    "@type": "ContactPoint",
    contactType: "customer support",
    telephone: SSOT_TELEPHONE,
    email: "zantara@balizero.com",
    availableLanguage: ["English", "Indonesian"],
  },
  {
    "@type": "ContactPoint",
    contactType: "general inquiries",
    email: "info@balizero.com",
  },
] as const;
