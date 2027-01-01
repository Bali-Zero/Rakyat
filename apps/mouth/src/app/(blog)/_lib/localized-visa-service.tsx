import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

import { VISA_SERVICE_ALTERNATES } from "@/lib/seo/hreflang-alternates";

export type VisaServiceLocale = "it" | "id";

const ORIGIN = "https://balizero.com";

export { VISA_SERVICE_ALTERNATES };

export const LIVE_VISA_SKUS = [
  { id: "c1", category: "single_entry_visas", key: "C1 Tourism" },
  { id: "d1", category: "multiple_entry_visas", key: "D1 Tourism (1 Year)" },
  { id: "e33g", category: "kitas_permits", key: "E33G Remote Worker (Offshore)" },
  { id: "e28a", category: "kitas_permits", key: "Investor KITAS 2 Years (Offshore)" },
  { id: "e23", category: "kitas_permits", key: "Working KITAS (Offshore)" },
  { id: "e33", category: "kitas_permits", key: "E33 Second Home (5 Years)" },
] as const;

type VisaSkuId = (typeof LIVE_VISA_SKUS)[number]["id"];

interface LocalizedVisaCopy {
  locale: VisaServiceLocale;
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
  skuLabels: Record<VisaSkuId, { label: string; sub: string }>;
  ctaLabel: string;
  englishLinkLabel: string;
  stepsHeading: string;
  steps: ReadonlyArray<{ title: string; detail: string }>;
  tableHeading: string;
  tableCols: readonly [string, string, string, string];
  tableRows: ReadonlyArray<readonly [string, string, string, string]>;
  e31Heading: string;
  e31Intro: string;
  e31Tiers: ReadonlyArray<{ code: string; title: string; rule: string }>;
  mistakesHeading: string;
  mistakes: readonly string[];
  leadsHeading: string;
  leadsTeamLabel: string;
  leadsRoleLabel: string;
  leadsNote: string;
  faqHeading: string;
  faqs: ReadonlyArray<{ q: string; a: string }>;
  guidesHeading: string;
  guides: ReadonlyArray<{ href: string; label: string }>;
}

const COPY: Record<VisaServiceLocale, LocalizedVisaCopy> = {
  it: {
    locale: "it",
    ogLocale: "it_IT",
    metaTitle: "Visto Bali e KITAS | Agenzia Visti Indonesia | Bali Zero",
    metaDescription:
      "Visti Indonesia e KITAS a Bali con team indonesiano autorizzato: C1, D1/D2, Remote Worker E33G, Investor E28A, Working E23, Second Home E33 e KITAP.",
    eyebrow: "Bali Zero · Visti & Immigrazione Indonesia (Italiano)",
    h1: "Visto Bali e KITAS: Agenzia Visti e Immigrazione in Indonesia",
    directAnswer:
      "Bali Zero gestisce dal proprio ufficio di Kerobokan visti turistici e business per l'Indonesia (serie C e D), permessi di soggiorno KITAS (E33G Remote Worker, E28A Investor, E23 Lavoro, E33 Second Home, E33E/E33F Senior, E31 Famiglia), estensioni e KITAP. Ogni pratica viene verificata sulle regole vigenti della Direktorat Jenderal Imigrasi (evisa.imigrasi.go.id) prima dell'invio.",
    homeLabel: "Home Italia",
    homeHref: "/it",
    crumbLabel: "Visto Bali e KITAS",
    pricesHeading: "Tariffe Ufficiali Visti e KITAS (Listino Live Bali Zero)",
    pricesNote: "Importi letti dallo snapshot ufficiale del listino Bali Zero attivo; eventuali variazioni normative o di conversione onshore sono confermate nel preventivo.",
    skuLabels: {
      c1: { label: "C1 Turismo (60 giorni)", sub: "Estendibile fino a 180 giorni; senza lavoro locale" },
      d1: { label: "D1 Multi-Ingresso (1 Anno)", sub: "Fino a 60 giorni per soggiorno; ingressi multipli" },
      e33g: { label: "E33G Remote Worker (Offshore)", sub: "KITAS 1 anno per dipendenti di aziende estere (reddito USD 60.000+)" },
      e28a: { label: "E28A Investor KITAS 2 Anni (Offshore)", sub: "Per soci PT PMA con quota qualificata di 10 mld IDR" },
      e23: { label: "E23 Working KITAS (Offshore)", sub: "Per lavoratori stranieri in Indonesia con approvazione RPTKA" },
      e33: { label: "E33 Second Home (5 Anni)", sub: "Residenza a lungo termine con deposito USD 130.000 o immobile idoneo" },
    },
    ctaLabel: "Richiedi Consulenza Visto o KITAS su WhatsApp →",
    englishLinkLabel: "Catalogo completo in inglese (/services/visa)",
    stepsHeading: "Procedura di Richiesta in 4 Fasi",
    steps: [
      { title: "1. Verifica percorso, passaporto e idoneità sponsor", detail: "Confermiamo l'indice visto corretto (Kepmen M.IP-08.GR.01.01/2025), la validità del passaporto (minimo 6 mesi; idealmente l'intera durata del permesso) e la scelta offshore o onshore." },
      { title: "2. Controllo documenti e preparazione sponsor / RPTKA", detail: "Il team immigrazione verifica estratti conto, lettera di sponsorizzazione societaria o approvazione RPTKA (per E23 Working KITAS) e documenti anagrafici prima dell'invio." },
      { title: "3. Invio ufficiale su evisa.imigrasi.go.id e pagamento PNBP", detail: "Depositiamo la domanda sul portale ufficiale evisa.imigrasi.go.id gestendo il versamento delle tasse governative PNBP fino all'emissione di e-Visa o e-ITAS." },
      { title: "4. Biometria in immigrazione, SKTT e promemoria rinnovi", detail: "Dopo l'ingresso o la conversione coordiniamo la biometria locale, la registrazione di domicilio (SKTT) e il calendario estensioni per evitare sanzioni di overstay." },
    ],
    tableHeading: "Confronto Principali Visti e KITAS in Indonesia",
    tableCols: ["Percorso", "A Chi È Adatto", "Sponsor & RPTKA", "Validità Tipica"],
    tableRows: [
      ["C1 / C2 Visit Visa", "Turismo (C1) o riunioni/conferenze aziendali (C2), senza impiego locale", "Nessun garante locale per nazionalità standard (invito aziendale per C2); no RPTKA", "60 giorni (estendibile fino a 180 giorni)"],
      ["D1 / D2 Multiple Entry", "Viaggiatori frequenti turismo (D1) o business (D2)", "Nessun garante locale per nazionalità standard (invito per D2); no RPTKA", "1, 2 o 5 anni (60 giorni/soggiorno)"],
      ["E33G Remote Worker KITAS", "Lavoratori da remoto per datore estero (reddito annuo USD 60.000+)", "Nessun garante locale obbligatorio; no RPTKA", "1 anno (estendibile)"],
      ["E28A Investor KITAS", "Soci PT PMA con partecipazione qualificata da 10 mld IDR", "PT PMA sponsor; soggiorno investitore distinto dall'impiego operativo subordinato verificato ai sensi della UU 27/2026 (RPTKA)", "2 anni (estendibile)"],
      ["E23 Working KITAS", "Dipendenti e specialisti stranieri assunti in Indonesia", "Datore di lavoro / PT PMA; RPTKA obbligatorio (UU 27/2026)", "Fino a 1–2 anni (secondo RPTKA)"],
      ["E31 Famiglia (E31A / E31C / E31D / E31B / E31E)", "Coniugi di cittadini indonesiani (E31A), figli legati a matrimonio misto (E31C/E31D) e altri familiari a carico (E31B/E31E)", "Tre regimi distinti (UU 6/2011 art. 52(f) & 61; UU 27/2026 art. 62(4) e 63)", "1–2 anni (estendibile)"],
      ["E33 / E33E / E33F Second Home & Senior", "Residenti a lungo termine e pensionati (età 55+ per E33E/E33F)", "Autonomo (E33/E33E) o sponsor (E33F); no RPTKA", "5 anni (E33/E33E) o 1 anno (E33F)"],
    ],
    e31Heading: "KITAS Famiglia (Serie E31): Soggiorno vs Autorizzazione al Lavoro",
    e31Intro:
      "Il diritto al soggiorno familiare e il diritto di lavorare in Indonesia seguono tre regimi di legge distinti da verificare separatamente prima di svolgere qualsiasi attività:",
    e31Tiers: [
      {
        code: "E31A — Coniuge straniero di cittadino indonesiano (WNI)",
        title: "Soggiorno e attività familiare (UU 6/2011 art. 61)",
        rule: "Autorizza il soggiorno sotto responsabilità del coniuge indonesiano (Penanggung Jawab, UU 6/2011 art. 52(e)) e l'attività lavorativa o commerciale per il sostentamento della famiglia (UU 6/2011 art. 61). L'esenzione legale RPTKA si applica dopo 5 anni di matrimonio legalmente registrato (UU 27/2026 art. 62(4)).",
      },
      {
        code: "E31C / E31D — Figlio di matrimonio misto legale (E31C) o figlio del coniuge straniero sposato con WNI (E31D)",
        title: "Soggiorno (art. 52(f)) e attività familiare (art. 61 UU 6/2011); art. 63 UU 27/2026 riservato a E31C",
        rule: "Il soggiorno si fonda sull'art. 52(f) della UU 6/2011 e l'attività per il sostentamento familiare sull'art. 61 sia per E31C sia per E31D. Il percorso dedicato di lavoro subordinato locale tramite piano speciale e approvazione (UU 27/2026 art. 63) riguarda invece specificamente i figli nati da matrimonio legale WNA–WNI (E31C): lo status E31D da solo non apre automaticamente l'art. 63 e richiede la verifica dei requisiti di legge o un'autorizzazione al lavoro distinta.",
      },
      {
        code: "E31B / E31E & altri familiari a carico (dipendenti di titolare straniero di KITAS senza vincolo WNI, o genitori)",
        title: "Solo soggiorno — nessuna autorizzazione al lavoro locale",
        rule: "Conferisce esclusivamente il diritto di soggiorno familiare. Qualsiasi impiego o attività lavorativa locale richiede un visto di lavoro e un'autorizzazione separati (RPTKA / E23).",
      },
    ],
    mistakesHeading: "Errori Comuni da Evitare con Visti e KITAS",
    mistakes: [
      "Fare riferimento a codici visto obsoleti (B211A, C312, C313), sostituiti dal Decreto M.IP-08.GR.01.01/2025.",
      "Pensare che il KITAS Remote Worker E33G permetta di fatturare a clienti indonesiani o esenti dalla verifica di residenza fiscale dei 183 giorni.",
      "Richiedere un KITAS con passaporto in scadenza prima del termine del permesso o con meno di 6 mesi residui.",
      "Dimenticare la comunicazione di cambio indirizzo/passaporto o l'Exit Permit Only (EPO) al cambio sponsor o alla partenza definitiva.",
    ],
    leadsHeading: "Desk Immigrazione Responsabile Bali Zero",
    leadsTeamLabel: "Bali Zero Immigration & Visa Desk",
    leadsRoleLabel: "Direzione & Corporate Compliance · Kerobokan, Bali",
    leadsNote: "Verificato a gennaio 2027 · Fonti ufficiali: evisa.imigrasi.go.id (Kepmen M.IP-08.GR.01.01/2025), UU 6/2011 art. 52 & 61 (mod. UU 63/2024), Permenkumham 22/2023 jo. 11/2024, UU 27/2026 (RPTKA, art. 62–63), ngurahrai.imigrasi.go.id.",
    faqHeading: "Domande Frequenti su Visti e KITAS a Bali",
    faqs: [
      { q: "Quanto tempo richiede l'emissione di un visto o KITAS?", a: "Secondo le nostre stime operative a documentazione completa, la maggior parte dei visti e KITAS delle serie C, D ed E richiede circa 7-10 giorni lavorativi (la verifica ufficiale dell'e-Visa richiede in genere circa 5 giorni lavorativi dopo il deposito completo). Il Working KITAS (E23) e l'Impresariat richiedono in genere 4-6 settimane per l'approvazione RPTKA." },
      { q: "Qual è la differenza tra richiesta offshore e onshore?", a: "Offshore significa presentare domanda fuori dall'Indonesia prima dell'arrivo; onshore significa convertire lo status mentre si è già in Indonesia con un altro visto. Sono servizi distinti a listino con tariffe e tempistiche dedicate." },
      { q: "Serve il permesso di lavoro (RPTKA) per tutti i KITAS, inclusi Investor (E28A) e Famiglia (E31)?", a: "No, il quadro RPTKA (UU 27/2026) varia per permesso e attività. Il Working KITAS (E23) richiede sempre un RPTKA approvato; E33G Remote Worker ed E33/E33E/E33F non autorizzano impiego locale in Indonesia. Per l'Investor KITAS (E28A), il soggiorno investitore è distinto dall'impiego operativo subordinato soggetto a verifica RPTKA. Per la serie famiglia E31 vigono tre regimi: coniuge di cittadino indonesiano (E31A) con diritto di attività familiare (UU 6/2011 art. 61) ed esenzione RPTKA dopo 5 anni di matrimonio legale (UU 27/2026 art. 62(4)); figlio di matrimonio misto legale (E31C) o figlio del coniuge straniero sposato con WNI (E31D) coperto in soggiorno dall'art. 52(f) e in attività familiare dall'art. 61 UU 6/2011 — il percorso dedicato di lavoro locale tramite piano speciale e approvazione (UU 27/2026 art. 63) riguarda specificamente i figli nati da matrimonio legale WNA–WNI (E31C), mentre lo status E31D da solo non apre automaticamente l'art. 63 e richiede verifica dei requisiti o un'autorizzazione al lavoro distinta; altri familiari a carico (E31B/E31E o genitori) solo soggiorno, con obbligo di permesso di lavoro separato per ogni impiego locale." },
      { q: "Come si arriva alla residenza permanente (KITAP)?", a: "Non tutti i KITAS danno accesso al KITAP. Dopo almeno 3 anni consecutivi dal primo KITAS è aperto a dirigenti apicali, religiosi, investitori con quote di almeno 15 miliardi IDR e titolari Second Home. Il ricongiungimento familiare non richiede i 3 anni ma per il coniuge di cittadino indonesiano servono 2 anni di matrimonio. Sono richiesti la Dichiarazione di integrazione (Pernyataan Integrasi) e l'approvazione discrezionale dell'ufficio immigrazione (Permenkumham 22/2023 artt. 120, 173, 176 e 179, mod. 11/2024)." },
    ],
    guidesHeading: "Guide Approfondite su Visti e KITAS",
    guides: [
      { href: "/it/visas/e28a-investor-kitas-guide", label: "Guida KITAS Investitore E28A (Requisiti PT PMA e Diritti)" },
      { href: "/it/visas/e33g-remote-worker-visa-guide", label: "Guida KITAS Remote Worker E33G e Regola Fiscale 183 Giorni" },
      { href: "/it/visas/e23-employee-kitas-guide", label: "Guida Working KITAS E23 per Dipendenti Stranieri" },
      { href: "/it/visas/kitas-extension-renewal-guide", label: "Rinnovo ed Estensione KITAS in Indonesia" },
      { href: "/visa/second-home/it", label: "Visto Second Home E33 (5 Anni) — Guida Dedicata" },
      { href: "/it/services/company", label: "Costituzione Società PT PMA & Licenze KBLI 2025" },
      { href: "/it/services/tax", label: "Consulenza Fiscale, NPWP & CoreTax in Indonesia" },
    ],
  },
  id: {
    locale: "id",
    ogLocale: "id_ID",
    metaTitle: "Biaya Buat KITAS & Jasa Visa Bali | Resmi | Bali Zero",
    metaDescription:
      "Jasa visa dan biaya buat KITAS di Bali oleh tim berlisensi: C1, D1/D2, Remote Worker E33G, Investor E28A, Kerja E23, Second Home E33 & KITAP.",
    eyebrow: "Bali Zero · Jasa Visa & Pengurusan KITAS Indonesia",
    h1: "Jasa Visa & Biaya Buat KITAS di Bali dan Indonesia",
    directAnswer:
      "Bali Zero melayani pengurusan visa kunjungan Indonesia (seri C dan D), izin tinggal terbatas KITAS (E33G Remote Worker, E28A Investor, E23 Kerja, E33 Second Home, E33E/E33F Lansia, E31 Keluarga), perpanjangan, hingga KITAP dari kantor kami di Kerobokan, Bali. Setiap berkas diverifikasi terhadap aturan Direktorat Jenderal Imigrasi (evisa.imigrasi.go.id) sebelum diajukan.",
    homeLabel: "Beranda Indonesia",
    homeHref: "/id",
    crumbLabel: "Jasa Visa & KITAS",
    pricesHeading: "Biaya Resmi Pembuatan Visa & KITAS (Katalog Live Bali Zero)",
    pricesNote: "Tarif ditarik otomatis dari katalog resmi Bali Zero; penyesuaian konversi onshore atau kebutuhan dokumen tambahan dikonfirmasi pada penawaran tertulis.",
    skuLabels: {
      c1: { label: "C1 Wisata (60 Hari)", sub: "Dapat diperpanjang hingga 180 hari; non-kerja lokal" },
      d1: { label: "D1 Multiple Entry (1 Tahun)", sub: "Hingga 60 hari per kunjungan; beberapa kali masuk" },
      e33g: { label: "E33G Remote Worker (Offshore)", sub: "KITAS 1 tahun pekerja jarak jauh (penghasilan USD 60.000+)" },
      e28a: { label: "E28A KITAS Investor 2 Tahun (Offshore)", sub: "Pemegang saham PT PMA dengan nilai saham kualifikasi Rp 10 miliar" },
      e23: { label: "E23 KITAS Kerja (Offshore)", sub: "Tenaga kerja asing dengan pengesahan RPTKA perusahaan" },
      e33: { label: "E33 Second Home (5 Tahun)", sub: "Izin tinggal jangka panjang dengan deposit USD 130.000 atau properti yang memenuhi syarat" },
    },
    ctaLabel: "Konsultasi Biaya Visa & KITAS via WhatsApp →",
    englishLinkLabel: "Katalog lengkap bahasa Inggris (/services/visa)",
    stepsHeading: "Alur Pengurusan Visa & KITAS dalam 4 Tahap",
    steps: [
      { title: "1. Pemeriksaan indeks visa, paspor & kelayakan penjamin", detail: "Kami memastikan indeks visa terbaru (Kepmen M.IP-08.GR.01.01/2025), masa berlaku paspor (minimal 6 bulan; idealnya mencakup seluruh masa izin), serta jalur offshore atau onshore." },
      { title: "2. Verifikasi berkas, sponsor perusahaan & RPTKA", detail: "Tim imigrasi memeriksa bukti keuangan, surat penjaminan perusahaan atau pengesahan RPTKA (khusus E23 KITAS Kerja), serta dokumen sipil sebelum pengajuan." },
      { title: "3. Pengajuan resmi di evisa.imigrasi.go.id & pembayaran PNBP", detail: "Berkas diajukan melalui portal resmi evisa.imigrasi.go.id beserta penyelesaian biaya PNBP resmi hingga penerbitan e-Visa atau e-ITAS." },
      { title: "4. Biometrik imigrasi, SKTT & jadwal perpanjangan", detail: "Setelah kedatangan atau alih status, kami bantu jadwal biometrik kantor imigrasi, pendaftaran domisili (SKTT), dan pengingat perpanjangan agar bebas denda overstay." },
    ],
    tableHeading: "Perbandingan Jenis Visa & KITAS Utama di Indonesia",
    tableCols: ["Jenis Izin", "Peruntukan", "Penjamin & RPTKA", "Masa Berlaku Umum"],
    tableRows: [
      ["C1 / C2 Visa Kunjungan", "Wisata (C1) atau pertemuan/konferensi bisnis (C2), tanpa kerja lokal", "Tanpa penjamin lokal untuk kewarganegaraan standar (undangan usaha untuk C2); tanpa RPTKA", "60 hari (perpanjang hingga 180 hari)"],
      ["D1 / D2 Multiple Entry", "Wisatawan (D1) atau pebisnis (D2) yang sering keluar-masuk", "Tanpa penjamin lokal untuk kewarganegaraan standar (undangan usaha untuk D2); tanpa RPTKA", "1, 2, atau 5 tahun (60 hari/kunjungan)"],
      ["E33G Remote Worker KITAS", "Pekerja jarak jauh perusahaan luar negeri (penghasilan USD 60.000+/tahun)", "Tanpa penjamin lokal wajib; tanpa RPTKA", "1 tahun (dapat diperpanjang)"],
      ["E28A KITAS Investor", "Pemegang saham PT PMA dengan saham kualifikasi Rp 10 miliar", "PT PMA penjamin; izin tinggal investor terpisah dari pekerjaan operasional berupah yang diverifikasi berdasarkan UU 27/2026 (RPTKA)", "2 tahun (dapat diperpanjang)"],
      ["E23 KITAS Kerja", "Tenaga kerja asing & spesialis bekerja di perusahaan Indonesia", "Perusahaan / PT PMA pemberi kerja; wajib RPTKA (UU 27/2026)", "Hingga 1–2 tahun (sesuai RPTKA)"],
      ["E31 Keluarga (E31A / E31C / E31D / E31B / E31E)", "Pasangan WNI (E31A), anak terkait perkawinan campuran (E31C/E31D), dan tanggungan keluarga lain (E31B/E31E)", "Tiga rezim berbeda (UU 6/2011 Pasal 52 huruf f & Pasal 61; UU 27/2026 Pasal 62(4) & Pasal 63)", "1–2 tahun (dapat diperpanjang)"],
      ["E33 / E33E / E33F Second Home & Lansia", "Pemukim jangka panjang & pensiunan (usia 55+ untuk E33E/E33F)", "Mandiri (E33/E33E) atau penjamin (E33F); tanpa RPTKA", "5 tahun (E33/E33E) atau 1 tahun (E33F)"],
    ],
    e31Heading: "KITAS Keluarga (Seri E31): Izin Tinggal vs Izin Kerja",
    e31Intro:
      "Hak izin tinggal keluarga dan hak bekerja di Indonesia mengikuti tiga ketentuan hukum berbeda yang harus diverifikasi terpisah sebelum melakukan aktivitas kerja:",
    e31Tiers: [
      {
        code: "E31A — Pasangan asing dari Warga Negara Indonesia (WNI)",
        title: "Izin tinggal & hak beraktivitas untuk keluarga (UU 6/2011 Pasal 61)",
        rule: "Memberikan izin tinggal dengan penanggung jawab pasangan WNI (UU 6/2011 Pasal 52 huruf e) serta hak bekerja atau berusaha untuk memenuhi kebutuhan hidup dan keluarga (UU 6/2011 Pasal 61). Pengecualian RPTKA berlaku setelah 5 tahun perkawinan yang sah (UU 27/2026 Pasal 62 ayat (4)).",
      },
      {
        code: "E31C / E31D — Anak dari perkawinan sah WNA–WNI (E31C) atau anak dari pasangan asing yang menikah sah dengan WNI (E31D)",
        title: "Izin tinggal (Pasal 52 huruf f) & aktivitas keluarga (Pasal 61 UU 6/2011); Pasal 63 UU 27/2026 khusus E31C",
        rule: "Izin tinggal mengacu pada Pasal 52 huruf f UU 6/2011 dan aktivitas untuk kebutuhan keluarga pada Pasal 61 baik bagi E31C maupun E31D. Namun jalur khusus bekerja pada perusahaan lokal melalui rencana dan pengesahan tenaga kerja khusus (UU 27/2026 Pasal 63) ditujukan khusus bagi anak dari perkawinan sah WNA–WNI (E31C): status E31D semata tidak otomatis membuka Pasal 63 dan memerlukan verifikasi dasar hukum atau izin kerja terpisah.",
      },
      {
        code: "E31B / E31E & tanggungan lain (keluarga pemegang KITAS asing tanpa ikatan WNI, atau orang tua)",
        title: "Hanya izin tinggal — tanpa izin kerja lokal",
        rule: "Hanya memberikan hak tinggal penyatuan keluarga. Setiap pekerjaan lokal tetap memerlukan visa kerja dan pengesahan tenaga kerja terpisah (RPTKA / E23).",
      },
    ],
    mistakesHeading: "Kesalahan Umum dalam Pengurusan Visa & KITAS",
    mistakes: [
      "Masih mengacu pada kode visa lama (B211A, C312, C313) yang telah digantikan Kepmen M.IP-08.GR.01.01/2025.",
      "Mengira KITAS Remote Worker E33G membolehkan menagih klien Indonesia atau otomatis bebas dari uji subjek pajak 183 hari.",
      "Mengajukan KITAS dengan masa berlaku paspor kurang dari 6 bulan atau lebih pendek dari durasi izin yang dimohonkan.",
      "Melupakan pelaporan mutasi alamat/paspor atau Exit Permit Only (EPO) saat berpindah sponsor maupun meninggalkan Indonesia permanen.",
    ],
    leadsHeading: "Tim Penanggung Jawab Imigrasi Bali Zero",
    leadsTeamLabel: "Tim Imigrasi & Visa Bali Zero",
    leadsRoleLabel: "Manajemen & Kepatuhan Korporat · Kerobokan, Bali",
    leadsNote: "Diverifikasi Januari 2027 · Sumber resmi: evisa.imigrasi.go.id (Kepmen M.IP-08.GR.01.01/2025), UU 6/2011 Pasal 52 & 61 (diubah UU 63/2024), Permenkumham 22/2023 jo. 11/2024, UU 27/2026 (RPTKA, Pasal 62–63), ngurahrai.imigrasi.go.id.",
    faqHeading: "Pertanyaan yang Sering Diajukan tentang Biaya & Proses KITAS",
    faqs: [
      { q: "Berapa lama proses pengurusan visa dan KITAS di Bali?", a: "Berdasarkan estimasi layanan kami dengan berkas lengkap, sebagian besar visa dan KITAS seri C, D, dan E memakan waktu sekitar 7-10 hari kerja (verifikasi resmi e-Visa umumnya sekitar 5 hari kerja setelah pengajuan lengkap). KITAS Kerja (E23) dan Impresariat umumnya membutuhkan 4-6 minggu karena tahapan pengesahan RPTKA." },
      { q: "Apa perbedaan pengajuan KITAS offshore dan onshore?", a: "Offshore berarti pengajuan dilakukan dari luar Indonesia sebelum kedatangan; onshore berarti alih status dari dalam Indonesia saat memegang izin tinggal lain. Keduanya merupakan layanan terpisah di katalog dengan tarif dan syarat masing-masing." },
      { q: "Apakah semua KITAS memerlukan pengesahan RPTKA, termasuk Investor (E28A) dan Keluarga (E31)?", a: "Tidak, ketentuan RPTKA (UU 27/2026) berbeda menurut jenis izin dan aktivitas. KITAS Kerja (E23) selalu memerlukan pengesahan RPTKA; E33G Remote Worker dan E33/E33E/E33F tidak mengizinkan kerja lokal di Indonesia. Untuk KITAS Investor (E28A), hak tinggal investor terpisah dari pekerjaan operasional berupah yang diverifikasi berdasarkan ketentuan RPTKA. Untuk seri keluarga E31 berlaku tiga rezim: pasangan WNI (E31A) dengan hak beraktivitas untuk keluarga (UU 6/2011 Pasal 61) dan pengecualian RPTKA setelah 5 tahun perkawinan sah (UU 27/2026 Pasal 62 ayat (4)); anak dari perkawinan sah WNA–WNI (E31C) atau anak pasangan asing yang menikah sah dengan WNI (E31D) yang diatur izin tinggalnya pada Pasal 52 huruf f dan aktivitas keluarga pada Pasal 61 UU 6/2011 — jalur khusus bekerja pada perusahaan lokal melalui rencana dan pengesahan tenaga kerja khusus (UU 27/2026 Pasal 63) ditujukan khusus bagi anak dari perkawinan sah WNA–WNI (E31C), sedangkan status E31D semata tidak otomatis membuka Pasal 63 dan memerlukan verifikasi dasar hukum atau izin kerja terpisah; tanggungan lain (E31B/E31E atau orang tua) hanya izin tinggal, sehingga kerja lokal memerlukan izin kerja terpisah." },
      { q: "Bagaimana jalur dari KITAS menuju izin tinggal tetap (KITAP)?", a: "Tidak semua KITAS dapat dialihstatuskan ke KITAP. Setelah minimal 3 tahun berturut-turut sejak KITAS pertama, jalur ini terbuka bagi pimpinan tertinggi perusahaan, rohaniwan, investor dengan saham minimal Rp 15 miliar, dan pemegang Second Home. Penyatuan keluarga tidak mensyaratkan masa tunggu 3 tahun, namun pasangan WNI memerlukan usia perkawinan minimal 2 tahun. Pengajuan memerlukan Pernyataan Integrasi dan persetujuan kantor imigrasi (Permenkumham 22/2023 Pasal 120, 173, 176, dan 179 jo. 11/2024)." },
    ],
    guidesHeading: "Panduan Lengkap Visa & KITAS Indonesia",
    guides: [
      { href: "/id/visas/e28a-investor-kitas-guide", label: "Panduan KITAS Investor E28A (Syarat Saham PT PMA)" },
      { href: "/id/visas/e33g-remote-worker-visa-guide", label: "Panduan KITAS Remote Worker E33G & Aturan Pajak 183 Hari" },
      { href: "/id/visas/e23-employee-kitas-guide", label: "Panduan KITAS Kerja E23 untuk Tenaga Kerja Asing" },
      { href: "/id/visas/kitas-extension-renewal-guide", label: "Panduan Perpanjangan & Pembaruan KITAS" },
      { href: "/visa/second-home/id", label: "Second Home Visa E33 (5 Tahun) — Panduan Resmi" },
      { href: "/id/services/company", label: "Jasa Pendirian PT PMA & Lisensi KBLI 2025" },
      { href: "/id/services/tax", label: "Konsultan Pajak WNA, NPWP & CoreTax Bali" },
    ],
  },
};

export function buildLocalizedVisaMetadata(locale: VisaServiceLocale): Metadata {
  const c = COPY[locale];
  const url = VISA_SERVICE_ALTERNATES[locale];
  return {
    title: { absolute: c.metaTitle },
    description: c.metaDescription,
    alternates: { canonical: url, languages: { ...VISA_SERVICE_ALTERNATES } },
    openGraph: {
      type: "website", siteName: "Bali Zero", locale: c.ogLocale, title: c.metaTitle, description: c.metaDescription, url,
      images: [{ url: "/static/og-image.jpg", width: 1200, height: 630, alt: c.metaTitle }],
    },
    twitter: { card: "summary_large_image", site: "@balizero", creator: "@balizero", title: c.metaTitle, description: c.metaDescription },
  };
}

export function LocalizedVisaServicePage({ locale }: { locale: VisaServiceLocale }) {
  const c = COPY[locale];
  const pageUrl = VISA_SERVICE_ALTERNATES[locale];
  const livePrices = LIVE_VISA_SKUS.map((sku) => ({
    id: sku.id, price: getExactSnapshotPrice(sku.category, sku.key), ...c.skuLabels[sku.id],
  })).filter((row): row is { id: VisaSkuId; price: string; label: string; sub: string } => Boolean(row.price));

  const waHref = buildWhatsAppLink("visa", locale === "it" ? "Ciao Bali Zero! Vorrei una consulenza per visto o KITAS a Bali." : "Halo Bali Zero! Saya ingin konsultasi biaya visa atau KITAS di Bali.");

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
          <Link href="/services/visa" className="text-sm font-medium underline underline-offset-4">{c.englishLinkLabel}</Link>
        </div>
      </header>

      {livePrices.length > 0 && (
        <section aria-labelledby="visa-prices-heading" className="space-y-3">
          <h2 id="visa-prices-heading" className="text-xl font-bold">{c.pricesHeading}</h2>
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

      <section aria-labelledby="e31-heading" className="space-y-3">
        <h2 id="e31-heading" className="text-xl font-bold">{c.e31Heading}</h2>
        <p className="text-sm leading-relaxed text-[var(--text-secondary)]">{c.e31Intro}</p>
        <div className="space-y-3">
          {c.e31Tiers.map((tier) => (
            <div key={tier.code} className="rounded-xl border border-[var(--border-default)] p-4">
              <p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">{tier.code}</p>
              <h3 className="mt-1 text-base font-semibold">{tier.title}</h3>
              <p className="mt-1 text-sm leading-relaxed text-[var(--text-secondary)]">{tier.rule}</p>
            </div>
          ))}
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
        <p><Link href="/team" className="font-semibold underline underline-offset-4">{c.leadsTeamLabel}</Link> ({c.leadsRoleLabel})</p>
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
