import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { TAX_SERVICE_ALTERNATES } from "@/lib/seo/hreflang-alternates";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

export type TaxServiceLocale = "it" | "id";

const ORIGIN = "https://balizero.com";

export { TAX_SERVICE_ALTERNATES };

export const LIVE_TAX_SKUS = [
  { id: "npwp", category: "consultant_services", key: "NPWP Personal + Coretax Activation" },
  { id: "coretaxCo", category: "tax_accounting.standalone_services", key: "Coretax Activation — Company" },
  { id: "meeting", category: "tax_accounting.standalone_services", key: "Tax Meeting" },
  { id: "annualCompany", category: "tax_accounting.annual_standalone", key: "Annual Tax Company" },
] as const;

export const LIVE_TAX_NPWP_WITHOUT_KITAS_SKU = {
  category: "tax_accounting.standalone_services",
  key: "NPWP Personal + Coretax Activation (without KITAS)",
} as const;

type TaxSkuId = (typeof LIVE_TAX_SKUS)[number]["id"];

interface LocalizedTaxCopy {
  locale: TaxServiceLocale;
  ogLocale: string;
  metaTitle: string;
  metaDescription: string;
  eyebrow: string;
  h1: string;
  directAnswer: string;
  homeLabel: string;
  homeHref: string;
  crumbLabel: string;
  pricesHeading: string;
  pricesNote: string;
  skuLabels: Record<TaxSkuId, { label: string; sub: string }>;
  ctaLabel: string;
  englishLinkLabel: string;
  stepsHeading: string;
  steps: ReadonlyArray<{ title: string; detail: string }>;
  tableHeading: string;
  tableCols: readonly [string, string, string, string];
  tableRows: ReadonlyArray<readonly [string, string, string, string]>;
  mistakesHeading: string;
  mistakes: readonly string[];
  leadsHeading: string;
  leadsNote: string;
  faqHeading: string;
  faqs: ReadonlyArray<{ q: string; a: string }>;
  guidesHeading: string;
  guides: ReadonlyArray<{ href: string; label: string }>;
}

const COPY: Record<TaxServiceLocale, LocalizedTaxCopy> = {
  it: {
    locale: "it",
    ogLocale: "it_IT",
    metaTitle: "Tasse a Bali per Italiani & PT PMA | CoreTax | Bali Zero",
    metaDescription:
      "Consulenza fiscale in Indonesia per italiani e PT PMA a Bali: residenza >183 giorni PER-23/PJ/2025, NPWP CoreTax, SPT annuale e Trattato DTA.",
    eyebrow: "Bali Zero · Desk Fiscale Indonesia & Trattati DTA (Italiano)",
    h1: "Tasse a Bali per Residenti Italiani, Expat e PT PMA",
    directAnswer:
      "Il team fiscale autorizzato di Bali Zero gestisce lato Indonesia la registrazione NPWP a 16 cifre e attivazione CoreTax, le dichiarazioni mensili di ritenute e IVA (PPN), i modelli annuali SPT personali (entro 3 mesi dalla fine dell'anno fiscale — 31 marzo per anno solare) e societari PT PMA (entro 4 mesi dalla chiusura dell'esercizio — 30 aprile per anno solare, PER-3/PJ/2026 art. 4), i report trimestrali LKPM e la documentazione DTA / Form DGT (PMK 112/2025), coordinandosi con il tuo commercialista italiano per gli obblighi in Italia.",
    homeLabel: "Home Italia",
    homeHref: "/it",
    crumbLabel: "Consulenza Fiscale & CoreTax",
    pricesHeading: "Servizi Fiscali a Listino (Tariffe Live Bali Zero)",
    pricesNote: "Tariffe lette dal listino live Bali Zero; i pacchetti mensili di contabilità e dichiarazione variano in base al volume di transazioni della PT PMA.",
    skuLabels: {
      npwp: { label: "NPWP Personale + CoreTax (con KITAS)", sub: "Registrazione codice fiscale indonesiano a 16 cifre e accesso portale DJP per titolari KITAS" },
      coretaxCo: { label: "Attivazione CoreTax Aziendale (PT PMA)", sub: "Configurazione ruolo PIC del direttore e firma digitale DJP su coretaxdjp.pajak.go.id" },
      meeting: { label: "Consulenza Fiscale Dedicata (Tax Meeting)", sub: "Valutazione posizione SPDN/SPLN, convenzione Italia-Indonesia e obblighi PT PMA" },
      annualCompany: { label: "SPT Annuale Societaria PT PMA (Stand-alone)", sub: "Dichiarazione annuale PPh Badan su CoreTax (esclusa SPT personale del direttore)" },
    },
    ctaLabel: "Prenota Consulenza Fiscale su WhatsApp →",
    englishLinkLabel: "Catalogo fiscale completo in inglese (/services/tax)",
    stepsHeading: "Gestione Fiscale in Indonesia in 4 Fasi",
    steps: [
      { title: "1. Verifica residenza fiscale (PER-23/PJ/2025) e CoreTax", detail: "Analizziamo lo status SPDN vs SPLN (>183 giorni in 12 mesi, domicilio o intenzione di risiedere), i criteri tie-breaker del trattato Italia-Indonesia (DTA) e attiviamo NPWP e PIC su coretaxdjp.pajak.go.id." },
      { title: "2. Classificazione mensile ritenute e IVA (PPN)", detail: "Ogni mese classifichiamo buste paga (PPh 21), ritenute su fornitori/affitti/esteri (PPh 23, 4(2), 26) e IVA (PPN se PKP) emettendo i codici di pagamento ufficiali DJP." },
      { title: "3. Invio dichiarazioni CoreTax e report trimestrali LKPM", detail: "Depositiamo le dichiarazioni mensili nei termini ufficiali pubblicati dal DJP (incluse le dichiarazioni a zero) e trasmettiamo i report di investimento LKPM su OSS." },
      { title: "4. Dichiarazioni annuali SPT e fascicolo per il commercialista", detail: "Prepariamo SPT Personale (entro 3 mesi dalla fine dell'anno fiscale; 31 marzo per anno solare) e SPT Societaria (entro 4 mesi dalla chiusura dell'esercizio; 30 aprile per anno solare) con bilanci riconciliati e ricevute ufficiali utili al coordinamento con il tuo fiscalista italiano." },
    ],
    tableHeading: "Obblighi Fiscali in Indonesia: Privato Expat vs Società PT PMA",
    tableCols: ["Profilo Fiscale", "Criterio di Residenza / Innesco", "Adempimenti Principali", "Scadenza Annuale"],
    tableRows: [
      ["Residente Fiscale (SPDN)", "> 183 giorni in 12 mesi, domicilio o intenzione di risiedere (PER-23/PJ/2025; salve regole tie-breaker DTA)", "NPWP 16 cifre + SPT Annuale Personale (redditi mondiali e quadro patrimoniale) + SKD SPDN / SKD WPDN se richiesto", "3 mesi da fine anno fiscale (31 marzo per anno solare · coretaxdjp.pajak.go.id)"],
      ["Non Residente (SPLN)", "Non soddisfa i test SPDN; percepisce redditi di fonte indonesiana", "Ritenuta alla fonte PPh 26 (riduzione convenzionale DTA solo con Form DGT valido ex PMK 112/2025)", "Trattenuta alla fonte dal pagatore"],
      ["Società PT PMA (Attiva o Dormiente)", "Residente fiscale societaria in Indonesia dalla costituzione", "Ritenute mensili PPh 21/23/4(2)/25/26, PPN (se PKP), SPT Annuale (anche Nil), LKPM trimestrale, BPJS", "4 mesi da chiusura esercizio (30 aprile per anno solare · CoreTax + OSS)"],
    ],
    mistakesHeading: "Errori Fiscali Comuni di Expat e Investitori a Bali",
    mistakes: [
      "Credere che un KITAS Remote Worker (E33G) o un Second Home Visa esenti automaticamente dalla residenza fiscale SPDN se si superano i 183 giorni.",
      "Saltare le dichiarazioni mensili o annuali a zero (Nil) per una PT PMA nuova o non operativa, accumulando sanzioni automatiche del DJP.",
      "Non attivare il ruolo PIC del direttore straniero in CoreTax, bloccando l'emissione di e-Faktur e l'invio degli SPT aziendali.",
      "Presumere che una nuova PT PMA possa accedere al regime forfettario UMKM 0,5% (limitato ai sensi del PP 20/2026 e delle regole societarie).",
    ],
    leadsHeading: "Referenti del Desk Fiscale Bali Zero",
    leadsNote: "Verificato a gennaio 2027 · Fonti ufficiali: DJP CoreTax (pajak.go.id), PER-23/PJ/2025, PER-3/PJ/2026 (termini SPT), PMK 112/2025 (Form DGT / SKD SPDN / SKD WPDN), PMK 131/2024 (PPN), PP 20/2026. Per gli obblighi fiscali domestici in Italia (es. AIRE/TUIR) ci coordiniamo con il tuo commercialista italiano.",
    faqHeading: "Domande Frequenti su Tasse, CoreTax e Residenza Fiscale a Bali",
    faqs: [
      { q: "Quando scadono le dichiarazioni annuali dei redditi (SPT) in Indonesia?", a: "Ai sensi degli artt. 3–4 del PER-3/PJ/2026, la dichiarazione annuale personale (SPT Tahunan OP) scade entro 3 mesi dalla chiusura dell'anno fiscale o della frazione d'anno (Bagian Tahun Pajak — 31 marzo per anno solare), mentre la dichiarazione societaria (SPT Tahunan Badan) scade entro 4 mesi dalla chiusura dell'esercizio o della frazione d'anno (30 aprile per anno solare). Prima della scadenza è possibile richiedere su CoreTax una proroga elettronica fino a 2 mesi (artt. 5–6). Le scadenze mensili CoreTax seguono il calendario ufficiale DJP per singolo tributo." },
      { q: "Avere un KITAS rende automaticamente residente fiscale in Indonesia?", a: "No. La residenza fiscale indonesiana (SPDN) scatta con oltre 183 giorni di presenza in un periodo mobile di 12 mesi, domicilio in Indonesia o intenzione di risiedere (PER-23/PJ/2025), ferme restando le regole tie-breaker della Convenzione contro le doppie imposizioni applicabile." },
      { q: "Come funziona la tutela contro la doppia imposizione tra Italia e Indonesia?", a: "Sul lato indonesiano l'applicazione delle aliquote ridotte del trattato DTA (P3B) richiede la documentazione prevista dal PMK 112/2025 (Form DGT per i non residenti WPLN o certificato SKD SPDN / SKD WPDN per i residenti fiscali indonesiani). Verifichiamo i requisiti indonesiani in coordinamento con il tuo consulente italiano." },
      { q: "Qual è la differenza tra PPh 21, PPh 23 e PPh 26?", a: "PPh 21 riguarda le ritenute su stipendi e compensi del personale, PPh 23 le ritenute domestiche su servizi e royalty, mentre PPh 26 è la ritenuta sui pagamenti verso soggetti non residenti (salvo riduzione convenzionale DTA)." },
    ],
    guidesHeading: "Guide Fiscali e Strumenti CoreTax",
    guides: [
      { href: "/it/taxes/coretax-npwp16-vs-npwp15-foreigners", label: "Guida CoreTax: NPWP 16 Cifre vs 15 Cifre per Stranieri" },
      { href: "/it/taxes/double-tax-agreement-claiming-benefits", label: "Convenzioni contro le Doppie Imposizioni (DTA / Form DGT PMK 112/2025)" },
      { href: "/it/taxes/npwp-foreigners-guide", label: "Registrazione NPWP in Indonesia per Stranieri" },
      { href: "/it/taxes/vat-ppn-guide", label: "Guida IVA Indonesia (PPN) sotto PMK 131/2024 e Soglia PKP" },
      { href: "/taxes/183-day-calculator", label: "Calcolatore Interattivo Residenza Fiscale 183 Giorni (PER-23/PJ/2025)" },
      { href: "/taxes/gap", label: "Analisi Posizione Fiscale (Tax Gap Analysis)" },
    ],
  },
  id: {
    locale: "id",
    ogLocale: "id_ID",
    metaTitle: "Pajak Orang Asing & PT PMA Bali | CoreTax | Bali Zero",
    metaDescription:
      "Konsultan pajak WNA dan PT PMA di Bali: aktivasi NPWP 16 digit CoreTax, aturan 183 hari PER-23/PJ/2025, SPT Tahunan, P3B Form DGT & LKPM.",
    eyebrow: "Bali Zero · Konsultan Pajak WNA & Kepatuhan PT PMA",
    h1: "Pajak Orang Asing (WNA) & Kepatuhan CoreTax PT PMA di Bali",
    directAnswer:
      "Tim pajak berlisensi Bali Zero menangani pendaftaran NPWP 16 digit dan aktivasi CoreTax (termasuk akun PIC direktur), pelaporan pajak bulanan (PPh dan PPN), SPT Tahunan Pribadi (3 bulan setelah akhir tahun pajak — 31 Maret untuk tahun kalender) dan Badan PT PMA (4 bulan setelah akhir tahun buku — 30 April untuk tahun buku kalender, PER-3/PJ/2026 Pasal 4), laporan LKPM triwulanan, serta pemanfaatan P3B / Form DGT (PMK 112/2025) bagi WNA dan perusahaan PMA di Bali.",
    homeLabel: "Beranda Indonesia",
    homeHref: "/id",
    crumbLabel: "Layanan Pajak & CoreTax",
    pricesHeading: "Tarif Layanan Pajak Resmi (Katalog Live Bali Zero)",
    pricesNote: "Tarif diambil langsung dari katalog resmi Bali Zero; paket pembukuan dan pelaporan pajak bulanan PT PMA menyesuaikan jumlah transaksi perusahaan.",
    skuLabels: {
      npwp: { label: "NPWP Pribadi + CoreTax (dengan KITAS)", sub: "Pendaftaran NPWP 16 digit WNA dan aktivasi akun CoreTax DJP bagi pemegang KITAS" },
      coretaxCo: { label: "Aktivasi CoreTax Perusahaan (PT PMA)", sub: "Pengaturan peran PIC direksi dan akses pelaporan pada coretaxdjp.pajak.go.id" },
      meeting: { label: "Sesi Konsultasi Pajak (Tax Meeting)", sub: "Penilaian status SPDN/SPLN, pemanfaatan P3B, dan struktur kewajiban pajak PT PMA" },
      annualCompany: { label: "SPT Tahunan Badan PT PMA (Stand-alone)", sub: "Pelaporan tahunan PPh Badan via CoreTax (tidak termasuk SPT Tahunan pribadi direksi)" },
    },
    ctaLabel: "Konsultasi Pajak & CoreTax via WhatsApp →",
    englishLinkLabel: "Katalog pajak lengkap bahasa Inggris (/services/tax)",
    stepsHeading: "Alur Kepatuhan Pajak WNA & PT PMA dalam 4 Tahap",
    steps: [
      { title: "1. Audit status subjek pajak (PER-23/PJ/2025) & CoreTax", detail: "Kami meninjau status SPDN vs SPLN (>183 hari dalam 12 bulan, tempat tinggal, atau niat bertempat tinggal) beserta ketentuan P3B, lalu mengaktifkan NPWP 16 digit dan PIC direksi di coretaxdjp.pajak.go.id." },
      { title: "2. Klasifikasi pajak bulanan & bukti potong", detail: "Setiap bulan kami meninjau PPh 21 karyawan, pemotongan PPh 23/4(2)/26 atas jasa, sewa, atau pihak luar negeri, serta PPN (jika PKP) beserta kode billing resmi DJP." },
      { title: "3. Pelaporan CoreTax rutin & LKPM triwulanan", detail: "Pelaporan SPT Masa di CoreTax mengikuti jadwal resmi DJP per jenis pajak (termasuk lapor Nihil bila wajib) serta penyampaian LKPM triwulanan di OSS." },
      { title: "4. Penyusunan SPT Tahunan & arsip audit", detail: "Penyusunan dan pelaporan SPT Tahunan Orang Pribadi (3 bulan setelah akhir tahun pajak; 31 Maret untuk tahun kalender) serta SPT Tahunan Badan (4 bulan setelah akhir tahun buku; 30 April untuk tahun buku kalender) lengkap dengan laporan keuangan dan bukti penerimaan elektronik." },
    ],
    tableHeading: "Kewajiban Pajak di Indonesia: WNA Pribadi vs Perusahaan PT PMA",
    tableCols: ["Profil Wajib Pajak", "Kriteria / Pemicu", "Kewajiban Pelaporan Utama", "Batas Tahunan"],
    tableRows: [
      ["Subjek Pajak Dalam Negeri (SPDN)", "> 183 hari dalam 12 bulan, bertempat tinggal, atau berniat tinggal (PER-23/PJ/2025; memperhatikan P3B)", "NPWP 16 digit + SPT Tahunan OP (penghasilan global & daftar harta) + SKD SPDN / SKD WPDN bila diperlukan", "3 bulan setelah akhir tahun pajak (31 Maret u/ tahun kalender · coretaxdjp.pajak.go.id)"],
      ["Subjek Pajak Luar Negeri (SPLN)", "Tidak memenuhi syarat SPDN; memperoleh penghasilan dari Indonesia", "Pemotongan PPh 26 oleh pembayar (tarif P3B mensyaratkan Form DGT sah sesuai PMK 112/2025)", "Dipotong saat pembayaran"],
      ["PT PMA (Aktif maupun Dormant)", "Wajib Pajak Badan dalam negeri sejak pendirian", "PPh 21/23/4(2)/25/26 bulanan, PPN (jika PKP), SPT Tahunan Badan (termasuk Nihil), LKPM triwulanan, BPJS", "4 bulan setelah akhir tahun buku (30 April u/ tahun kalender · CoreTax + OSS)"],
    ],
    mistakesHeading: "Kesalahan Pajak Umum yang Sering Terjadi di Bali",
    mistakes: [
      "Mengira pemegang KITAS Remote Worker (E33G) atau Second Home Visa otomatis bebas status SPDN meski berada di Indonesia lebih dari 183 hari.",
      "Melewatkan pelaporan SPT bulanan atau tahunan Nihil untuk PT PMA baru atau belum bertransaksi sehingga terkena denda administrasi DJP.",
      "Belum mengaktifkan akses PIC direksi asing di CoreTax sehingga perusahaan tidak bisa menerbitkan e-Faktur maupun melaporkan SPT Masa.",
      "Menganggap PT PMA baru otomatis berhak memakai tarif PPh Final UMKM 0,5% (dibatasi ketentuan PP 20/2026 dan kriteria badan usaha).",
    ],
    leadsHeading: "Penanggung Jawab Tim Pajak Bali Zero",
    leadsNote: "Diverifikasi Januari 2027 · Sumber resmi: DJP CoreTax (pajak.go.id), PER-23/PJ/2025, PER-3/PJ/2026 (batas SPT), PMK 112/2025 (Form DGT & SKD SPDN / SKD WPDN), PMK 131/2024 (PPN), PP 20/2026.",
    faqHeading: "Pertanyaan Umum tentang Pajak Orang Asing & CoreTax di Bali",
    faqs: [
      { q: "Kapan batas waktu pelaporan SPT Tahunan di Indonesia?", a: "Sesuai Pasal 3–4 PER-3/PJ/2026, SPT Tahunan Orang Pribadi (OP) wajib dilaporkan paling lambat 3 bulan setelah akhir tahun pajak atau Bagian Tahun Pajak (31 Maret untuk tahun kalender), sedangkan SPT Tahunan Badan (PT PMA) paling lambat 4 bulan setelah akhir tahun buku atau Bagian Tahun Pajak (30 April untuk tahun buku kalender). Sebelum batas waktu berakhir, Wajib Pajak dapat mengajukan pemberitahuan perpanjangan elektronik hingga 2 bulan di CoreTax (Pasal 5–6). Batas pembayaran dan pelaporan bulanan di CoreTax mengikuti jadwal resmi DJP per jenis pajak." },
      { q: "Apakah memegang KITAS otomatis menjadikan WNA sebagai Wajib Pajak SPDN?", a: "Tidak otomatis. Status SPDN timbul jika WNA berada di Indonesia lebih dari 183 hari dalam jangka waktu 12 bulan, bertempat tinggal, atau berniat bertempat tinggal di Indonesia (PER-23/PJ/2025), dengan tetap memperhatikan aturan tie-breaker P3B yang berlaku." },
      { q: "Bagaimana cara memanfaatkan Persetujuan Penghindaran Pajak Berganda (P3B / DTA)?", a: "Sesuai PMK 112/2025, pemanfaatan tarif P3B oleh Wajib Pajak Luar Negeri memerlukan Form DGT yang valid, sedangkan Wajib Pajak SPDN dapat mengajukan Surat Keterangan Domisili (SKD SPDN / SKD WPDN) melalui CoreTax DJP." },
      { q: "Apa perbedaan PPh 21, PPh 23, dan PPh 26?", a: "PPh 21 adalah pajak atas penghasilan karyawan dan tenaga kerja, PPh 23 adalah pemotongan atas jasa atau royalti kepada pihak dalam negeri, dan PPh 26 adalah pemotongan atas pembayaran kepada subjek pajak luar negeri (kecuali tarif P3B berlaku)." },
    ],
    guidesHeading: "Panduan Pajak WNA, CoreTax & P3B",
    guides: [
      { href: "/id/taxes/coretax-npwp16-vs-npwp15-foreigners", label: "Panduan CoreTax: NPWP 16 Digit vs 15 Digit untuk WNA" },
      { href: "/id/taxes/double-tax-agreement-claiming-benefits", label: "Cara Klaim Manfaat P3B / Tax Treaty (Form DGT PMK 112/2025)" },
      { href: "/id/taxes/npwp-foreigners-guide", label: "Panduan Pendaftaran NPWP Orang Asing di Indonesia" },
      { href: "/id/taxes/vat-ppn-guide", label: "Panduan PPN Indonesia (PMK 131/2024) & Batasan PKP" },
      { href: "/taxes/183-day-calculator", label: "Kalkulator Interaktif Aturan 183 Hari SPDN (PER-23/PJ/2025)" },
      { href: "/taxes/gap", label: "Audit Kesenjangan Pajak (Tax Gap Analysis)" },
    ],
  },
};

export function buildLocalizedTaxMetadata(locale: TaxServiceLocale): Metadata {
  const c = COPY[locale];
  const url = TAX_SERVICE_ALTERNATES[locale];
  return {
    title: { absolute: c.metaTitle },
    description: c.metaDescription,
    alternates: { canonical: url, languages: { ...TAX_SERVICE_ALTERNATES } },
    openGraph: {
      type: "website", siteName: "Bali Zero", locale: c.ogLocale, title: c.metaTitle, description: c.metaDescription, url,
      images: [{ url: "/static/og-image.jpg", width: 1200, height: 630, alt: c.metaTitle }],
    },
    twitter: { card: "summary_large_image", site: "@balizero", creator: "@balizero", title: c.metaTitle, description: c.metaDescription },
  };
}

export function LocalizedTaxServicePage({ locale }: { locale: TaxServiceLocale }) {
  const c = COPY[locale];
  const pageUrl = TAX_SERVICE_ALTERNATES[locale];
  const withoutKitasPrice = getExactSnapshotPrice(
    LIVE_TAX_NPWP_WITHOUT_KITAS_SKU.category,
    LIVE_TAX_NPWP_WITHOUT_KITAS_SKU.key,
  );
  const livePrices = LIVE_TAX_SKUS.map((sku) => {
    const base = c.skuLabels[sku.id];
    const sub =
      sku.id === "npwp" && withoutKitasPrice
        ? locale === "it"
          ? `${base.sub} (senza KITAS: ${withoutKitasPrice} a listino)`
          : `${base.sub} (tanpa KITAS: ${withoutKitasPrice} sesuai katalog)`
        : base.sub;
    return {
      id: sku.id,
      price: getExactSnapshotPrice(sku.category, sku.key),
      label: base.label,
      sub,
    };
  }).filter((row): row is { id: TaxSkuId; price: string; label: string; sub: string } => Boolean(row.price));

  const waHref = buildWhatsAppLink("tax", locale === "it" ? "Ciao Bali Zero! Vorrei una consulenza fiscale per residenti italiani / PT PMA a Bali." : "Halo Bali Zero! Saya ingin konsultasi pajak WNA / CoreTax PT PMA di Bali.");

  const serviceJsonLd = {
    "@context": "https://schema.org", "@type": "Service", name: c.h1, description: c.metaDescription, url: pageUrl, inLanguage: locale,
    areaServed: [{ "@type": "AdministrativeArea", name: "Bali" }, { "@type": "Country", name: "Indonesia" }],
    provider: { "@type": "Organization", name: "PT BAYU BALI NOL (trading as Bali Zero)", url: ORIGIN },
  };
  const faqJsonLd = {
    "@context": "https://schema.org", "@type": "FAQPage",
    mainEntity: c.faqs.map((f) => ({ "@type": "Question", name: f.q, acceptedAnswer: { "@type": "Answer", text: f.a } })),
  };

  return (
    <article lang={locale} className="mx-auto max-w-4xl px-4 py-10 sm:px-6 sm:py-14 space-y-10">
      <ContentLangSync locale={locale} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(serviceJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(faqJsonLd) }} />
      <BreadcrumbJsonLd items={[{ name: c.homeLabel, url: `${ORIGIN}${c.homeHref}` }, { name: c.crumbLabel, url: pageUrl }]} />

      <header className="space-y-4">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--text-secondary)]">{c.eyebrow}</p>
        <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">{c.h1}</h1>
        <p className="text-base sm:text-lg leading-relaxed text-[var(--text-secondary)]">{c.directAnswer}</p>
        <div className="flex flex-wrap items-center gap-3 pt-1">
          <a href={waHref} target="_blank" rel="noopener noreferrer" className="rounded-xl bg-[#1a1a1a] px-5 py-2.5 text-sm font-semibold text-white hover:opacity-90">{c.ctaLabel}</a>
          <Link href="/services/tax" className="text-sm font-medium underline underline-offset-4">{c.englishLinkLabel}</Link>
        </div>
      </header>

      {livePrices.length > 0 && (
        <section aria-labelledby="tax-prices-heading" className="space-y-3">
          <h2 id="tax-prices-heading" className="text-xl font-bold">{c.pricesHeading}</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {livePrices.map((item) => (
              <div key={item.id} className="rounded-xl border border-[var(--border-default)] p-5">
                <p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">{item.label}</p>
                <p className="mt-1 text-2xl font-extrabold">{item.price}</p>
                <p className="mt-1.5 text-xs text-[var(--text-secondary)]">{item.sub}</p>
              </div>
            ))}
          </div>
          <p className="text-xs text-[var(--text-secondary)]">{c.pricesNote}</p>
        </section>
      )}

      <section aria-labelledby="steps-heading" className="space-y-3">
        <h2 id="steps-heading" className="text-xl font-bold">{c.stepsHeading}</h2>
        <ol className="space-y-2.5">
          {c.steps.map((s) => (
            <li key={s.title} className="rounded-xl border border-[var(--border-default)] p-4">
              <h3 className="text-base font-semibold">{s.title}</h3>
              <p className="mt-1 text-sm leading-relaxed text-[var(--text-secondary)]">{s.detail}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="table-heading" className="space-y-3">
        <h2 id="table-heading" className="text-xl font-bold">{c.tableHeading}</h2>
        <div className="overflow-x-auto rounded-xl border border-[var(--border-default)]">
          <table className="w-full text-left text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-default)]">
                {c.tableCols.map((col) => (<th key={col} scope="col" className="px-4 py-3 font-semibold">{col}</th>))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)]">
              {c.tableRows.map((r) => (
                <tr key={r[0]}><th scope="row" className="px-4 py-3 font-semibold">{r[0]}</th><td className="px-4 py-3">{r[1]}</td><td className="px-4 py-3">{r[2]}</td><td className="px-4 py-3">{r[3]}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="mistakes-heading" className="space-y-2">
        <h2 id="mistakes-heading" className="text-xl font-bold">{c.mistakesHeading}</h2>
        <ul className="list-disc pl-5 space-y-1.5 text-sm leading-relaxed">
          {c.mistakes.map((m) => (<li key={m}>{m}</li>))}
        </ul>
      </section>

      <section aria-labelledby="leads-heading" className="rounded-xl border border-[var(--border-default)] p-5 space-y-2 text-sm">
        <h2 id="leads-heading" className="text-base font-bold">{c.leadsHeading}</h2>
        <p><Link href="/team" className="font-semibold underline underline-offset-4">{locale === "it" ? "Bali Zero Tax & CoreTax Desk" : "Tim Pajak & CoreTax Bali Zero"}</Link> ({locale === "it" ? "Consulenza Fiscale & Contabilità · Kerobokan, Bali" : "Konsultasi Pajak & Akuntansi · Kerobokan, Bali"})</p>
        <p className="text-xs text-[var(--text-secondary)]">{c.leadsNote}</p>
      </section>

      <section aria-labelledby="faq-heading" className="space-y-4">
        <h2 id="faq-heading" className="text-xl font-bold">{c.faqHeading}</h2>
        <div className="space-y-3">
          {c.faqs.map((item) => (<div key={item.q} className="rounded-xl border border-[var(--border-default)] p-4"><h3 className="text-base font-semibold">{item.q}</h3><p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">{item.a}</p></div>))}
        </div>
      </section>

      <nav aria-label={c.guidesHeading} className="rounded-xl border border-[var(--border-default)] p-5 space-y-2 text-sm">
        <p className="font-semibold">{c.guidesHeading}</p>
        <ul className="list-disc pl-5 space-y-1">
          {c.guides.map((g) => (<li key={g.href}><Link href={g.href} className="underline underline-offset-4">{g.label}</Link></li>))}
        </ul>
      </nav>
    </article>
  );
}
