import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { PROPERTY_SERVICE_ALTERNATES } from "@/lib/seo/hreflang-alternates";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

export type PropertyIdRuLocale = "id" | "ru";

const ORIGIN = "https://balizero.com";

export const PROPERTY_ID_RU_ALTERNATES = PROPERTY_SERVICE_ALTERNATES;

interface LocalizedPropertyIdRuCopy {
  locale: PropertyIdRuLocale;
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
  pmaLabel: string;
  pmaSub: string;
  slsLabel: string;
  slsSub: string;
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

const COPY: Record<PropertyIdRuLocale, LocalizedPropertyIdRuCopy> = {
  id: {
    locale: "id",
    ogLocale: "id_ID",
    metaTitle: "Cara WNA Beli Properti Bali | Due Diligence | Bali Zero",
    metaDescription:
      "Due diligence properti independen di Bali untuk WNA: cek sertifikat BPN, zonasi RTRW/LP2B, PBG & SLF, Hak Sewa, Hak Pakai, dan SHGB PT PMA.",
    eyebrow: "Bali Zero · Audit Legal & Due Diligence Properti Independen",
    h1: "Cara Orang Asing (WNA) Beli Properti di Bali & Due Diligence Legal",
    directAnswer:
      "WNA tidak diperbolehkan memiliki tanah berstatus Hak Milik (SHM) di Indonesia menurut UU Pokok Agraria No. 5/1960. Tiga jalur sah bagi WNA di Bali adalah Sewa (Hak Sewa / Leasehold), Hak Pakai hunian, atau Hak Guna Bangunan (SHGB) melalui perusahaan PT PMA. Bali Zero bertindak sebagai konsultan due diligence dan kepatuhan korporat independen — bukan firma hukum dan bukan agen penjual — memeriksa sertifikat BPN, zonasi RTRW/LP2B, izin PBG/SLF, dan draf perjanjian sebelum penandatanganan akta di hadapan PPAT independen.",
    homeLabel: "Beranda Indonesia",
    homeHref: "/id",
    crumbLabel: "Due Diligence Properti Bali",
    pricesHeading: "Layanan Terkait Resmi (Katalog Live Bali Zero)",
    pricesNote: "Biaya due diligence legal, penyusunan perjanjian Hak Sewa, dan pengurusan PBG/SLF dikonfirmasi melalui penawaran tertulis sesuai jumlah sertifikat dan kondisi lahan; berikut layanan terkait dengan tarif katalog tetap.",
    pmaLabel: "Pendirian PT PMA (Pemegang SHGB)",
    pmaSub: "Badan hukum penanaman modal asing yang sah memegang SHGB hingga 80 tahun di atas tanah Negara/HPL (PP 18/2021 pasal 37)",
    slsLabel: "SLS — Villa & Boutique Accommodation",
    slsSub: "Sertifikasi laik sehat akomodasi yang memenuhi syarat (catatan: KBLI 55203 tertutup bagi PT PMA baru; uji lab air KAN ditagih terpisah)",
    ctaLabel: "Jadwalkan Audit Legal Properti via WhatsApp →",
    englishLinkLabel: "Halaman lengkap bahasa Inggris (/services/property)",
    stepsHeading: "Alur Due Diligence Independen dalam 4 Tahap",
    steps: [
      { title: "1. Pengecekan sertifikat tanah di BPN & bebas sengketa", detail: "Kami memverifikasi keaslian SHM, SHGB, atau SHP pada catatan BPN untuk memastikan pemilik sah, batas bidang, serta bebas hak tanggungan, blokir, atau sengketa pengadilan." },
      { title: "2. Audit zonasi tata ruang (RTRW / RDTR / LP2B)", detail: "Memastikan lokasi lahan berada pada Zona Pariwisata (Pink) atau Permukiman (Kuning) dan bukan Lahan Pertanian Pangan Berkelanjutan (LP2B / Zona Hijau) yang dilarang dialihfungsikan (UU 41/2009 pasal 44 & 72 dan Perda Bali 4/2026)." },
      { title: "3. Verifikasi PBG, SLF, akses jalan notaris & PBB", detail: "Pemeriksaan izin bangunan pada sistem SIMBG (PBG pengganti IMB dan SLF kelaikan fungsi), akta hak akses jalan, serta bukti lunas PBB tahun-tahun sebelumnya." },
      { title: "4. Struktur kepemilikan & tinjauan akta PPAT", detail: "Penyusunan atau review klausul perpanjangan, pewarisan, dan sub-sewa pada perjanjian Hak Sewa, atau peralihan SHGB melalui PT PMA di hadapan PPAT independen." },
    ],
    tableHeading: "Perbandingan Struktur Legal Properti bagi WNA di Bali",
    tableCols: ["Struktur", "Subjek Hukum Sah", "Jangka Waktu Maksimal", "Sewa Komersial"],
    tableRows: [
      ["Hak Sewa (Leasehold)", "Individu WNA atau badan usaha", "Sesuai perjanjian notaris (umumnya 25–30 tahun awal + opsi perpanjangan)", "Tunduk pada zonasi, PBG/SLF, dan izin usaha"],
      ["Hak Pakai Hunian", "WNA dengan dokumen keimigrasian sesuai aturan (mengikuti batas harga minimum wilayah)", "Hingga 80 tahun di atas tanah Negara/HPL (30 + 20 + 30 tahun ex PP 18/2021 pasal 52(1); 30 tahun di atas Hak Milik ex pasal 52(3))", "Hanya untuk hunian pribadi — bukan sewa komersial"],
      ["SHGB via PT PMA", "Perusahaan penanaman modal asing (PT PMA)", "Hingga 80 tahun di atas tanah Negara/HPL (30 + 20 + 30 tahun dengan persetujuan tiap tahap ex PP 18/2021 pasal 37; 30 tahun di atas Hak Milik ex pasal 37(2))", "Diizinkan dengan KBLI 2025 sesuai, Zona Pink, PBG & SLF"],
      ["Pinjam Nama (Nominee SHM)", "DILARANG bagi WNA", "Batal karena hukum (UUPA UU 5/1960 pasal 21(1) & 26(2): tanah jatuh kepada Negara; secara terpisah UU 25/2007 pasal 33 melarang nominee saham PT)", "Tidak terlindungi hukum — berisiko kehilangan aset total"],
    ],
    mistakesHeading: "Kesalahan Fatal Pembeli Properti di Bali yang Harus Dihindari",
    mistakes: [
      "Membayar uang muka (booking fee) tidak dapat dikembalikan sebelum mengecek apakah lahan masuk Zona Hijau / LP2B (Perda Bali 4/2026).",
      "Menggunakan perjanjian pinjam nama (nominee) atas SHM WNI: batal demi hukum dan membuka risiko gugatan maupun penyitaan.",
      "Membeli vila jadi tanpa memastikan kesesuaian fisik bangunan dengan PBG/SLF serta akses jalan tertulis di akta notaris.",
      "Menyetujui klausul perpanjangan sewa yang kabur tanpa rumus harga pasar maupun hak waris yang jelas.",
    ],
    leadsHeading: "Penanggung Jawab Desk Properti & Korporasi Bali Zero",
    leadsNote: "Diverifikasi Januari 2027 · Sumber resmi: UU 5/1960 (UUPA), UU 25/2007 pasal 33, PP 18/2021 pasal 37 & 52 (peraturan.go.id), PP 16/2021 PBG/SLF (simbg.pu.go.id), UU 41/2009 pasal 44 & 72 & Perda Bali 4/2026 (LP2B).",
    faqHeading: "Pertanyaan Umum tentang Properti & Due Diligence WNA di Bali",
    faqs: [
      { q: "Apakah orang asing (WNA) boleh membeli rumah atau vila di Bali?", a: "WNA tidak dapat memegang Hak Milik (SHM), tetapi dapat menguasai properti secara sah melalui Hak Sewa (Leasehold notaris), Hak Pakai untuk hunian pribadi (hingga 80 tahun di atas tanah Negara/HPL; 30 tahun di atas Hak Milik), atau Hak Guna Bangunan (SHGB) melalui perusahaan PT PMA (hingga 80 tahun di atas tanah Negara/HPL; 30 tahun di atas Hak Milik)." },
      { q: "Berapa lama masa berlaku SHGB untuk PT PMA?", a: "Berdasarkan PP 18/2021 pasal 37, SHGB yang dipegang PT PMA di atas tanah Negara atau HPL dapat berlaku hingga total 80 tahun (pemberian awal 30 tahun, perpanjangan 20 tahun, dan pembaruan 30 tahun, setiap tahap memerlukan persetujuan) sepanjang memenuhi tata ruang; di atas tanah Hak Milik, pasal 37(2) membatasi HGB hingga 30 tahun dan dapat diperbarui dengan akta baru." },
      { q: "Mengapa perjanjian nominee (pinjam nama) untuk SHM berbahaya?", a: "Perjanjian pinjam nama atas tanah Hak Milik dilarang dan batal karena hukum berdasarkan UUPA UU 5/1960 pasal 21(1) dan 26(2) (tanah jatuh kepada Negara); secara terpisah, UU Penanaman Modal 25/2007 pasal 33 melarang dan membatalkan perjanjian nominee kepemilikan saham PT." },
      { q: "Apa perbedaan IMB lama dengan PBG dan SLF saat ini?", a: "Melalui PP 16/2021, izin baru IMB telah digantikan oleh PBG (Persetujuan Bangunan Gedung) sebelum pembangunan atau renovasi dan SLF (Sertifikat Laik Fungsi) sebelum pemanfaatan bangunan, yang keduanya diproses melalui portal SIMBG; IMB lama yang sah sebelum 2021 tetap berlaku selama bangunan dan peruntukannya tidak berubah. Kesesuaian pemanfaatan ruang (KKPR/PKKPR) merupakan prasyarat terpisah yang diperoleh lebih dahulu melalui ATR/BPN atau instansi tata ruang/OSS sebelum pengajuan PBG di SIMBG." },
    ],
    guidesHeading: "Panduan Properti & Pengecekan Zonasi Bali",
    guides: [
      { href: "/id/property/buying-property-bali-foreigners-guide", label: "Panduan Lengkap WNA Membeli Properti di Bali (Hak Sewa, SHGB, Hak Pakai)" },
      { href: "/id/property/property-due-diligence-bali", label: "Checklist Due Diligence Properti Bali (BPN, Zonasi, PBG & SLF)" },
      { href: "/id/property/land-certificates-indonesia-guide", label: "Jenis Sertifikat Tanah Indonesia: SHM, SHGB, SHP dan SHMSRS" },
      { href: "/id/property/leasehold-vs-freehold", label: "Perbandingan Leasehold vs Freehold di Indonesia" },
      { href: "/id/property/property-via-pt-pma-indonesia", label: "Kepemilikan Properti Komersial Melalui PT PMA di Indonesia" },
      { href: "/property/due-diligence-checklist", label: "Checklist Interaktif Due Diligence Properti Bali (12 Poin Pemeriksaan)" },
      { href: "/property/eligibility", label: "Alat Cek Kelayakan Lahan & Zonasi Properti Bali" },
      { href: "/id/services/company", label: "Jasa Pendirian PT PMA di Bali (untuk SHGB & Proyek Komersial)" },
      { href: "/id/kbli", label: "Cek KBLI 2025 & Aturan PMA Bali (Termasuk 55203 & Hotel)" },
    ],
  },
  ru: {
    locale: "ru",
    ogLocale: "ru_RU",
    metaTitle: "Купить Виллу на Бали | Проверка и HGB | Bali Zero",
    metaDescription:
      "Независимая юридическая проверка недвижимости на Бали для иностранцев (не брокер): титулы BPN, зонирование LP2B, PBG/SLF, Leasehold и HGB.",
    eyebrow: "Bali Zero · Независимый юридический аудит недвижимости (Русский)",
    h1: "Как иностранцу купить виллу на Бали по закону: проверка и структуры",
    directAnswer:
      "По Аграрному закону Индонезии № 5/1960 (UUPA) иностранцы не могут владеть землёй на праве Hak Milik (freehold). Законные варианты на Бали — долгосрочная аренда Leasehold (Hak Sewa), право пользования Hak Pakai или право застройки HGB через компанию PT PMA. Bali Zero выступает независимым консультантом по проверке объектов и корпоративному комплаенсу — не юридической фирмой и никогда не брокером-продавцом — проверяя сертификаты BPN, зонирование RTRW/LP2B и разрешения PBG/SLF до оформления сделки у независимого нотариуса PPAT.",
    homeLabel: "Главная на русском",
    homeHref: "/ru",
    crumbLabel: "Недвижимость и проверка на Бали",
    pricesHeading: "Связанные услуги по прайсу (актуальный каталог Bali Zero)",
    pricesNote: "Стоимость юридического due diligence, подготовки договора Hak Sewa и аудита PBG/SLF рассчитывается индивидуально по участку и числу сертификатов; ниже указаны смежные услуги с фиксированной ценой каталога.",
    pmaLabel: "Регистрация PT PMA (для владения HGB)",
    pmaSub: "Компания с иностранным капиталом с правом владеть титулом SHGB до 80 лет на государственной земле/HPL (PP 18/2021 ст. 37)",
    slsLabel: "SLS — Виллы и бутик-размещение",
    slsSub: "Санитарная сертификация для подходящих объектов (важно: KBLI 55203 закрыт для новых PT PMA; анализы воды в лаборатории KAN оплачиваются отдельно)",
    ctaLabel: "Заказать независимую проверку объекта в WhatsApp →",
    englishLinkLabel: "Полная английская версия (/services/property)",
    stepsHeading: "Независимый аудит недвижимости в 4 шага",
    steps: [
      { title: "1. Проверка титула в реестре BPN и обременений", detail: "Сверяем оригинал SHM, SHGB или SHP в земельном управлении BPN: проверяем реального собственника, границы участка и отсутствие залогов, арестов или судебных споров." },
      { title: "2. Аудит зонирования (RTRW / RDTR / LP2B)", detail: "Подтверждаем, что участок относится к туристической (Pink) или жилой (Yellow) зоне, а не к охраняемой зелёной/сельхоззоне LP2B, где застройка запрещена (Закон UU 41/2009 ст. 44 и 72 и Perda Bali 4/2026)." },
      { title: "3. Проверка PBG, SLF, подъездной дороги и налогов PBB", detail: "Проверяем строительные разрешения в системе SIMBG (PBG взамен IMB и сертификат пригодности SLF), нотариальный сервитут на дорогу и квитанции по налогу PBB." },
      { title: "4. Юридическая структура и ревизия договора у PPAT", detail: "Составляем или проверяем условия продления, наследования и субаренды в договоре Hak Sewa либо сопровождаем оформление SHGB на PT PMA у независимого нотариуса PPAT." },
    ],
    tableHeading: "Сравнение законных форм владения недвижимостью на Бали",
    tableCols: ["Структура", "Кто может владеть", "Максимальный срок", "Коммерческая сдача"],
    tableRows: [
      ["Hak Sewa (Leasehold)", "Физлицо-иностранец или компания", "По договору (обычно 25–30 лет + нотариальный опцион продления)", "При соблюдении зонирования, PBG/SLF и лицензий"],
      ["Hak Pakai (Право пользования)", "Иностранец с действующими иммиграционными документами (при соблюдении минимального порога цены)", "До 80 лет на государственной земле/HPL (30 + 20 + 30 лет по PP 18/2021 ст. 52(1); до 30 лет на земле Hak Milik по ст. 52(3))", "Только для личного проживания — коммерческая аренда запрещена"],
      ["HGB через PT PMA", "Индонезийская компания с иностранным капиталом (PT PMA)", "До 80 лет на государственной земле/HPL (30 + 20 + 30 лет с одобрением каждого этапа по PP 18/2021 ст. 37; до 30 лет на земле Hak Milik по ст. 37(2))", "Да, при подходящем KBLI 2025, Pink Zone, PBG и SLF"],
      ["Номинал (Nominee Hak Milik)", "НЕЗАКОННО для иностранцев", "Ничтожно по закону (UUPA UU 5/1960 ст. 21(1) и 26(2): земля переходит государству; отдельно ст. 33 Закона 25/2007 запрещает номиналов по акциям PT)", "Без судебной защиты — риск полной потери капитала"],
    ],
    mistakesHeading: "Опасные ошибки при покупке виллы на Бали",
    mistakes: [
      "Вносить невозвратный депозит до проверки, не находится ли участок в охраняемой зелёной зоне LP2B (Perda Bali 4/2026).",
      "Оформлять землю Hak Milik на индонезийского номинала: такие схемы ничтожны по закону и ведут к потере объекта.",
      "Покупать готовую виллу без сверки фактической постройки с PBG/SLF и без нотариально закреплённого подъезда.",
      "Подписывать договор leasehold с размытой формулой продления без фиксации цены и прав наследования/переуступки.",
    ],
    leadsHeading: "Ответственные специалисты отдела недвижимости и права Bali Zero",
    leadsNote: "Проверено в январе 2027 · Официальные источники: Аграрный закон UU 5/1960 (UUPA), Закон 25/2007 ст. 33, PP 18/2021 ст. 37 и 52 (peraturan.go.id), PP 16/2021 PBG/SLF (simbg.pu.go.id), UU 41/2009 ст. 44 и 72 и Perda Bali 4/2026 (LP2B).",
    faqHeading: "Частые вопросы о покупке виллы и проверке на Бали",
    faqs: [
      { q: "Может ли иностранец законно купить виллу или дом на Бали?", a: "Иностранцы не могут владеть землёй Hak Milik, но вправе оформить долгосрочную аренду Hak Sewa (leasehold, обычно 25–30 лет с нотариальным продлением), жилое право Hak Pakai (до 80 лет на госземле/HPL; 30 лет на Hak Milik) или право застройки SHGB через компанию PT PMA (до 80 лет на госземле/HPL; 30 лет на Hak Milik)." },
      { q: "На какой срок оформляется SHGB на компанию PT PMA?", a: "Согласно ст. 37 Постановления PP 18/2021, компания PT PMA может владеть титулом SHGB на государственной земле или земле HPL в общей сложности до 80 лет (30 лет первично + 20 лет продление + 30 лет обновление, каждый этап подлежит одобрению); на земле Hak Milik ст. 37(2) ограничивает срок 30 годами с продлением по новому акту." },
      { q: "Насколько рискованна покупка земли через индонезийского номинала?", a: "Крайне рискованна: номинальные соглашения на землю Hak Milik запрещены и ничтожны в силу ст. 21(1) и 26(2) UUPA UU 5/1960 (земля переходит государству); ст. 33 Закона об инвестициях 25/2007 отдельно запрещает и признаёт ничтожными номинальные соглашения по акциям PT. Законные альтернативы — PT PMA (SHGB) или нотариальный leasehold." },
      { q: "Чем новые разрешения PBG и SLF отличаются от старого IMB?", a: "Постановление PP 16/2021 заменило выдачу новых IMB системой PBG (одобрение до строительства или реконструкции) и SLF (сертификат пригодности здания к эксплуатации), которые оформляются через портал SIMBG; ранее выданные действительные IMB сохраняют силу, пока конструкция и назначение здания не изменяются. Соответствие зонированию (KKPR/PKKPR) — отдельное предварительное условие, которое получают заранее через ATR/BPN, местные органы планирования или OSS до подачи заявки на PBG в SIMBG." },
    ],
    guidesHeading: "Руководства по недвижимости и проверке зонирования на Бали",
    guides: [
      { href: "/ru/property/buying-property-bali-foreigners-guide", label: "Полное руководство: покупка недвижимости на Бали иностранцем" },
      { href: "/ru/property/property-due-diligence-bali", label: "Чек-лист юридической проверки объекта на Бали (BPN, зонирование, PBG)" },
      { href: "/ru/property/land-certificates-indonesia-guide", label: "Земельные сертификаты Индонезии: SHM, SHGB, SHP и SHMSRS" },
      { href: "/ru/property/leasehold-vs-freehold", label: "Leasehold против Freehold в Индонезии: права и риски" },
      { href: "/ru/property/property-via-pt-pma-indonesia", label: "Оформление коммерческой недвижимости через PT PMA" },
      { href: "/property/due-diligence-checklist", label: "Интерактивный чек-лист проверки недвижимости на Бали (12 пунктов)" },
      { href: "/property/eligibility", label: "Инструмент проверки зонирования и пригодности участка на Бали" },
      { href: "/ru/services/company", label: "Открыть компанию PT PMA на Бали (для владения SHGB)" },
      { href: "/ru/kbli", label: "Справочник KBLI 2025 на русском (55203, отели и квоты PMA)" },
    ],
  },
};

export function buildLocalizedPropertyIdRuMetadata(locale: PropertyIdRuLocale): Metadata {
  const c = COPY[locale];
  const url = PROPERTY_ID_RU_ALTERNATES[locale];
  return {
    title: { absolute: c.metaTitle },
    description: c.metaDescription,
    alternates: { canonical: url, languages: { ...PROPERTY_ID_RU_ALTERNATES } },
    openGraph: {
      type: "website", siteName: "Bali Zero", locale: c.ogLocale, title: c.metaTitle, description: c.metaDescription, url,
      images: [{ url: "/static/og-image.jpg", width: 1200, height: 630, alt: c.metaTitle }],
    },
    twitter: { card: "summary_large_image", site: "@balizero", creator: "@balizero", title: c.metaTitle, description: c.metaDescription },
  };
}

export function LocalizedPropertyIdRuPage({ locale }: { locale: PropertyIdRuLocale }) {
  const c = COPY[locale];
  const pageUrl = PROPERTY_ID_RU_ALTERNATES[locale];
  const pmaPrice = getExactSnapshotPrice("company_services", "New Company (PT PMA)");
  const slsPrice = getExactSnapshotPrice("company_services", "SLS — Villa & Boutique Accommodation");
  const waHref = buildWhatsAppLink("property", locale === "id" ? "Halo Bali Zero! Saya ingin menjadwalkan due diligence legal properti di Bali." : "Здравствуйте, Bali Zero! Нужна независимая юридическая проверка виллы или участка на Бали.");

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
          <Link href="/services/property" className="text-sm font-medium underline underline-offset-4">{c.englishLinkLabel}</Link>
        </div>
      </header>

      {(pmaPrice || slsPrice) && (
        <section aria-labelledby="prop-prices-heading" className="space-y-3">
          <h2 id="prop-prices-heading" className="text-xl font-bold">{c.pricesHeading}</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {pmaPrice && (<div className="rounded-xl border border-[var(--border-default)] p-5"><p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">{c.pmaLabel}</p><p className="mt-1 text-2xl font-extrabold">{pmaPrice}</p><p className="mt-1.5 text-xs text-[var(--text-secondary)]">{c.pmaSub}</p></div>)}
            {slsPrice && (<div className="rounded-xl border border-[var(--border-default)] p-5"><p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">{c.slsLabel}</p><p className="mt-1 text-2xl font-extrabold">{slsPrice}</p><p className="mt-1.5 text-xs text-[var(--text-secondary)]">{c.slsSub}</p></div>)}
          </div>
          <p className="text-xs text-[var(--text-secondary)]">{c.pricesNote}</p>
        </section>
      )}

      <section aria-labelledby="steps-heading" className="space-y-3">
        <h2 id="steps-heading" className="text-xl font-bold">{c.stepsHeading}</h2>
        <ol className="space-y-2.5">
          {c.steps.map((s) => (<li key={s.title} className="rounded-xl border border-[var(--border-default)] p-4"><h3 className="text-base font-semibold">{s.title}</h3><p className="mt-1 text-sm leading-relaxed text-[var(--text-secondary)]">{s.detail}</p></li>))}
        </ol>
      </section>

      <section aria-labelledby="table-heading" className="space-y-3">
        <h2 id="table-heading" className="text-xl font-bold">{c.tableHeading}</h2>
        <div className="overflow-x-auto rounded-xl border border-[var(--border-default)]">
          <table className="w-full text-left text-sm border-collapse">
            <thead><tr className="border-b border-[var(--border-default)]">{c.tableCols.map((col) => (<th key={col} scope="col" className="px-4 py-3 font-semibold">{col}</th>))}</tr></thead>
            <tbody className="divide-y divide-[var(--border-default)]">{c.tableRows.map((r) => (<tr key={r[0]}><th scope="row" className="px-4 py-3 font-semibold">{r[0]}</th><td className="px-4 py-3">{r[1]}</td><td className="px-4 py-3">{r[2]}</td><td className="px-4 py-3">{r[3]}</td></tr>))}</tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="mistakes-heading" className="space-y-2">
        <h2 id="mistakes-heading" className="text-xl font-bold">{c.mistakesHeading}</h2>
        <ul className="list-disc pl-5 space-y-1.5 text-sm leading-relaxed">{c.mistakes.map((m) => (<li key={m}>{m}</li>))}</ul>
      </section>

      <section aria-labelledby="leads-heading" className="rounded-xl border border-[var(--border-default)] p-5 space-y-2 text-sm">
        <h2 id="leads-heading" className="text-base font-bold">{c.leadsHeading}</h2>
        <p><Link href="/team" className="font-semibold underline underline-offset-4">{locale === "id" ? "Tim Properti & Korporasi Bali Zero" : "Отдел недвижимости и корпоративного права Bali Zero"}</Link> ({locale === "id" ? "Manajemen & Kepatuhan Korporat · Kerobokan, Bali" : "Управление и корпоративный комплаенс · Керобокан, Бали"})</p>
        <p className="text-xs text-[var(--text-secondary)]">{c.leadsNote}</p>
      </section>

      <section aria-labelledby="faq-heading" className="space-y-4">
        <h2 id="faq-heading" className="text-xl font-bold">{c.faqHeading}</h2>
        <div className="space-y-3">{c.faqs.map((item) => (<div key={item.q} className="rounded-xl border border-[var(--border-default)] p-4"><h3 className="text-base font-semibold">{item.q}</h3><p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">{item.a}</p></div>))}</div>
      </section>

      <nav aria-label={c.guidesHeading} className="rounded-xl border border-[var(--border-default)] p-5 space-y-2 text-sm">
        <p className="font-semibold">{c.guidesHeading}</p>
        <ul className="list-disc pl-5 space-y-1">{c.guides.map((g) => (<li key={g.href}><Link href={g.href} className="underline underline-offset-4">{g.label}</Link></li>))}</ul>
      </nav>
    </article>
  );
}
