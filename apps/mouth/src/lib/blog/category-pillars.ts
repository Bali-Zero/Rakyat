import type { ArticleCategory } from "./types";

export interface CategoryPillarLink {
  href: string;
  label: string;
}

export interface CategoryPillarConfig {
  label: string;
  serviceDesk: CategoryPillarLink;
  essentialGuides: readonly CategoryPillarLink[];
}

export const CATEGORY_PILLARS: Record<ArticleCategory, CategoryPillarConfig> = {
  visas: {
    label: "Visas & Immigration",
    serviceDesk: {
      href: "/services/visa",
      label: "Visa & KITAS Desk — live fees & requirements",
    },
    essentialGuides: [
      {
        href: "/visas/e33g-remote-worker-visa-guide",
        label: "E33G Remote Worker KITAS Guide",
      },
      {
        href: "/visa/second-home",
        label: "E33 Second Home & Senior Visa",
      },
      {
        href: "/visas/investor-kitas-guide",
        label: "Investor KITAS (E28A) Requirements",
      },
      {
        href: "/visas/indonesia-visa-timeline-comparison",
        label: "Indonesia Visa Processing Times",
      },
    ],
  },
  business: {
    label: "Business & PT PMA",
    serviceDesk: {
      href: "/services/company",
      label: "PT PMA & Licensing Desk — live fees & process",
    },
    essentialGuides: [
      {
        href: "/kbli/foreign-ownership-index",
        label: "KBLI 2025 Foreign Ownership Index",
      },
      {
        href: "/business/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing",
        label: "PT PMA Setup Costs & Capital Rules",
      },
      {
        href: "/business/is-nib-enough-bali-pma-risk-based-licensing-check",
        label: "Is NIB Enough? PP 28/2025 Licensing",
      },
      {
        href: "/business/bali-oss-restrictions-pma-kbli-before-lease",
        label: "Bali's 18-Sector PMA OSS Restrictions",
      },
    ],
  },
  taxes: {
    label: "Tax & Compliance",
    serviceDesk: {
      href: "/services/tax",
      label: "Tax & CoreTax Desk — monthly & SPT services",
    },
    essentialGuides: [
      {
        href: "/taxes/coretax-npwp16-vs-npwp15-foreigners",
        label: "CoreTax 16-Digit vs 15-Digit NPWP",
      },
      {
        href: "/taxes/tax-residency-indonesia",
        label: "Indonesia 183-Day Tax Residency Rule",
      },
      {
        href: "/taxes/double-tax-agreement-claiming-benefits",
        label: "Double Tax Treaty (P3B / Form DGT)",
      },
      {
        href: "/taxes/npwp-foreigners-guide",
        label: "NPWP Registration for Foreigners",
      },
    ],
  },
  property: {
    label: "Property & Real Estate",
    serviceDesk: {
      href: "/services/property",
      label: "Property Legal & Due Diligence Desk — live fees",
    },
    essentialGuides: [
      {
        href: "/property/buying-property-bali-foreigners-guide",
        label: "Buying Property in Bali: Hak Sewa vs HGB vs Hak Pakai",
      },
      {
        href: "/property/leasehold-vs-freehold",
        label: "Leasehold vs Freehold in Indonesia",
      },
      {
        href: "/property/land-certificates-indonesia-guide",
        label: "Indonesian Land Certificates: SHM, SHGB, SHP & SHMSRS",
      },
      {
        href: "/property/land-ownership-indonesia",
        label: "Foreign Land Ownership Rules in Indonesia",
      },
      {
        href: "/property/construction-costs-bali-2026",
        label: "Bali Villa Construction Costs & PBG Permits",
      },
    ],
  },
  living: {
    label: "Living in Bali",
    serviceDesk: {
      href: "/services",
      label: "Explore Bali Zero Visa, Company, Tax & Property Services",
    },
    essentialGuides: [
      {
        href: "/services/visa",
        label: "Long-Stay Visas & KITAS Options",
      },
      {
        href: "/services/tax",
        label: "Expat Tax Residency & NPWP Desk",
      },
      {
        href: "/services/property",
        label: "Villa Leasehold & Due Diligence",
      },
    ],
  },
  trends: {
    label: "Tech & Policy Trends",
    serviceDesk: {
      href: "/services",
      label: "Explore Bali Zero Advisory Services",
    },
    essentialGuides: [
      {
        href: "/kbli",
        label: "KBLI 2025 Business Code Navigator",
      },
      {
        href: "/services/company",
        label: "PT PMA Setup & OSS Licensing",
      },
      {
        href: "/services/visa",
        label: "E33G Remote Worker & Investor KITAS",
      },
    ],
  },
};
