/**
 * Portal glossary — one file, one entry per term a client meets on the
 * portal. Each definition is plain English and at most 25 words
 * (`glossary.test.ts` holds that line). Rendered by `<Term>`.
 */

export const PORTAL_GLOSSARY = {
  KITAS:
    "Electronic limited stay permit (e-ITAS) to live in Indonesia, usually 1–2 years, or 5–10 years for Golden and Second Home visas.",
  KITAP:
    "Electronic permanent stay permit (e-ITAP) for long-term residents, issued for 5 years and renewable indefinitely with 5-year reporting.",
  LKPM: "Investment activity report (Laporan Kegiatan Penanaman Modal) a company files with the government through OSS, every quarter or half-year.",
  NPWP: "Indonesian tax identification number (Nomor Pokok Wajib Pajak) for a person or a company, needed to report and pay tax.",
  Vault:
    "Your secure document storage in this portal, where you and our team keep passports, permits and company papers.",
} as const;

export type PortalGlossaryTerm = keyof typeof PORTAL_GLOSSARY;

export const PORTAL_GLOSSARY_TERMS = Object.keys(
  PORTAL_GLOSSARY,
) as PortalGlossaryTerm[];
