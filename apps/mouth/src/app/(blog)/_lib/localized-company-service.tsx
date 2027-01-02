import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getKbliCtaPrices } from "@/lib/bali-zero-prices";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { COMPANY_SERVICE_ALTERNATES } from "@/lib/seo/hreflang-alternates";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

export type CompanyServiceLocale = "it" | "id";

const ORIGIN = "https://balizero.com";

export { COMPANY_SERVICE_ALTERNATES };

interface LocalizedCompanyCopy {
  locale: CompanyServiceLocale;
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
  ptPmaLabel: string;
  ptPmaSub: string;
  voLabel: string;
  voSub: string;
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

const COPY: Record<CompanyServiceLocale, LocalizedCompanyCopy> = {
  it: {
    locale: "it",
    ogLocale: "it_IT",
    metaTitle: "Aprire PT PMA a Bali | Costi, KBLI 2025 e OSS | Bali Zero",
    metaDescription:
      "Apri una PT PMA a Bali con team autorizzato: verifica KBLI 2025, capitale BKPM 7/2026, atto notarile, AHU, NPWP CoreTax e licenza NIB OSS RBA.",
    eyebrow: "Bali Zero · Costituzione Societaria PT PMA (Italiano)",
    h1: "Aprire una Società PT PMA a Bali e in Indonesia",
    directAnswer:
      "Per aprire una società a capitale estero (PT PMA) a Bali servono almeno due soci, un direttore e un commissario, codici KBLI 2025 verificati contro le restrizioni nazionali e provinciali di Bali, atto notarile (Akta Pendirian), approvazione del Ministero della Giustizia (AHU), NPWP aziendale su CoreTax e licenza OSS RBA (NIB e certificati di rischio PP 28/2025).",
    homeLabel: "Home Italia",
    homeHref: "/it",
    crumbLabel: "Aprire PT PMA a Bali",
    pricesHeading: "Tariffe Ufficiali di Costituzione (Listino Bali Zero)",
    ptPmaLabel: "Costituzione PT PMA Completa",
    ptPmaSub: "Atto notarile, SK AHU, NPWP aziendale, NIB OSS RBA e configurazione KBLI 2025",
    voLabel: "Ufficio Virtuale (Domicilio Legale Bali)",
    voSub: "Indirizzo commerciale per corrispondenza; per una PT PMA a Bali l'accettazione non è definita e va verificata per attività e indirizzo con OSS e DPMPTSP",
    ctaLabel: "Richiedi Consulenza PT PMA su WhatsApp →",
    englishLinkLabel: "Versione inglese completa (/services/company)",
    stepsHeading: "Procedura di Costituzione in 5 Fasi",
    steps: [
      { title: "1. Verifica KBLI 2025 e zonizzazione Bali", detail: "Controlliamo ogni codice KBLI 2025 (BPS 7/2025) su 3 livelli: quota estera nazionale (Perpres 10/2021 jo. 49/2021), lista delle 18 attività bloccate in OSS a Bali e conformità urbanistica (KKPR / Pink-Yellow vs Green Zone)." },
      { title: "2. Riserva nome, Atto Notarile e SK AHU", detail: "Il notaio registrato redige l'Akta Pendirian e ottiene il decreto di approvazione del Ministero della Giustizia (SK Kementerian Hukum / AHU)." },
      { title: "3. NPWP aziendale e attivazione CoreTax", detail: "Registriamo il codice fiscale societario e il PIC del direttore nel portale DJP CoreTax per fatturazione e adempimenti fiscali." },
      { title: "4. Licenze OSS RBA (NIB e permessi PP 28/2025)", detail: "Emettiamo il NIB a 13 cifre su oss.go.id e gestiamo Sertifikat Standar, KKPR o licenze settoriali secondo il livello di rischio." },
      { title: "5. Conto bancario, permessi operativi e LKPM", detail: "Supporto per apertura conto aziendale, permessi operativi (SLHS, PBG/SLF), registrazione BPJS datore di lavoro e report trimestrali LKPM." },
    ],
    tableHeading: "Confronto Strutture Societarie per Investitori Stranieri",
    tableCols: ["Struttura", "Proprietà Estera", "Capitale / Investimento", "Fatturazione e Investor KITAS"],
    tableRows: [
      ["PT PMA (SRL Estera)", "Fino al 100% (secondo KBLI 2025 e regole Bali)", "Regola generale: piano >10 mld IDR per KBLI 5 cifre/sede (esclusi terra/edifici salvo eccezioni art. 26 Perka BKPM 7/2026); capitale versato min. 2,5 mld IDR", "Fatturazione commerciale piena; idonea a Investor KITAS E28A (quota qualificata 10 mld IDR)"],
      ["PT PMDN (SRL Locale)", "0% diretta (100% cittadini indonesiani)", "Flessibile secondo scala d'impresa", "Fatturazione locale; NON sponsorizza Investor KITAS (accordi nominee nulli ex art. 33 UU 25/2007)"],
      ["KPPA (Ufficio di Rappresentanza)", "100% casa madre estera", "Nessun capitale versato in Indonesia", "Nessuna fatturazione diretta; solo ricerca di mercato e collegamento"],
    ],
    mistakesHeading: "Errori Comuni da Evitare a Bali",
    mistakes: [
      "Firmare l'affitto di una villa o ufficio prima di verificare se il codice KBLI 2025 rientra tra i 18 settori chiusi o soggetti a restrizione OSS a Bali.",
      "Credere che il solo NIB basti per attività a rischio Medio-Alto o Alto sotto PP 28/2025 (servono Sertifikat Standar verificato, SLHS o PBG/SLF).",
      "Usare un prestanome indonesiano (nominee) per aggirare i requisiti PT PMA: nullo per legge ai sensi dell'art. 33 della Legge sugli Investimenti 25/2007.",
      "Dimenticare il report trimestrale LKPM su OSS anche durante la fase pre-operativa.",
    ],
    leadsHeading: "Referenti Responsabili del Desk Corporate Bali Zero",
    leadsNote: "Verificato a dicembre 2026 · Fonti ufficiali: oss.go.id (PP 28/2025), Perka BKPM 7/2026 art. 26 (modifica BKPM 5/2025), bps.go.id (BPS 7/2025).",
    faqHeading: "Domande Frequenti sulla Costituzione PT PMA a Bali",
    faqs: [
      { q: "Qual è il capitale minimo versato e il piano di investimento per aprire una PT PMA?", a: "Secondo la normativa Permeninvest/BKPM 5/2025 modificata dal Perka BKPM 7/2026 art. 26, il capitale versato minimo alla costituzione è generalmente di 2,5 miliardi IDR, mentre l'impegno di investimento complessivo superiore a 10 miliardi IDR si applica per singolo codice KBLI a 5 cifre per sede di progetto (esclusi terreni ed edifici, fatte salve le eccezioni settoriali previste dall'art. 26)." },
      { q: "Un cittadino italiano può detenere il 100% delle quote di una PT PMA a Bali?", a: "Sì nei settori aperti al 100% dalla Lista Positiva degli Investimenti (Perpres 10/2021 jo. 49/2021) e non soggetti alle restrizioni provinciali OSS di Bali. Servono comunque almeno due soci (persone fisiche o società) e la verifica preventiva del codice KBLI 2025." },
      { q: "È legale aprire una società locale PT PMDN usando un socio prestanome (nominee)?", a: "No. Gli accordi nominee per aggirare i limiti di proprietà estera sono espressamente nulli ai sensi dell'art. 33 della Legge sugli Investimenti n. 25/2007 ed espongono l'investitore alla perdita legale del controllo societario e degli asset." },
      { q: "Una PT PMA permette di ottenere l'Investor KITAS (E28A)?", a: "Sì, a condizione che il socio estero detenga una partecipazione qualificata conforme ai requisiti vigenti (10 miliardi IDR per l'Investor KITAS E28A) e che la società mantenga i propri adempimenti OSS, CoreTax e LKPM in regola." },
    ],
    guidesHeading: "Guide Approfondite e Strumenti KBLI",
    guides: [
      { href: "/it/kbli", label: "Indice KBLI 2025 in Italiano (1.559 codici + regole Bali)" },
      { href: "/business/pt-pma-cost-calculator", label: "Calcolatore Costi e Capitale PT PMA (Perka BKPM 7/2026)" },
      { href: "/kbli/2020-to-2025", label: "Tabella Conversione KBLI 2020 → KBLI 2025 (BPS 7/2025)" },
      { href: "/it/business/setting-up-a-pt-pma-in-indonesia-what-foreign-investors-must-know", label: "Guida Completa PT PMA in Indonesia per Investitori Stranieri" },
      { href: "/it/services/visa", label: "Servizio Visa & Investor KITAS E28A" },
      { href: "/it/services/tax", label: "Desk Fiscale, NPWP, CoreTax e LKPM" },
    ],
  },
  id: {
    locale: "id",
    ogLocale: "id_ID",
    metaTitle: "Jasa Pendirian PT PMA Bali | KBLI 2025 & OSS | Bali Zero",
    metaDescription:
      "Jasa pendirian PT PMA di Bali oleh tim berlisensi: cek KBLI 2025, aturan modal BKPM 7/2026, akta notaris, SK AHU, NPWP CoreTax, dan NIB OSS RBA.",
    eyebrow: "Bali Zero · Jasa Pendirian Perusahaan PT PMA",
    h1: "Jasa Pendirian PT PMA & Perizinan Usaha di Bali",
    directAnswer:
      "Pendirian PT PMA (Perseroan Terbatas Penanaman Modal Asing) di Bali memerlukan minimal dua pemegang saham, direktur dan komisaris, kode KBLI 2025 yang terverifikasi terhadap pembatasan nasional dan provinsi Bali, akta notaris, SK Kementerian Hukum (AHU), NPWP badan di CoreTax, serta perizinan berbasis risiko OSS RBA (NIB dan Sertifikat Standar/Izin sesuai PP 28/2025).",
    homeLabel: "Beranda Indonesia",
    homeHref: "/id",
    crumbLabel: "Jasa Pendirian PT PMA",
    pricesHeading: "Tarif Resmi Pendirian PT PMA (Katalog Bali Zero)",
    ptPmaLabel: "Pendirian PT PMA Lengkap",
    ptPmaSub: "Akta pendirian notaris, SK AHU, NPWP badan, NIB OSS RBA, dan pemetaan KBLI 2025",
    voLabel: "Virtual Office (Alamat Legal Bali)",
    voSub: "Alamat bisnis untuk korespondensi; untuk domisili PT PMA di Bali penerimaannya belum pasti dan wajib dicek sesuai KBLI serta alamat pada OSS dan DPMPTSP",
    ctaLabel: "Konsultasi Pendirian PT PMA via WhatsApp →",
    englishLinkLabel: "English version (/services/company)",
    stepsHeading: "Tahapan Pendirian PT PMA dalam 5 Langkah",
    steps: [
      { title: "1. Audit KBLI 2025 & Zonasi Bali 3 Lapis", detail: "Sebelum menandatangani sewa lokasi, kami cek setiap kode KBLI 2025 (Peraturan BPS 7/2025) terhadap Daftar Positif Investasi, 18 bidang pembatasan OSS Bali, dan kesesuaian ruang (KKPR)." },
      { title: "2. Pemesanan Nama, Akta Notaris & SK AHU", detail: "Notaris terdaftar menyusun Akta Pendirian dan mengurus pengesahan badan hukum melalui Kementerian Hukum (SK AHU)." },
      { title: "3. NPWP Badan & Aktivasi CoreTax DJP", detail: "Registrasi NPWP perusahaan serta aktivasi akun PIC direktur di CoreTax agar perusahaan siap menerbitkan faktur dan melapor pajak." },
      { title: "4. Penerbitan NIB & Perizinan OSS RBA (PP 28/2025)", detail: "Penerbitan NIB 13 digit di oss.go.id beserta Sertifikat Standar, KKPR, atau Izin operasional sesuai tingkat risiko usaha." },
      { title: "5. Rekening Bank, Izin Operasional & LKPM", detail: "Pendampingan pembukaan rekening perusahaan, izin sektoral (SLHS, PBG/SLF), pendaftaran BPJS pemberi kerja, dan pelaporan LKPM triwulanan." },
    ],
    tableHeading: "Perbandingan Badan Usaha untuk Investor Asing di Indonesia",
    tableCols: ["Bentuk Usaha", "Kepemilikan Asing", "Aturan Modal & Investasi", "Pendapatan & KITAS Investor"],
    tableRows: [
      ["PT PMA", "Hingga 100% (mengikuti KBLI 2025 & aturan OSS Bali)", "Ketentuan umum: rencana investasi >Rp 10 miliar per KBLI 5 digit per lokasi di luar tanah/bangunan (dengan pengecualian sektor Pasal 26 Perka BKPM 7/2026); modal disetor min. Rp 2,5 miliar", "Bebas bertransaksi komersial; dapat mensponsori KITAS Investor E28A (saham kualifikasi Rp 10 miliar)"],
      ["PT PMDN (Lokal)", "0% saham asing langsung (100% WNI)", "Fleksibel sesuai skala usaha", "Transaksi lokal; tidak dapat mensponsori KITAS Investor (perjanjian nominee batal demi hukum — Pasal 33 UU 25/2007)"],
      ["KPPA (Kantor Perwakilan)", "100% perusahaan induk luar negeri", "Tanpa modal disetor di Indonesia", "Tidak boleh menghasilkan pendapatan lokal; khusus riset pasar & penghubung"],
    ],
    mistakesHeading: "Kesalahan Umum Pendirian PT PMA di Bali",
    mistakes: [
      "Menandatangani sewa lokasi atau vila sebelum memverifikasi apakah kode KBLI 2025 termasuk dalam 18 bidang usaha yang dibatasi OSS di Bali.",
      "Menganggap NIB saja sudah cukup untuk usaha berisiko Menengah Tinggi atau Tinggi menurut PP 28/2025 (wajib Sertifikat Standar terverifikasi, SLHS, atau PBG/SLF).",
      "Menggunakan perjanjian nominee WNI untuk menghindari aturan PT PMA (dilarang dan batal demi hukum menurut Pasal 33 UU 25/2007).",
      "Melewatkan kewajiban pelaporan LKPM triwulanan di OSS meskipun perusahaan masih dalam tahap konstruksi/persiapan.",
    ],
    leadsHeading: "Penanggung Jawab Tim Corporate Bali Zero",
    leadsNote: "Diverifikasi Desember 2026 · Sumber resmi: oss.go.id (PP 28/2025), Perka BKPM 7/2026 Pasal 26 (perubahan BKPM 5/2025), bps.go.id (Peraturan BPS 7/2025).",
    faqHeading: "Pertanyaan yang Sering Diajukan tentang Pendirian PT PMA",
    faqs: [
      { q: "Berapa modal disetor minimum dan rencana investasi PT PMA terbaru?", a: "Berdasarkan Permeninvest/BKPM 5/2025 sebagaimana diubah oleh Perka BKPM 7/2026 Pasal 26, modal ditempatkan dan disetor minimum PT PMA umumnya Rp 2,5 miliar pada saat pendirian, sedangkan nilai investasi lebih dari Rp 10 miliar berlaku per kode KBLI 5 digit per lokasi proyek di luar tanah dan bangunan (kecuali pengecualian sektor tertentu pada Pasal 26)." },
      { q: "Apakah investor asing bisa memiliki 100% saham PT PMA di Bali?", a: "Bisa untuk bidang usaha yang terbuka 100% menurut Daftar Positif Investasi (Perpres 10/2021 jo. 49/2021) dan tidak termasuk pembatasan OSS provinsi Bali. Perusahaan tetap membutuhkan minimal dua pemegang saham serta verifikasi kode KBLI 2025." },
      { q: "Apakah perjanjian nominee diperbolehkan untuk menghindari syarat PT PMA?", a: "Tidak. Pasal 33 UU Nomor 25 Tahun 2007 tentang Penanaman Modal menyatakan bahwa perjanjian dan/atau pernyataan kepemilikan saham untuk dan atas nama orang lain batal demi hukum." },
      { q: "Apakah PT PMA bisa langsung digunakan untuk mengurus KITAS Investor (E28A)?", a: "Bisa, sepanjang pemegang saham asing memiliki nilai kepemilikan saham sesuai ketentuan KITAS Investor E28A (Rp 10 miliar) dan perusahaan mematuhi pelaporan OSS, CoreTax, serta LKPM." },
    ],
    guidesHeading: "Panduan & Perangkat KBLI 2025",
    guides: [
      { href: "/id/kbli", label: "Cek KBLI 2025 & Indeks Kepemilikan Asing (1.559 Kode + Aturan Bali)" },
      { href: "/business/pt-pma-cost-calculator", label: "Kalkulator Biaya Pendirian & Modal Disetor PT PMA (BKPM 7/2026)" },
      { href: "/kbli/2020-to-2025", label: "Tabel Konversi KBLI 2020 ke KBLI 2025 (BPS 7/2025)" },
      { href: "/id/business/setting-up-a-pt-pma-in-indonesia-what-foreign-investors-must-know", label: "Panduan Lengkap Pendirian PT PMA untuk Investor Asing" },
      { href: "/id/services/visa", label: "Layanan Visa & KITAS Investor E28A" },
      { href: "/id/services/tax", label: "Layanan Pajak, NPWP, CoreTax & LKPM" },
    ],
  },
};

export function buildLocalizedCompanyMetadata(locale: CompanyServiceLocale): Metadata {
  const c = COPY[locale];
  const url = COMPANY_SERVICE_ALTERNATES[locale];
  return {
    title: { absolute: c.metaTitle },
    description: c.metaDescription,
    alternates: { canonical: url, languages: { ...COMPANY_SERVICE_ALTERNATES } },
    openGraph: {
      type: "website", siteName: "Bali Zero", locale: c.ogLocale, title: c.metaTitle, description: c.metaDescription, url,
      images: [{ url: "/static/og-image.jpg", width: 1200, height: 630, alt: c.metaTitle }],
    },
    twitter: { card: "summary_large_image", site: "@balizero", creator: "@balizero", title: c.metaTitle, description: c.metaDescription },
  };
}

export function LocalizedCompanyServicePage({ locale }: { locale: CompanyServiceLocale }) {
  const c = COPY[locale];
  const pageUrl = COMPANY_SERVICE_ALTERNATES[locale];
  const prices = getKbliCtaPrices();
  const waHref = buildWhatsAppLink("kbli", locale === "it" ? "Ciao Bali Zero! Vorrei una consulenza per aprire una PT PMA a Bali." : "Halo Bali Zero! Saya ingin konsultasi pendirian PT PMA di Bali.");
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
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--foreground-muted,var(--text-secondary))]">{c.eyebrow}</p>
        <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">{c.h1}</h1>
        <p className="text-base sm:text-lg leading-relaxed text-[var(--foreground-secondary,var(--text-secondary))]">{c.directAnswer}</p>
        <div className="flex flex-wrap items-center gap-3 pt-1">
          <a href={waHref} target="_blank" rel="noopener noreferrer" className="rounded-xl bg-[var(--text-primary,#1a1a1a)] px-5 py-2.5 text-sm font-semibold text-white hover:opacity-90">{c.ctaLabel}</a>
          <Link href="/services/company" className="text-sm font-medium underline underline-offset-4">{c.englishLinkLabel}</Link>
        </div>
      </header>

      {(prices.ptPma || prices.virtualOffice) && (
        <section aria-labelledby="prices-heading" className="space-y-3">
          <h2 id="prices-heading" className="text-xl font-bold">{c.pricesHeading}</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {prices.ptPma && (
              <div className="rounded-xl border border-[var(--border)] p-5">
                <p className="text-xs font-semibold uppercase tracking-wider text-[var(--foreground-muted,var(--text-secondary))]">{c.ptPmaLabel}</p>
                <p className="mt-1 text-2xl font-extrabold">{prices.ptPma}</p>
                <p className="mt-1.5 text-xs text-[var(--foreground-secondary,var(--text-secondary))]">{c.ptPmaSub}</p>
              </div>
            )}
            {prices.virtualOffice && (
              <div className="rounded-xl border border-[var(--border)] p-5">
                <p className="text-xs font-semibold uppercase tracking-wider text-[var(--foreground-muted,var(--text-secondary))]">{c.voLabel}</p>
                <p className="mt-1 text-2xl font-extrabold">{prices.virtualOffice}</p>
                <p className="mt-1.5 text-xs text-[var(--foreground-secondary,var(--text-secondary))]">{c.voSub}</p>
              </div>
            )}
          </div>
        </section>
      )}

      <section aria-labelledby="steps-heading" className="space-y-3">
        <h2 id="steps-heading" className="text-xl font-bold">{c.stepsHeading}</h2>
        <ol className="space-y-2.5">
          {c.steps.map((s) => (
            <li key={s.title} className="rounded-xl border border-[var(--border)] p-4">
              <h3 className="text-base font-semibold">{s.title}</h3>
              <p className="mt-1 text-sm leading-relaxed text-[var(--foreground-secondary,var(--text-secondary))]">{s.detail}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="table-heading" className="space-y-3">
        <h2 id="table-heading" className="text-xl font-bold">{c.tableHeading}</h2>
        <div className="overflow-x-auto rounded-xl border border-[var(--border)]">
          <table className="w-full text-left text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border)]">
                {c.tableCols.map((col) => (<th key={col} scope="col" className="px-4 py-3 font-semibold">{col}</th>))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {c.tableRows.map((row) => (
                <tr key={row[0]}>
                  <th scope="row" className="px-4 py-3 font-semibold">{row[0]}</th>
                  <td className="px-4 py-3">{row[1]}</td>
                  <td className="px-4 py-3">{row[2]}</td>
                  <td className="px-4 py-3">{row[3]}</td>
                </tr>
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

      <section aria-labelledby="leads-heading" className="rounded-xl border border-[var(--border)] p-5 space-y-2 text-sm">
        <h2 id="leads-heading" className="text-base font-bold">{c.leadsHeading}</h2>
        <p>
          <Link href="/team" className="font-semibold underline underline-offset-4">Adit</Link> (Director) ·{" "}
          <Link href="/team" className="font-semibold underline underline-offset-4">Dian Purnomo</Link> (Corporate Manager)
        </p>
        <p className="text-xs text-[var(--foreground-muted,var(--text-secondary))]">{c.leadsNote}</p>
      </section>

      <section aria-labelledby="faq-heading" className="space-y-4">
        <h2 id="faq-heading" className="text-xl font-bold">{c.faqHeading}</h2>
        <div className="space-y-3">
          {c.faqs.map((item) => (
            <div key={item.q} className="rounded-xl border border-[var(--border)] p-4">
              <h3 className="text-base font-semibold">{item.q}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--foreground-secondary,var(--text-secondary))]">{item.a}</p>
            </div>
          ))}
        </div>
      </section>

      <nav aria-label={c.guidesHeading} className="rounded-xl border border-[var(--border)] p-5 space-y-2 text-sm">
        <p className="font-semibold">{c.guidesHeading}</p>
        <ul className="list-disc pl-5 space-y-1">
          {c.guides.map((g) => (<li key={g.href}><Link href={g.href} className="underline underline-offset-4">{g.label}</Link></li>))}
        </ul>
      </nav>
    </article>
  );
}
