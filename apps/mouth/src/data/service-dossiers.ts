export interface ServiceDossierStep {
  title: string;
  detail: string;
}

export interface ServiceComparisonTable {
  heading: string;
  caption: string;
  columns: readonly string[];
  rows: ReadonlyArray<readonly string[]>;
}

export interface ServiceOfficialSource {
  label: string;
  url: string;
  regulation: string;
  verifiedDate: string;
}

export interface ServiceLead {
  name: string;
  role: string;
  href: string;
}

export interface ServiceDossier {
  directAnswer: string;
  whoItIsFor: readonly string[];
  steps: readonly ServiceDossierStep[];
  comparison: ServiceComparisonTable;
  commonMistakes: readonly string[];
  officialSources: readonly ServiceOfficialSource[];
  responsibleLeads: readonly ServiceLead[];
  pillarGuides: ReadonlyArray<{ href: string; title: string }>;
}

export const SERVICE_DOSSIERS: Record<string, ServiceDossier> = {
  visa: {
    directAnswer:
      "Bali Zero handles Indonesian visit visas (C and D series), temporary stay permits (KITAS: E23 Working, E28A Investor, E33G Remote Worker, E33 Second Home, E33E/E33F Senior, E31 Family), extensions, and KITAP filings from our Kerobokan office. Every application is verified against current Direktorat Jenderal Imigrasi rules before submission, with live all-inclusive fees published in the ledger below.",
    whoItIsFor: [
      "Remote employees with an overseas employment contract seeking the 1-year E33G Remote Worker KITAS.",
      "PT PMA directors and shareholders qualifying for the 2-year E28A Investor KITAS or E23 Working KITAS.",
      "Retirees (age 55+) and long-term residents choosing between E33 Second Home (5 years) and E33E/E33F Senior routes.",
      "Spouses, children, and returning visitors needing E31 family permits, C1/D1/D2 visit visas, or clean onshore extensions.",
    ],
    steps: [
      {
        title: "Pathway & sponsor eligibility check",
        detail:
          "We confirm your legal visa index, passport validity (minimum 6 months; ideally covering the full permit period), and whether an offshore filing or onshore conversion fits your entry status.",
      },
      {
        title: "Document verification & sponsorship preparation",
        detail:
          "Our immigration team checks financial proofs, corporate sponsorship or RPTKA labor approval (for E23 Working KITAS), and required civil documents so immigration does not reject the file.",
      },
      {
        title: "Official e-Visa & immigration portal submission",
        detail:
          "We submit through evisa.imigrasi.go.id and manage official PNBP fee settlement, tracking each stage until e-Visa / e-ITAS issuance.",
      },
      {
        title: "Biometrics, SKTT & renewal calendar",
        detail:
          "After arrival or conversion, we coordinate local immigration biometrics, domicile registration (SKTT), and exit/extension reminders so you never risk overstay penalties.",
      },
    ],
    comparison: {
      heading: "Compare Major Indonesian Visa & KITAS Pathways",
      caption:
        "Regulatory overview by pathway. Current all-inclusive Bali Zero fees appear in the live Pricing Ledger above.",
      columns: [
        "Pathway",
        "Who It Fits",
        "Sponsor Required",
        "RPTKA Needed",
        "Typical Validity",
      ],
      rows: [
        [
          "C1 Tourism Visit Visa",
          "Tourists & holiday visitors (no local work; C6 covers social visits)",
          "Generally no local guarantor required (except stateless, non-national travel docs, or specified nationalities; optional agency filing)",
          "No",
          "60 days (extendable up to 180 days)",
        ],
        [
          "C2 Business Visit Visa",
          "Business meetings, conferences & site visits (no local employment)",
          "Generally no local guarantor required (except stateless, non-national travel docs, or specified nationalities); Indonesian business invitation/correspondence required (optional agency filing)",
          "No",
          "60 days (extendable up to 180 days)",
        ],
        [
          "D1 / D2 Multiple Entry",
          "Frequent tourists (D1) & business travelers (D2)",
          "Generally no local guarantor required for standard nationalities (D2 requires Indonesian business invitation; subject to nationality rules; optional agency filing)",
          "No",
          "1, 2, or 5 years (60 days/stay)",
        ],
        [
          "E33G Remote Worker KITAS",
          "Remote employees of an overseas company (USD 60,000+ annual income)",
          "No local guarantor required (optional agency filing)",
          "No",
          "1 year (extendable)",
        ],
        [
          "E28A Investor KITAS",
          "PT PMA shareholders with qualifying IDR 10 billion shareholding",
          "Sponsoring PT PMA",
          "Investor stay only; operational work / RPTKA checked case by case under UU 27/2026",
          "2 years (extendable)",
        ],
        [
          "E23 Working KITAS",
          "Foreign employees & specialists working in Indonesia",
          "Indonesian employer / PT PMA",
          "Yes (RPTKA required)",
          "Up to 1–2 years (per RPTKA)",
        ],
        [
          "E33 / E33E / E33F Second Home & Senior",
          "Long-term residents & retirees (age 55+ for E33E/E33F)",
          "Standalone (E33/E33E) or sponsor (E33F)",
          "No",
          "5 years (E33/E33E) or 1 year (E33F)",
        ],
      ],
    },
    commonMistakes: [
      "Relying on obsolete visa codes (B211A, C312, C313) that were replaced under Keputusan Menteri M.IP-08.GR.01.01/2025.",
      "Assuming an E33G Remote Worker KITAS permits invoicing Indonesian clients or exempts you from Indonesian 183-day tax residency checks.",
      "Applying with a passport that has under 6 months remaining or expires before the requested KITAS duration.",
      "Missing address/passport mutation filings or failing to file an Exit Permit Only (EPO) when changing sponsors or leaving permanently.",
    ],
    officialSources: [
      {
        label: "Directorate General of Immigration — Official e-Visa Portal",
        url: "https://evisa.imigrasi.go.id/",
        regulation: "Keputusan Menteri M.IP-08.GR.01.01/2025 (Visa Index List)",
        verifiedDate: "December 2026",
      },
      {
        label: "Directorate General of Immigration — Official e-Visa User Guide",
        url: "https://jogja.imigrasi.go.id/wp-content/uploads/2026/10/userguideevisa.pdf",
        regulation:
          "e-Visa Application & Guarantor Scope (C1, C2, D1, D2, E33G)",
        verifiedDate: "December 2026",
      },
      {
        label: "Ngurah Rai Immigration — E33G Remote Worker Guidance",
        url: "https://ngurahrai.imigrasi.go.id/edukasi-visa-e33g-rumah-kedua-bagi-pekerja-jarak-jauh/",
        regulation:
          "E33G Remote Worker Visa (no local guarantor required) & Permenkumham 22/2023 / 11/2024",
        verifiedDate: "December 2026",
      },
      {
        label: "JDIH / Peraturan Pemerintah — Foreign Manpower",
        url: "https://peraturan.go.id/",
        regulation:
          "UU 27/2026 (Manpower Protection & RPTKA) & PP 34/2021 (transitional)",
        verifiedDate: "January 2027",
      },
    ],
    responsibleLeads: [
      { name: "Zainal Abidin", role: "CEO & Founder", href: "/team" },
      { name: "Dian Purnomo", role: "Corporate Manager", href: "/team" },
    ],
    pillarGuides: [
      {
        href: "/visas/e33g-remote-worker-visa-guide",
        title:
          "E33G Remote Worker KITAS Guide: Requirements & 183-Day Tax Rule",
      },
      {
        href: "/visa/second-home",
        title:
          "E33 Second Home Visa Indonesia: Deposit, Property & Senior Routes",
      },
      {
        href: "/visas/investor-kitas-guide",
        title: "Investor KITAS (E28A): PT PMA Shareholding & Process",
      },
      {
        href: "/visas/kitas-extension-renewal-guide",
        title: "KITAS Extension & Renewal Timeline Guide",
      },
      {
        href: "/visas/indonesia-visa-timeline-comparison",
        title: "Indonesia Visa Processing Times Compared",
      },
    ],
  },
  company: {
    directAnswer:
      "Opening a foreign-owned company (PT PMA) in Bali requires at least two shareholders, a director and commissioner, verified KBLI 2025 business codes checked against national and Bali provincial restrictions, a notarized Deed of Establishment, Ministry of Law (AHU) approval, corporate NPWP, and OSS RBA risk-based licensing (NIB plus any required standard certificates or operational permits). Live fees are listed below.",
    whoItIsFor: [
      "Foreign founders launching a hospitality, F&B, consulting, tech, or services venture in Bali or across Indonesia.",
      "Investors acquiring Hak Guna Bangunan (HGB) commercial property rights through a compliant PT PMA structure.",
      "Existing PT PMA companies adding KBLI 2025 codes, updating deeds/shareholders, or obtaining SLHS hygiene and alcohol (SKPL/NPPBKC) permits.",
    ],
    steps: [
      {
        title: "3-Layer KBLI 2025 & Bali zoning check",
        detail:
          "Before signing any lease, we verify each 5-digit KBLI 2025 code across national foreign-ownership rules, Bali's 18-field provincial PMA OSS restrictions, and plot zoning (Pink/Yellow vs prohibited Green Zone).",
      },
      {
        title: "Company name reservation, Deed & AHU approval",
        detail:
          "Our registered notary drafts the Deed of Establishment (Akta Pendirian) and registers the entity with the Ministry of Law (SK Kemenkumham / AHU).",
      },
      {
        title: "Corporate NPWP & CoreTax activation",
        detail:
          "We obtain the corporate tax ID and configure director PIC credentials in DJP CoreTax so the company can legally issue invoices and file returns.",
      },
      {
        title: "OSS RBA licensing (NIB & risk-tier permits)",
        detail:
          "We issue the 13-digit NIB through oss.go.id and process required Standard Certificates (Sertifikat Standar), KKPR spatial conformity, or sectoral licenses under PP 28/2025.",
      },
      {
        title: "Operational permits, bank account & LKPM onboarding",
        detail:
          "We assist with corporate bank introduction, sector licenses (SLHS, SLS, SKPL/NPPBKC), BPJS employer registration, and quarterly LKPM investment reporting setup.",
      },
    ],
    comparison: {
      heading: "Compare Indonesian Business Entities for Foreign Founders",
      caption:
        "Capital and ownership rules citing BKPM Regulation 5/2025 as amended by Perka BKPM 7/2026 Art. 26, and BPS Regulation 7/2025 (KBLI 2025).",
      columns: [
        "Structure",
        "Foreign Ownership",
        "Capital / Investment Rule",
        "Local Revenue Allowed",
        "Investor KITAS Eligible",
      ],
      rows: [
        [
          "PT PMA (Foreign-Owned LLC)",
          "Up to 100% (subject to KBLI 2025 & Bali OSS rules)",
          "General rule: over IDR 10 billion investment plan per 5-digit KBLI per location excluding land and building — with sector-specific aggregation for F&B, wholesale, and construction, and land/building inclusion for specified property & accommodation activities (Perka BKPM 7/2026 Art. 26); IDR 2.5 billion minimum paid-up capital",
          "Yes — full commercial invoicing in Indonesia",
          "Yes (E28A with qualifying IDR 10 billion shareholding)",
        ],
        [
          "PT PMDN (Local Indonesian LLC)",
          "0% direct foreign shareholding (100% Indonesian citizens)",
          "Flexible (varies by business scale)",
          "Yes",
          "No (cannot sponsor Investor KITAS; nominee shares are illegal)",
        ],
        [
          "KPPA (Representative Office)",
          "100% foreign parent company",
          "No paid-up Indonesian capital required",
          "No — market research & liaison only",
          "Work permit only for Chief Representative (no Investor KITAS)",
        ],
      ],
    },
    commonMistakes: [
      "Signing a commercial villa or office lease in Bali before verifying whether your KBLI 2025 code falls under Bali's 18-sector OSS restriction (such as 70209, 56303, or 68111).",
      "Assuming an NIB alone completes licensing for Medium-High or High risk activities under PP 28/2025 (which require verified Sertifikat Standar, SLHS, or PBG/SLF).",
      "Using an illegal Indonesian nominee shareholder arrangement to bypass PT PMA capital or KBLI limits (void under Investment Law 25/2007 Art. 33).",
      "Forgetting mandatory quarterly LKPM investment reports on OSS even during pre-commercial preparation.",
    ],
    officialSources: [
      {
        label: "OSS RBA — Online Single Submission Portal (oss.go.id)",
        url: "https://oss.go.id/",
        regulation:
          "PP 28/2025 (Risk-Based Business Licensing replacing PP 5/2021)",
        verifiedDate: "December 2026",
      },
      {
        label: "BPK JDIH — Perka BKPM No. 7 Tahun 2026 (PDF)",
        url: "https://peraturan.bpk.go.id/Download/426840/Perka%20BKPM%20No%207%20Tahun%202026.pdf",
        regulation:
          "Perka BKPM 7/2026 Art. 26 amending BKPM Reg 5/2025 (PT PMA Investment & Paid-Up Capital Rules and Sector Exceptions)",
        verifiedDate: "December 2026",
      },
      {
        label: "Statistics Indonesia — KBLI 2025 (bps.go.id)",
        url: "https://www.bps.go.id/",
        regulation: "BPS Regulation 7/2025 (KBLI 2025 Classification)",
        verifiedDate: "December 2026",
      },
    ],
    responsibleLeads: [
      { name: "Adit", role: "Director", href: "/team" },
      { name: "Dian Purnomo", role: "Corporate Manager", href: "/team" },
    ],
    pillarGuides: [
      {
        href: "/business/pt-pma-cost-calculator",
        title: "PT PMA Setup Cost & Paid-Up Capital Planner (Interactive)",
      },
      {
        href: "/kbli/2020-to-2025",
        title: "KBLI 2020 to KBLI 2025 Conversion Table (BPS 7/2025 Crosswalk)",
      },
      {
        href: "/kbli/foreign-ownership-index",
        title:
          "KBLI 2025 Foreign-Ownership & BPS 2020 Crosswalk Index (1,559 Codes)",
      },
      {
        href: "/kbli",
        title: "KBLI 2025 Navigator: Check All 1,559 Codes & Foreign Ownership",
      },
      {
        href: "/business/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing",
        title:
          "PT PMA Cost in Indonesia & Bali: Setup, Capital & Ongoing Budget",
      },
      {
        href: "/business/is-nib-enough-bali-pma-risk-based-licensing-check",
        title: "Is NIB Enough in Bali? PP 28/2025 Risk-Based Licensing Check",
      },
      {
        href: "/business/bali-oss-restrictions-pma-kbli-before-lease",
        title:
          "Bali's 18-Sector PMA OSS Restrictions: Check KBLI Before Leasing",
      },
      {
        href: "/business/foreign-company-incorporation-steps",
        title: "PT PMA Registration Step-by-Step Guide",
      },
    ],
  },
  tax: {
    directAnswer:
      "Bali Zero's licensed tax team manages Indonesian CoreTax registration (16-digit NPWP and Director PIC setup), monthly withholding and VAT filings, annual personal and corporate SPT returns, quarterly LKPM investment reports, and BPJS compliance for expats and PT PMA companies in Bali. Live monthly and filing service fees are published below.",
    whoItIsFor: [
      "PT PMA directors and foreign founders needing monthly CoreTax compliance, bookkeeping, VAT (PPN), and annual corporate SPT filing.",
      "Expats and KITAS holders evaluating Indonesian tax residency under PER-23/PJ/2025 (>183 days or intent to reside) and Double Tax Treaties (P3B / Form DGT).",
      "Dormant or pre-operational PT PMA entities that must still file mandatory Nil monthly/annual SPT and quarterly LKPM reports to stay in good standing.",
    ],
    steps: [
      {
        title: "Tax residency & CoreTax status audit",
        detail:
          "We assess your SPDN vs SPLN status under PER-23/PJ/2025 and relevant tax treaties, verify 16-digit NPWP registration, and activate Director PIC credentials on coretaxdjp.pajak.go.id.",
      },
      {
        title: "Monthly transaction & withholding review",
        detail:
          "Each month we classify payroll (PPh 21), vendor/service withholdings (PPh 23/4(2)/26), and VAT (PPN if PKP-registered) and generate official DJP billing codes.",
      },
      {
        title: "Scheduled CoreTax & LKPM filings",
        detail:
          "We file monthly tax returns on DJP CoreTax according to each tax type's official deadline (including Nil filings when required) and submit quarterly LKPM reports via OSS.",
      },
      {
        title: "Annual SPT preparation & audit trail",
        detail:
          "We prepare and file Annual Personal SPT (within 3 months after tax year or partial tax year end — 31 March for calendar years) and Annual Corporate SPT (within 4 months after fiscal year or partial tax year end — 30 April for calendar years, PER-3/PJ/2026 Art. 3-4) electronically via CoreTax, with reconciled financial statements and tax receipts.",
      },
    ],
    comparison: {
      heading: "Indonesian Tax Obligations: Expat Individual vs PT PMA Company",
      caption:
        "Summary of statutory obligations citing DJP CoreTax, PER-23/PJ/2025, and PMK 112/2025. Exact rates depend on taxpayer status and current rules.",
      columns: [
        "Taxpayer Profile",
        "Residency / Trigger",
        "Core Filings",
        "Annual Deadline",
        "Key Portal",
      ],
      rows: [
        [
          "Resident Individual (SPDN)",
          "> 183 days in 12 months, domicile, or intent to reside (PER-23/PJ/2025; subject to DTA tie-breaker)",
          "16-digit NPWP + Annual Personal SPT (worldwide income & asset disclosure)",
          "3 months after tax/partial year end (31 March for calendar year)",
          "coretaxdjp.pajak.go.id",
        ],
        [
          "Non-Resident Individual (SPLN)",
          "Does not meet SPDN tests; earns Indonesian-source income",
          "Withholding via payer (PPh 26; treaty relief requires valid Form DGT under PMK 112/2025)",
          "Withheld at source",
          "coretaxdjp.pajak.go.id",
        ],
        [
          "PT PMA (Operational or Dormant)",
          "Indonesian corporate tax resident upon incorporation",
          "Monthly PPh 21/23/4(2)/25/26, PPN (if PKP), Annual Corporate SPT (even if Nil), Quarterly LKPM, BPJS",
          "4 months after fiscal/partial year end (30 April for calendar year)",
          "coretaxdjp.pajak.go.id + oss.go.id",
        ],
      ],
    },
    commonMistakes: [
      "Assuming a Remote Worker KITAS (E33G) or Second Home Visa automatically exempts you from Indonesian SPDN tax residency if you exceed 183 days.",
      "Skipping Nil monthly and annual SPT filings for a newly formed or non-trading PT PMA, triggering automatic late-filing fines and tax office warnings.",
      "Failing to activate the foreign director's PIC role in CoreTax, which blocks corporate e-Faktur and monthly SPT submission.",
      "Assuming new PT PMAs qualify for the 0.5% UMKM final tax regime (restricted under PP 20/2026 and corporate eligibility rules).",
    ],
    officialSources: [
      {
        label: "Directorate General of Taxes — CoreTax Portal (pajak.go.id)",
        url: "https://www.pajak.go.id/",
        regulation: "PER-23/PJ/2025 (SPDN/SPLN Tax Residency Determination)",
        verifiedDate: "December 2026",
      },
      {
        label: "DJP CoreTax Deadlines Reference (Coretaxpedia)",
        url: "https://www.pajak.go.id/coretaxpedia/batas-waktu-pelaporan-pembayaran",
        regulation: "CoreTax Payment & Reporting Schedules by Tax Type",
        verifiedDate: "December 2026",
      },
      {
        label: "Ministry of Finance JDIH — Double Tax Treaty Procedures (PMK 112/2025 PDF)",
        url: "https://jdih.kemenkeu.go.id/api/download/8830a44a-12f5-4717-84c0-fed0e6239bdf/2025pmkeuangan112.pdf",
        regulation:
          "PMK 112/2025 (Form DGT for WPLN & SKD SPDN / SKD WPDN for SPDN Residents), PMK 131/2024 (PPN/VAT) & PP 20/2026 (0.5% MSME Final Tax)",
        verifiedDate: "January 2027",
      },
      {
        label: "Ministry of Finance JDIH — SPT Filing & Processing (PER-3/PJ/2026)",
        url: "https://jdih.kemenkeu.go.id/dok/per-3pj2026",
        regulation:
          "PER-3/PJ/2026 (Annual & Partial-Year SPT Deadlines Art. 3-4, 2-Month Electronic Extension Art. 5-6, Mandatory CoreTax E-Filing Art. 7-8)",
        verifiedDate: "January 2027",
      },
      {
        label: "State Secretariat JDIH — National Health Insurance (Perpres 117/2026)",
        url: "https://jdih.setneg.go.id/detailperaturan?jns=PERPRES&no=117&thn=2026",
        regulation:
          "Perpres 117/2026 (BPJS Kesehatan — Foreign Workers >= 6 Months Art. 1(2), Employer Duty & Day-10 Payment Art. 10 & 125, Revoking Perpres 82/2018-59/2024)",
        verifiedDate: "January 2027",
      },
    ],
    responsibleLeads: [
      { name: "Ari", role: "Tax Responsible", href: "/team" },
      { name: "Zainal Abidin", role: "CEO & Founder", href: "/team" },
    ],
    pillarGuides: [
      {
        href: "/taxes/coretax-npwp16-vs-npwp15-foreigners",
        title: "CoreTax 16-Digit vs 15-Digit NPWP Guide for Foreigners",
      },
      {
        href: "/business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026",
        title: "Indonesia's 183-Day Tax Residency Rule & E33G Guide",
      },
      {
        href: "/taxes/double-tax-agreement-claiming-benefits",
        title:
          "Claiming Indonesian Double Tax Treaty (P3B / Form DGT) Benefits",
      },
      {
        href: "/taxes/npwp-foreigners-guide",
        title: "NPWP Registration for Foreigners in Indonesia",
      },
      {
        href: "/taxes/vat-ppn-guide",
        title: "Indonesia VAT (PPN) Under PMK 131/2024 & PKP Thresholds",
      },
      {
        href: "/taxes/183-day-calculator",
        title: "Indonesia 183-Day Tax Residency Calculator (UU PPh & PER-23/PJ/2025)",
      },
      {
        href: "/taxes/gap",
        title: "Tax Gap Analysis (in Indonesian): Audit Your Tax Posture",
      },
    ],
  },
  property: {
    directAnswer:
      "Foreigners cannot legally own freehold land (Hak Milik) in Indonesia. Legal property options in Bali are Leasehold (Hak Sewa), Right to Use (Hak Pakai), or Right to Build (HGB) held through a compliant PT PMA. Bali Zero performs independent BPN title verification, spatial zoning (RTRW/LP2B) audits, PBG/SLF permit checks, and notary contract review before you commit a deposit.",
    whoItIsFor: [
      "Foreign villa buyers and long-term lessees who want an independent legal audit (separate from the selling broker or developer) before paying a deposit.",
      "Investors structuring commercial hospitality or development land under a PT PMA holding HGB title.",
      "Property owners needing PBG (building approval) and SLF (occupancy certificate) verification via SIMBG and PKKPR spatial conformity.",
    ],
    steps: [
      {
        title: "Independent BPN land certificate & encumbrance check",
        detail:
          "We verify the original SHM/SHGB/SHP certificate directly against the National Land Agency (BPN) registry to confirm legal ownership, boundary coordinates, and zero mortgages or court disputes.",
      },
      {
        title: "Spatial zoning (RTRW / RDTR / LP2B) verification",
        detail:
          "We confirm whether the parcel sits in Tourism (Pink), Residential (Yellow), or prohibited Protected Agricultural / Green Zone (LP2B — where construction is a criminal offense under Bali Perda 4/2026).",
      },
      {
        title: "PBG, SLF, road access & tax clearance audit",
        detail:
          "We audit SIMBG building permits (PBG/SLF), legal notarized road access rights, and past PBB land tax receipts so the villa can be legally occupied or rented.",
      },
      {
        title: "Legal structure & PPAT notary contract review",
        detail:
          "We align the transaction with your goal — reviewing Hak Sewa extension, inheritance, and sublease clauses, or structuring a compliant PT PMA HGB transfer with an independent PPAT notary.",
      },
    ],
    comparison: {
      heading: "Legal Property Ownership Structures for Foreigners in Bali",
      caption:
        "Summary citing Basic Agrarian Law 5/1960 (UUPA), PP 18/2021, and Investment Law 25/2007.",
      columns: [
        "Structure",
        "Eligible Holder",
        "Maximum Legal Term",
        "Registered BPN Title",
        "Commercial Rental Viability",
      ],
      rows: [
        [
          "Hak Sewa (Leasehold)",
          "Foreign individual or company",
          "Contractual (commonly 25–30 years initial + notarized extension clause)",
          "No (notarized lease agreement)",
          "Subject to zoning, PBG/SLF & compliant operating license",
        ],
        [
          "Hak Pakai (Right to Use)",
          "Foreign individual with valid stay permit (subject to minimum price floors)",
          "Up to 80 years (30 + 20 + 30 years under PP 18/2021)",
          "Yes (SHP in foreigner's own name)",
          "Residential use only — not for commercial hotel/villa operation",
        ],
        [
          "HGB via PT PMA (Right to Build)",
          "Indonesian foreign-owned company (PT PMA)",
          "Up to 80 years (30 + 20 + 30 years under PP 18/2021 Art. 37)",
          "Yes (SHGB in PT PMA's name)",
          "Yes, with matching KBLI 2025, Pink Zone, PBG & SLF",
        ],
        [
          "Nominee Hak Milik",
          "ILLEGAL for foreigners",
          "Void by law (UUPA Art. 26(2) & Law 25/2007 Art. 33)",
          "Registered in Indonesian nominee's name only",
          "Unenforceable — high risk of total capital loss",
        ],
      ],
    },
    commonMistakes: [
      "Paying a non-refundable reservation deposit before verifying Green Zone / LP2B agricultural restrictions under Bali Perda 4/2026.",
      "Signing a side-agreement nominee Hak Milik arrangement — void and unenforceable under Indonesian agrarian and investment law.",
      "Buying a completed villa without verifying that PBG and SLF permits match the actual as-built structure and legal road access exists.",
      "Accepting vague leasehold renewal clauses without a fixed pricing formula or clear inheritance and subleasing rights.",
    ],
    officialSources: [
      {
        label: "JDIH / Peraturan Pemerintah — Land Rights & HGB",
        url: "https://peraturan.go.id/",
        regulation:
          "Law 5/1960 (UUPA) & PP 18/2021 Art. 37 (HGB & Hak Pakai up to 80 years)",
        verifiedDate: "December 2026",
      },
      {
        label: "Ministry of Public Works — Building Permits (SIMBG)",
        url: "https://simbg.pu.go.id/",
        regulation:
          "PP 16/2021 (PBG Building Approval & SLF Occupancy Certificate)",
        verifiedDate: "December 2026",
      },
      {
        label: "Bali Provincial Spatial & Agricultural Protection",
        url: "https://peraturan.go.id/",
        regulation:
          "Bali Perda 4/2026 (Protected Agricultural / LP2B Green Zone)",
        verifiedDate: "December 2026",
      },
    ],
    responsibleLeads: [
      { name: "Dian Purnomo", role: "Corporate Manager", href: "/team" },
      { name: "Zainal Abidin", role: "CEO & Founder", href: "/team" },
    ],
    pillarGuides: [
      {
        href: "/property/buying-property-bali-foreigners-guide",
        title:
          "Buying Property in Bali as a Foreigner: Hak Sewa vs HGB vs Hak Pakai",
      },
      {
        href: "/property/leasehold-vs-freehold",
        title: "Leasehold vs Freehold in Indonesia: Rights, Risks & Terms",
      },
      {
        href: "/property/property-due-diligence-bali",
        title: "Bali Property Due Diligence: BPN Title, Zoning & PBG Checklist",
      },
      {
        href: "/property/land-certificates-indonesia-guide",
        title:
          "Indonesian Land Certificates Explained: SHM, SHGB, SHP & SHMSRS",
      },
      {
        href: "/property/construction-costs-bali-2026",
        title: "Bali Villa Construction Costs & PBG Permit Breakdown",
      },
      {
        href: "/property/due-diligence-checklist",
        title: "Interactive 12-Point Bali Property Due-Diligence Checklist",
      },
      {
        href: "/property/eligibility",
        title: "Check Bali Plot Eligibility & Zoning Rules",
      },
    ],
  },
};
