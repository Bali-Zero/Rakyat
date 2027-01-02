import * as React from "react";
import { Globe, Building2, Calculator, Home } from "lucide-react";
import { getExactPricingSnapshotEntries } from "@/lib/pricing-snapshot";

export interface ServicePackage {
  name: string;
  description: string;
  /** Non-monetary legacy label. Public rendering never trusts this value. */
  price: string;
  features: string[];
  popular: boolean;
  /** Optional deep-link to a dedicated landing page (rendered in the
   *  pricing modal below the WhatsApp CTA). */
  link?: { href: string; label: string };
  /** Optional exact PricingTool SSOT identity. Missing rows always abstain. */
  livePriceKey?: string;
  livePriceCategory?: string;
  /** Optional tier-set floor: when set (with livePriceCategory), the card
   *  shows "from <catalogue minimum across these keys>" instead of an exact
   *  price. Mutually exclusive with livePriceKey. */
  livePriceFloorKeys?: string[];
  /** Optional billing-period label for a floor price (e.g. "month"). Only
   *  meaningful alongside livePriceFloorKeys. */
  livePriceFloorUnit?: string;
}

export interface ServiceData {
  name: string;
  slug: string;
  tagline: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
  bgColor: string;
  iconColor: string;
  timeline: string;
  documentsRequired: string;
  validity: string;
  packages: ServicePackage[];
  included: string[];
  requirements: {
    documents: string[];
    eligibility: string[];
  };
  faqs: {
    question: string;
    answer: string;
  }[];
}

const VISA_PRICING_CATEGORIES = [
  "single_entry_visas",
  "multiple_entry_visas",
  "kitas_permits",
  "kitap_permits",
  "other_process",
] as const;

const POPULAR_VISA_PRICING_KEYS = new Set([
  "C1 Tourism",
  "Investor KITAS 2 Years (Offshore)",
  "E33G Remote Worker (Offshore)",
]);
const SEPARATE_MONETARY_DETAIL =
  /(?:\bIDR\s*\d|\b\d[\d.,]*\s*IDR\b|\bRp\.?\s*\d)/i;

function withoutSeparateMonetaryDetail(value: string | null): value is string {
  return (
    Boolean(value?.trim()) && !SEPARATE_MONETARY_DETAIL.test(value as string)
  );
}

const VISA_SERVICE_PACKAGES: ServicePackage[] = VISA_PRICING_CATEGORIES.flatMap(
  (category) =>
    getExactPricingSnapshotEntries(category).map((entry) => ({
      name: entry.name,
      description:
        [entry.description_en, entry.notes].find(
          withoutSeparateMonetaryDetail,
        ) ?? `Bali Zero service: ${entry.name}`,
      price: "Contact",
      features: [entry.duration, entry.validity, entry.notes].filter(
        withoutSeparateMonetaryDetail,
      ),
      popular: POPULAR_VISA_PRICING_KEYS.has(entry.key),
      livePriceKey: entry.key,
      livePriceCategory: category,
      ...(entry.key === "E33 Second Home (5 Years)"
        ? {
            link: {
              href: "/visa/second-home",
              label: "Second Home Visa guide — free fit memo",
            },
          }
        : {}),
    })),
);

export const SERVICES_DATA: Record<string, ServiceData> = {
  visa: {
    name: "Visa & Immigration",
    slug: "visa",
    tagline: "Complete visa solutions for living and working in Indonesia",
    description:
      "Navigate Indonesia's immigration system with confidence. From short-term visit visas to permanent residency, we handle all visa types with full government compliance and ongoing support.",
    icon: Globe,
    bgColor: "bg-[var(--r19-wash)]",
    iconColor: "text-[var(--r19-copper)]",
    timeline: "Varies by visa type and sponsor readiness",
    documentsRequired: "Document set varies by pathway",
    validity: "Depends on permit class",
    packages: VISA_SERVICE_PACKAGES,
    included: [
      "Document review and preparation",
      "Government liaison and submission",
      "Status tracking and updates",
      "Translation services",
      "Immigration interview coaching",
      "SKTT domicile registration",
      "Renewal reminders",
    ],
    requirements: {
      documents: [
        "Valid passport (min 6 months validity; ideally a passport that covers the whole duration of the permit)",
        "Passport-size photos (4x6, red background)",
        "Sponsorship letter (for KITAS)",
        "CV/Resume and educational certificates",
        "Proof of income/financial capacity",
        "Medical check-up results",
        "Police clearance from home country",
      ],
      eligibility: [
        "No criminal record",
        "Valid sponsor (company or individual)",
        "For the Investor KITAS (E28A): your own shareholding of at least IDR 10 billion in the sponsoring PT PMA",
        "Relevant qualifications (for work visa)",
        "Age 55+ for retirement KITAS",
      ],
    },
    faqs: [
      {
        question: "How long does KITAS processing take?",
        answer:
          "Most visas and KITAS (C, D, E series) take 7-10 days from application to e-visa issuance. Only Working and Impresariat KITAS (E23) take 4-6 weeks due to the RPTKA approval process.",
      },
      {
        question: "What's the difference between offshore and onshore?",
        answer:
          "Offshore means applying from outside Indonesia before arrival; onshore means converting from within Indonesia while on another visa. They are distinct PricingTool services and may have different current all-inclusive prices.",
      },
      {
        question: "Do I need a work permit (RPTKA approval) for all KITAS?",
        answer:
          "No. The RPTKA approval is asked of the company that employs you, so the Working KITAS (E23) needs it; the IMTA is no longer a separate permit. Digital Nomad (E33G), Retirement (E33E/F), and Family visas (E31) use different legal frameworks. With an Investor KITAS (E28A), residency as an investor is separate from operational employment authorization: following Law No. 27/2026 (UU 27/2026) and pending its implementing regulations on RPTKA exemptions previously governed by PP 34/2021, we verify every director or commissioner case with Kemnaker before advising.",
      },
      {
        question: "What is the Digital Nomad KITAS (E33G)?",
        answer:
          "E33G is for remote employees under a formal employment contract with a company incorporated outside Indonesia (minimum USD 60,000 annual income; freelance client invoices alone do not qualify). No RPTKA approval needed, 1-year validity, 7-10 days processing. You cannot work for Indonesian companies or sell goods/services locally.",
      },
      {
        question: "What is the path to permanent residency (KITAP)?",
        answer:
          "Not every KITAS leads to a KITAP. After at least 3 consecutive years from the first KITAS it is open to a worker in the top position of a company, a religious worker, an investor with shares of at least IDR 15 billion and a second-home holder. Family reunification has no 3-year wait, but the spouse of an Indonesian citizen needs 2 years of marriage. An Integration Statement is required, and the immigration office approves at its discretion (Permenkumham 22/2023, arts. 120, 173, 176 and 179, as amended by 11/2024).",
      },
      {
        question: "What is the Second Home Visa (E33)?",
        answer:
          "E33 is a long-term residence visa for high-net-worth individuals, with an initial validity of up to 5 years. It requires qualifying financial evidence, such as a USD 130,000 deposit in a state-owned Indonesian bank or eligible property ownership. No sponsor is required, and eligible family members can apply through dependent routes.",
      },
    ],
  },
  company: {
    name: "Company Setup & Licenses",
    slug: "company",
    tagline: "From licenses to structure — launch your business fast",
    description:
      "Start your Indonesian business the right way. We handle PT PMA/PMDN formation, business licensing through OSS, special permits like alcohol licenses, and ongoing compliance so you can focus on growth.",
    icon: Building2,
    bgColor: "bg-[var(--r19-wash)]",
    iconColor: "text-[var(--r19-copper)]",
    timeline:
      "PT PMA: 4-8 weeks (our estimate, without bank account and KITAS)",
    documentsRequired: "10-15 docs",
    validity: "Perpetual",
    packages: [
      {
        name: "Company Revision",
        description: "Changes to existing company",
        price: "Check live pricing",
        features: [
          "Director/shareholder changes",
          "Business activity updates",
          "Address changes",
          "Capital adjustments",
          "Ministry of Law filing",
        ],
        popular: false,
      },
      {
        name: "SLHS (Hygiene Certificate)",
        description: "Mandatory for F&B businesses",
        price: "Check live pricing",
        livePriceKey: "SLHS (Sertifikat Laik Higiene Sanitasi)",
        livePriceCategory: "company_services",
        features: [
          "Sertifikat Laik Higiene Sanitasi",
          "Required for all restaurants/cafés",
          "Dinas Kesehatan approval",
          "3-4 weeks processing",
          "Government filing fee (Rp 0) included; KAN lab testing, PKP training & medical checks pass-through",
        ],
        popular: false,
      },
      {
        name: "Alcohol License (SKPL / NPPBKC)",
        description: "Golongan A+B+C for alcohol sales",
        price: "Check live pricing",
        livePriceKey: "Alcohol License — Golongan A + B + C",
        livePriceCategory: "company_services",
        features: [
          "Restaurant/bar alcohol permit",
          "Golongan A (≤5%), B (5-20%), C (>20%)",
          "OSS SKPL licensing & Bea Cukai NPPBKC excise registration",
          "Bea Cukai decision within 3 working days after the business-process presentation; total confirmed in the quote",
          "Renewal guidance",
        ],
        popular: false,
      },
      {
        name: "PT PMA Setup",
        description: "Foreign-owned company establishment",
        price: "Check live pricing",
        livePriceKey: "New Company (PT PMA)",
        livePriceCategory: "company_services",
        features: [
          "Company registration",
          "Deed of establishment",
          "NIB & OSS licenses",
          "Tax registration (NPWP)",
          "Bank account assistance",
          "Company stamp",
        ],
        popular: true,
      },
    ],
    included: [
      "Company name reservation",
      "Deed of establishment",
      "Ministry of Law approval",
      "NIB (Business ID Number)",
      "OSS licenses & permits",
      "Tax registration (NPWP/PKP)",
      "Company stamp",
      "Digital document copies",
    ],
    requirements: {
      documents: [
        "Shareholder passports/KTP",
        "Director passport & KITAS (if foreign)",
        "Proof of address (all shareholders)",
        "Company name options (3)",
        "Business plan summary",
        "Paid-up capital proof",
      ],
      eligibility: [
        "Minimum 2 shareholders",
        "Minimum 1 director",
        "Paid-up capital (varies by sector)",
        "Business activity on positive list",
      ],
    },
    faqs: [
      {
        question: "What is the minimum capital for PT PMA?",
        answer:
          "Capital and investment requirements depend on the exact business activity and current regulation. We verify the live requirement before advising on structure or registration.",
      },
      {
        question: "Can foreigners own 100% of a PT PMA?",
        answer:
          "Yes, for most business sectors. Some sectors have foreign ownership restrictions. We'll advise on your specific case.",
      },
      {
        question: "How long does PT PMA setup take?",
        answer:
          "Setup timing depends on the business activity, licensing path, and document readiness. We treat timelines as operational estimates, not fixed promises.",
      },
      {
        question: "Do I need a physical office for my company?",
        answer:
          "Indonesian law requires a registered business address. For a PT PMA in Bali, whether a virtual office is accepted is not settled under current regulations and depends on your business activity (KBLI), commercial zoning, and live OSS / DPMPTSP verification — we check your specific activity and address before you sign a lease.",
      },
    ],
  },
  tax: {
    name: "Tax & BPJS Services",
    slug: "tax",
    tagline: "Navigate Indonesia's tax system with confidence",
    description:
      "Indonesian tax compliance made simple. From NPWP registration to annual SPT filing, BPJS enrollment to monthly reporting — we handle it all with expert precision.",
    icon: Calculator,
    bgColor: "bg-[var(--r19-wash)]",
    iconColor: "text-[var(--r19-copper)]",
    timeline: "Ongoing",
    documentsRequired: "Varies",
    validity: "Annual",
    packages: [
      {
        name: "NPWP Personal + Coretax",
        description: "Personal tax ID registration, for a person with a KITAS",
        price: "Check live pricing",
        features: [
          "Personal NPWP registration",
          "Coretax system integration",
          "Full documentation support",
          "Digital NPWP card",
        ],
        popular: false,
        // consultant_services:"NPWP Personal + Coretax Activation"
        livePriceKey: "NPWP Personal + Coretax Activation",
        livePriceCategory: "consultant_services",
      },
      {
        name: "NPWPD Corporate",
        description: "Corporate/regional tax ID",
        price: "Check live pricing",
        features: [
          "Corporate tax ID registration",
          "Regional tax registration",
          "Per location",
          "Company documentation",
          "Tax office liaison",
        ],
        popular: false,
        // consultant_services:"NPWPD Registration"
        livePriceKey: "NPWPD Registration",
        livePriceCategory: "consultant_services",
      },
      {
        name: "SPT Annual Personal",
        description: "Individual tax return filing",
        price: "Check live pricing",
        features: [
          "Personal income tax return",
          "Income calculation",
          "Deduction optimization",
          "E-filing submission",
        ],
        popular: false,
        // tax_accounting.annual_standalone:"Annual Tax Personal"
        livePriceKey: "Annual Tax Personal",
        livePriceCategory: "tax_accounting.annual_standalone",
      },
      {
        name: "SPT Annual Company (Zero)",
        description: "For dormant/zero-activity companies",
        price: "Check live pricing",
        features: [
          "Zero-activity tax return",
          "Company & personal filing",
          "Compliance documentation",
          "E-filing submission",
        ],
        popular: false,
        // SKU "Annual Company ZERO" = "Yearly Financial Report only"; this
        // card also promises personal filing, which is the separate 1M
        // "Annual Tax Personal" SKU — the combined scope has no exact SKU,
        // so this stays on the Contact placeholder (2026-09-28 ruling).
      },
      {
        name: "SPT Annual Company (Operational)",
        description: "For active companies",
        price: "Check live pricing",
        features: [
          "Full company tax return",
          "Personal director filing included",
          "Financial statement review",
          "E-filing submission",
        ],
        popular: true,
        // Catalogue's Annual Basic Package A-D all say "Does not include
        // Annual Personal Tax report"; this card promises "Personal
        // director filing included", which none of the 4 tiers cover —
        // stays on Contact, like SPT Annual Company (Zero) (2026-09-29
        // ruling). The owner will pick the tier set later.
      },
      {
        name: "Monthly Tax Report",
        description: "Ongoing tax compliance",
        price: "Check live pricing",
        features: [
          "Monthly PPh 21/23/26 filing",
          "PPN (VAT) reporting",
          "Payment slip preparation",
          "Deadline management",
        ],
        popular: false,
        // No exact SKU: the catalogue's "without LKPM & Annual" tier set
        // matches this card's scope (no LKPM/Annual mentioned). Shows the
        // tier-set floor instead.
        livePriceCategory: "tax_accounting.monthly_tax_basic",
        livePriceFloorUnit: "month",
        livePriceFloorKeys: [
          "Tier 0-50",
          "Tier 50-100",
          "Tier 100-200",
          "Tier 200+",
        ],
      },
      {
        name: "BPJS Health Insurance",
        description: "Mandatory health coverage",
        price: "Check live pricing",
        features: [
          "Company BPJS Kesehatan registration (Perpres 117/2026)",
          "Package minimum: 2 employees (statutory employer duty starts from 1 employee; expats >= 6 months included)",
          "Employee enrollment",
          "Monthly administration",
        ],
        popular: false,
        // SKU "BPJS Insurance (Kesehatan)" = registration only; this card
        // promises "Monthly administration", which the SKU does not cover
        // and the owner has not confirmed the scope of — stays on Contact
        // (2026-09-28 ruling).
      },
      {
        name: "BPJS Employment Insurance",
        description: "Mandatory employment coverage",
        price: "Check live pricing",
        features: [
          "BPJS Ketenagakerjaan registration",
          "JHT, JP, JKK, JKM coverage",
          "Minimum 2 employees",
          "Monthly administration",
        ],
        popular: false,
        // SKU "BPJS Employee (Tenaga Kerja)" = registration only; this card
        // promises "Monthly administration", which the SKU does not cover
        // and the owner has not confirmed the scope of — stays on Contact
        // (2026-09-28 ruling).
      },
      {
        name: "LKPM Report",
        description: "Investment Activity Report",
        price: "Check live pricing",
        features: [
          "Quarterly LKPM submission",
          "OSS compliance",
          "Investment progress report",
          "Government liaison",
        ],
        popular: false,
        // Catalogue's only LKPM row, "LKPM Yearly Report", is a stand-alone
        // YEARLY report; this card promises "Quarterly LKPM submission",
        // which that SKU does not cover — stays on Contact (2026-09-28
        // ruling, following #7582's own gate finding).
      },
    ],
    included: [
      "NPWP registration/update",
      "Tax calculation & filing",
      "Payment slip preparation (SSP)",
      "Archive of all filings",
      "Deadline reminders",
      "Tax office liaison",
      "Audit support",
      "Tax optimization advice",
    ],
    requirements: {
      documents: [
        "NPWP (Tax ID) or application docs",
        "Previous year tax returns (if any)",
        "Income statements/certificates",
        "Bank statements",
        "Business financial records",
        "Employee data (for corporate)",
      ],
      eligibility: [
        "Valid passport/KTP",
        "Indonesian tax resident (SPDN) status (for personal SPT filing)",
        "Active company with NIB (for corporate)",
        "Tax residency depends on more than 183 days stay, domicile, or intent to reside (plus DTA rules)",
      ],
    },
    faqs: [
      {
        question: "When is the tax filing deadline?",
        answer:
          "Under PER-3/PJ/2026 Art. 4, annual personal income tax (SPT Tahunan OP) is due within 3 months after the tax year or partial tax year ends (March 31 for calendar years), and corporate income tax (SPT Tahunan Badan) within 4 months after the fiscal year or partial tax year ends (April 30 for calendar years), with up to a 2-month electronic extension available via CoreTax before the deadline (Art. 5-6). Under PMK 81/2024, monthly PPh payments are due by the 15th of the following month, unified monthly PPh returns (SPT Masa) by the 20th, and VAT (PPN) payment and filing by the end of the following month.",
      },
      {
        question: "Do expats need to file Indonesian taxes?",
        answer:
          "Indonesian tax residency (SPDN) applies if you stay more than 183 days in a 12-month period, reside in Indonesia with a domicile, or intend to reside in Indonesia — subject to applicable Double Taxation Agreement (DTA) tie-breaker rules. Holding a KITAS (including Golden Visa E28C or Second Home E33 without minimum stay requirements) does not automatically make you a tax resident; we verify your individual status.",
      },
      {
        question: "What are the tax rates in Indonesia?",
        answer:
          "Tax rates depend on taxpayer status, income type, incentive eligibility, and current rules. We verify the live rates before giving tax guidance.",
      },
      {
        question: "What is the difference between PPh 21, 23, and 26?",
        answer:
          "PPh 21 is employee income tax, PPh 23 is withholding on services/royalties, and PPh 26 is withholding for non-residents. Each has different rates and filing requirements.",
      },
    ],
  },
  property: {
    name: "Real Estate Services",
    slug: "property",
    tagline: "Secure property with legal clarity and guidance",
    description:
      "Navigate Indonesian property law with confidence. From due diligence to leasehold agreements, building permits to ownership structures — we protect your investment every step of the way.",
    icon: Home,
    bgColor: "bg-[var(--r19-wash)]",
    iconColor: "text-[var(--r19-copper)]",
    timeline: "Depends on transaction type and due diligence scope",
    documentsRequired: "Varies",
    validity: "Per transaction",
    packages: [
      {
        name: "Legal Due Diligence",
        description: "Complete property verification",
        price: "Contact",
        features: [
          "Certificate authenticity check",
          "Ownership history verification",
          "Zoning & land use compliance",
          "Encumbrance/lien search",
          "Detailed written report",
        ],
        popular: false,
      },
      {
        name: "Leasehold Agreement (Hak Sewa)",
        description: "Long-term rental contracts",
        price: "Contact",
        features: [
          "Contract drafting in English/Indonesian",
          "Terms negotiation support",
          "Notarization & legalization",
          "Underlying BPN title check (Hak Sewa is a notarial contract, not BPN-registered)",
          "Up to 25+25+25 year terms",
        ],
        popular: true,
      },
      {
        name: "PBG, SLF & PKKPR Permits",
        description: "Construction & spatial conformity permits",
        price: "Contact",
        features: [
          "Building approval (PBG) & occupancy certificate (SLF) via SIMBG",
          "Spatial conformity (PKKPR) & site plan approval",
          "Environmental compliance (AMDAL/UKL-UPL)",
          "Function worthiness renewal (SLF)",
          "Renovation permits",
        ],
        popular: false,
      },
      {
        name: "Ownership Structures (PT PMA)",
        description: "Foreign ownership solutions",
        price: "Contact",
        features: [
          "PT PMA for property holding",
          "Hak Guna Bangunan (HGB) rights",
          "Asset protection setup",
          "Tax-efficient structuring",
          "Succession planning",
        ],
        popular: false,
      },
    ],
    included: [
      "Property inspection coordination",
      "Legal document review",
      "Ownership & title verification",
      "Tax assessment review (PBB/BPHTB)",
      "Contract drafting/review",
      "Notary coordination",
      "Land office registration",
      "Post-transaction support",
    ],
    requirements: {
      documents: [
        "Property certificate copy (SHM/HGB/SHGB)",
        "Owner ID/company documents",
        "Tax payment receipts (PBB)",
        "Building approval (PBG) & SLF via SIMBG",
        "Site plan & location permit",
        "Buyer identification (passport/KTP)",
      ],
      eligibility: [
        "Foreigners can hold long-term leases (Hak Sewa, typically 25-30 years initial term plus notarized renewal clauses)",
        "PT PMA can hold HGB rights (30+20+30 up to 80 years under PP 18/2021 Art. 37)",
        "Hak Pakai available for eligible foreign residents",
        "Minimum property value thresholds apply for foreign residence titles",
      ],
    },
    faqs: [
      {
        question: "Can foreigners own property in Indonesia?",
        answer:
          "Foreigners cannot own freehold (Hak Milik) but can hold long-term leasehold contracts (Hak Sewa, typically 25-30 years initial term with notarized extension clauses), Hak Pakai (Right of Use, up to 80 years), or own building rights through a PT PMA holding HGB (up to 80 years total).",
      },
      {
        question: "What is Hak Guna Bangunan (HGB)?",
        answer:
          "HGB is a right to build and own structures on land. Under PP 18/2021 Art. 37, PT PMA companies can hold HGB for up to 80 years total (30 years initial grant + 20-year extension + 30-year renewal).",
      },
      {
        question: "Is nominee ownership safe?",
        answer:
          "No. A nominee agreement over land or over company shares is void by law (Law 5/1960 art. 26(2) and Law 25/2007 art. 33), and you can lose the whole investment. Use a PT PMA or a notarized lease.",
      },
      {
        question: "What is the difference between IMB and PBG?",
        answer:
          "IMB (Izin Mendirikan Bangunan) was abolished and replaced under PP 16/2021 by PBG (Persetujuan Bangunan Gedung) for construction approval and SLF (Sertifikat Laik Fungsi) for occupancy, processed via SIMBG alongside PKKPR spatial conformity.",
      },
    ],
  },
};
