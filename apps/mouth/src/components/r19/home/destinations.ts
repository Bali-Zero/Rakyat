import { GOOGLE_MAPS_URL } from "@/lib/trust-figures";

// Existing public destinations; no duplicate routing or integration layer.
export const destinations = {
  // Visa Oracle points directly to canonical same-origin /visa-oracle
  // (eliminating the legacy visa.balizero.com redirect hop after Zero's
  // 2027-01-01 ratification, Decision #5); tax.balizero.com is a rewrite
  // of /tax-calendar.
  visaOracle: {
    label: "Visa Oracle",
    href: "/visa-oracle",
  },
  kbliNavigator: {
    label: "KBLI Navigator",
    href: "/kbli",
  },
  taxIntelligence: {
    label: "Tax Compliance Calendar",
    href: "https://tax.balizero.com/",
  },
  propertyEligibility: {
    label: "Property Check",
    href: "/property/eligibility",
  },
  googleReviews: {
    label: "Bali Zero reviews on Google",
    href: GOOGLE_MAPS_URL,
  },
  googleLocation: {
    label: "Bali Zero on Google Maps",
    href: GOOGLE_MAPS_URL,
  },
  officeMap: {
    label: "Location",
    href: "https://maps.google.com/?q=Bali+Indonesia",
  },
  email: {
    label: "Email",
    href: "mailto:zantara@balizero.com",
  },
  myBaliZero: {
    label: "My Bali Zero",
    href: "https://my.balizero.com/",
  },
} as const;
