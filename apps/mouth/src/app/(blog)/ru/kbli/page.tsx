import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getSections } from "@/lib/kbli-data";
import { buildForeignOwnershipIndex, type BaliPostureTone } from "@/lib/kbli-foreign-index";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { KBLI_HUB_ALTERNATES } from "@/lib/seo/hreflang-alternates";

export const revalidate = 3600;

const PAGE_URL = "https://balizero.com/ru/kbli";
const META_TITLE = "Коды KBLI 2025 на Бали: Виллы и PT PMA | Bali Zero";
const PAGE_DESCRIPTION =
  "Проверьте коды KBLI 2025 (BPS 7/2025), переход 55193 → 55203 для вилл и 56101 ресторанов на Бали, лимиты PT PMA и риски OSS PP 28/2025.";

export const metadata: Metadata = {
  title: { absolute: META_TITLE },
  description: PAGE_DESCRIPTION,
  alternates: {
    canonical: "https://balizero.com/ru/kbli",
    languages: { ...KBLI_HUB_ALTERNATES },
  },
  openGraph: {
    title: META_TITLE,
    description: PAGE_DESCRIPTION,
    url: PAGE_URL,
    siteName: "Bali Zero",
    locale: "ru_RU",
    type: "website",
    images: [{ url: "/static/og-image.jpg", width: 1200, height: 630, alt: META_TITLE }],
  },
  twitter: { card: "summary_large_image", site: "@balizero", creator: "@balizero", title: META_TITLE, description: PAGE_DESCRIPTION },
};

function formatBaliPostureRu(tone: BaliPostureTone, rawPosture: string): string {
  if (/building area under 6,000 m²/i.test(rawPosture)) {
    return "Консервативная позиция Бали: закрыто для PT PMA (площадь застройки менее 6 000 м²)";
  }
  const byTone: Record<BaliPostureTone, string> = {
    closed: "Консервативная позиция Бали: закрыто для PT PMA (проверить контур OSS)",
    caution: "Консервативная позиция Бали: проверить список OSS и зонирование",
    open: "Консервативная позиция Бали: не в закрытом списке — проверить KKPR и зонирование",
    unverified: "Не проверено (проверить OSS и зонирование Бали)",
  };
  return byTone[tone];
}

function formatPmaCapRu(raw: string): string {
  if (raw === "Not verified") return "Не проверено";
  if (raw === "0% (Closed to PMA)") return "0% (Закрыто для PMA)";
  if (raw === "Special conditions") return "Особые условия";
  if (raw === "Conditions apply") return "С требованиями";
  return raw;
}

function formatRiskRu(raw: string): string {
  return raw === "Not classified" ? "Не классифицировано" : raw;
}

function buildRussianFaqs(summary: { totalCodes: number; pmaVerifiedCount: number; pmaUnverifiedCount: number }) {
  return [
    {
      q: "Что изменилось при переходе с KBLI 2020 (55193) на KBLI 2025 (55203) для вилл на Бали?",
      a: "По Регламенту BPS № 7/2025 прежний код KBLI 2020 55193 (Vila) перешёл в код KBLI 2025 55203 (Aktivitas Vila). Управление виллами по всей Индонезии зарезервировано за кооперативами и микро-, малыми и средними предприятиями (UMKM) согласно Приложению II к Perpres 49/2021 (позиция 48): квота для PT PMA составляет 0 % в перечне закрытых для PMA видов деятельности. Отели относятся к отдельным кодам (55101–55103) со своими ограничениями на Бали.",
    },
    {
      q: "Какой код KBLI 2025 нужен для ресторана или кафе на Бали через PT PMA?",
      a: "Основной код для ресторанов — KBLI 56101 (Restoran), открытый на 100 % для PT PMA: на малом, среднем и крупном масштабе уровень риска Menengah Tinggi, требуются NIB, Sertifikat Standar, санитарный сертификат SLHS, подтверждение зонирования KKPR и при необходимости алкогольная лицензия (SKPL/NPBBKC). Кафе (KBLI 56303) закрыты для новых PT PMA на Бали согласно консервативной региональной позиции.",
    },
    {
      q: "Каковы требования к оплаченному капиталу и инвестплану PT PMA на код KBLI?",
      a: "По Регламенту BKPM 5/2025 в редакции Perka BKPM 7/2026 ст. 26 минимальный оплаченный капитал (Modal Disetor) составляет IDR 2,5 млрд (заблокирован на банковском счёте компании минимум на 12 месяцев по ст. 27(1), за исключением приобретения основных средств, строительства или оборудования), а общее правило предусматривает инвестплан свыше IDR 10 млрд на каждый 5-значный код KBLI на локацию (без учёта земли и здания, с отраслевыми исключениями закона, включая F&B по 2-значному KBLI на kabupaten/kota по ст. 26(3)(b) и 26(4) и размещение с учётом земли и здания по ст. 26(5)).",
    },
    {
      q: `Почему ${summary.pmaUnverifiedCount.toLocaleString("ru-RU")} из ${summary.totalCodes.toLocaleString("ru-RU")} кодов KBLI 2025 имеют статус NOT_VERIFIED?`,
      a: `Классификатор KBLI 2025 (BPS 7/2025) принят позже Perpres 10/2021 и 49/2021, составленных по KBLI 2020. На сегодня ${summary.pmaVerifiedCount.toLocaleString("ru-RU")} кодов имеют подтверждённую правовую базу, а остальные ${summary.pmaUnverifiedCount.toLocaleString("ru-RU")} помечены NOT_VERIFIED до официального сопоставления — без предположений о 100% или 0%.`,
    },
  ] as const;
}

export default function RussianKbliHubPage() {
  const { summary, entries } = buildForeignOwnershipIndex();
  const sections = getSections().filter((s) => s.codeCount > 0);
  const faqs = buildRussianFaqs(summary);

  const datasetJsonLd = {
    "@context": "https://schema.org",
    "@type": "Dataset",
    name: META_TITLE,
    description: PAGE_DESCRIPTION,
    url: PAGE_URL,
    inLanguage: "ru",
    license: "https://creativecommons.org/licenses/by/4.0/",
    dateModified: summary.datasetLastModified,
    creator: { "@type": "Organization", name: "PT BAYU BALI NOL (trading as Bali Zero)", url: "https://balizero.com" },
    distribution: [
      { "@type": "DataDownload", encodingFormat: "application/json", contentUrl: "https://balizero.com/open-data/kbli-2025.json" },
      { "@type": "DataDownload", encodingFormat: "text/csv", contentUrl: "https://balizero.com/open-data/kbli-2025.csv" },
    ],
  };

  const faqJsonLd = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: faqs.map((item) => ({ "@type": "Question", name: item.q, acceptedAnswer: { "@type": "Answer", text: item.a } })),
  };

  const kpis = [
    { label: "Всего кодов KBLI 2025", value: summary.totalCodes.toLocaleString("ru-RU") },
    { label: "Проверено PMA", value: summary.pmaVerifiedCount.toLocaleString("ru-RU") },
    { label: "Не проверено", value: summary.pmaUnverifiedCount.toLocaleString("ru-RU") },
    { label: "Закрыто на Бали", value: summary.baliClosedCount.toLocaleString("ru-RU") },
  ];

  return (
    <article lang="ru" className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14 space-y-10">
      <ContentLangSync locale="ru" />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(datasetJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(faqJsonLd) }} />
      <BreadcrumbJsonLd items={[{ name: "Главная (RU)", url: "https://balizero.com/ru" }, { name: "Коды KBLI 2025 и PT PMA", url: PAGE_URL }]} />

      <header className="space-y-4">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--text-secondary)]">
          KBLI 2025 · Регламент BPS 7/2025 · Perpres 10/2021 и 49/2021 · PP 28/2025
        </p>
        <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">
          Коды KBLI 2025 на Бали: Виллы (55193 → 55203), Рестораны (56101) и Квоты PT PMA
        </h1>
        <p className="text-base sm:text-lg leading-relaxed text-[var(--text-secondary)]">
          Проверьте все {summary.totalCodes.toLocaleString("ru-RU")} кодов <strong>KBLI 2025</strong> (BPS 7/2025), квоты иностранного владения PT PMA (Perpres 10/2021 и 49/2021), уровни риска OSS RBA (PP 28/2025) и региональные ограничения Бали до подписания договора аренды или регистрации компании. Обновление набора данных: {summary.datasetLastModified}.
        </p>
        <div className="flex flex-wrap gap-3 text-sm font-medium pt-1">
          <Link href="/kbli/foreign-ownership-index" className="rounded-xl bg-[#1a1a1a] px-4 py-2.5 text-white hover:opacity-90">
            Интерактивный поиск по всем {summary.totalCodes.toLocaleString("ru-RU")} кодам →
          </Link>
          <Link href="/kbli/2020-to-2025" className="rounded-xl border border-[var(--border-default)] px-4 py-2.5 hover:opacity-80">Таблица KBLI 2020 → 2025 (55193 → 55203)</Link>
          <Link href="/ru/services/company" className="rounded-xl border border-[var(--border-default)] px-4 py-2.5 hover:opacity-80">Открытие PT PMA и лицензии OSS</Link>
        </div>
      </header>

      <section aria-label="Сводка набора данных KBLI 2025" className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {kpis.map((kpi) => (
          <div key={kpi.label} className="rounded-xl border border-[var(--border-default)] p-4">
            <div className="text-2xl font-extrabold">{kpi.value}</div>
            <div className="mt-1 text-xs text-[var(--text-secondary)]">{kpi.label}</div>
          </div>
        ))}
      </section>

      <section aria-labelledby="top-codes-ru-heading" className="space-y-3">
        <h2 id="top-codes-ru-heading" className="text-xl font-bold">50 ключевых кодов KBLI 2025 для инвесторов на Бали</h2>
        <p className="text-sm text-[var(--text-secondary)]">
          Включает <strong>55203</strong> (бывший KBLI 2020 55193 Vila), <strong>56101</strong> (Restoran), <strong>56303</strong> (Kafe) и отели (55101/55102/55103 с критерием Бали менее 6 000 м²). Нажмите на код для подробного правового разбора.
        </p>
        <div className="overflow-x-auto rounded-xl border border-[var(--border-default)]">
          <table className="w-full text-left text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-default)]">
                <th scope="col" className="px-3 py-3 font-semibold">Код</th>
                <th scope="col" className="px-3 py-3 font-semibold">Вид деятельности (BPS 2025)</th>
                <th scope="col" className="px-3 py-3 font-semibold">Статус PMA</th>
                <th scope="col" className="px-3 py-3 font-semibold">Риск PP 28/2025</th>
                <th scope="col" className="px-3 py-3 font-semibold">Позиция Бали</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)]">
              {entries.map((entry) => (
                <tr key={entry.code}>
                  <th scope="row" className="px-3 py-2.5 font-mono font-bold whitespace-nowrap">
                    <Link href={`/kbli/${entry.code}`} className="underline underline-offset-4">{entry.code}</Link>
                  </th>
                  <td className="px-3 py-2.5">
                    <div lang="en" className="font-medium">{entry.titleEn}</div>
                    <div lang="id" className="text-xs text-[var(--text-secondary)]">{entry.titleId}</div>
                  </td>
                  <td className="px-3 py-2.5 whitespace-nowrap">{entry.pmaDisplayStatus} ({formatPmaCapRu(entry.pmaMaxForeignDisplay)})</td>
                  <td className="px-3 py-2.5">{formatRiskRu(entry.riskTiers)}</td>
                  <td className="px-3 py-2.5 text-xs">{formatBaliPostureRu(entry.baliTone, entry.baliPosture)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="sectors-ru-heading" className="space-y-3">
        <h2 id="sectors-ru-heading" className="text-xl font-bold">Обзор {sections.length} экономических секторов KBLI 2025</h2>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          {sections.map((s) => (
            <Link key={s.id} href={`/kbli/sectors/${s.id}`} className="rounded-xl border border-[var(--border-default)] p-3.5 text-sm hover:opacity-80">
              <span className="font-mono font-bold">Сектор {s.id}</span> · <span lang="en">{s.nameEn}</span>{" "}
              <span className="text-xs text-[var(--text-secondary)]">({s.codeCount} кодов)</span>
            </Link>
          ))}
        </div>
      </section>

      <section aria-labelledby="faq-ru-heading" className="space-y-4">
        <h2 id="faq-ru-heading" className="text-xl font-bold">Частые вопросы (FAQ)</h2>
        <div className="space-y-3">
          {faqs.map((item) => (
            <div key={item.q} className="rounded-xl border border-[var(--border-default)] p-4">
              <h3 className="text-base font-semibold">{item.q}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">{item.a}</p>
            </div>
          ))}
        </div>
      </section>

      <nav aria-label="Официальные источники и руководства" className="rounded-xl border border-[var(--border-default)] p-5 text-sm space-y-2">
        <p className="font-semibold">Официальные источники, ответственные специалисты и гиды на русском</p>
        <p className="text-xs text-[var(--text-secondary)]">
          Источники: <a href="https://www.bps.go.id/" target="_blank" rel="noopener noreferrer" className="underline">BPS (Регл. 7/2025)</a> · <a href="https://oss.go.id/" target="_blank" rel="noopener noreferrer" className="underline">OSS RBA (PP 28/2025)</a> · <a href="https://peraturan.bpk.go.id/Download/426840/Perka%20BKPM%20No%207%20Tahun%202026.pdf" target="_blank" rel="noopener noreferrer" className="underline">Perka BKPM 7/2026 ст. 26</a>. Ответственные: <Link href="/team" className="underline">Корпоративный и лицензионный отдел Bali Zero</Link> (Керобокан, Бали).
        </p>
        <ul className="list-disc pl-5 space-y-1">
          <li><Link href="/ru/business/foreign-company-incorporation-steps" className="underline underline-offset-4">Пошаговое открытие PT PMA в Индонезии: капитал, NIB и комплаенс</Link></li>
          <li><Link href="/ru/business/kbli-2025-hospitality-villa-hotel-bali-investment-guide" className="underline underline-offset-4">KBLI 2025 для вилл и отелей на Бали: 55203, 55101 и требования OSS</Link></li>
          <li><Link href="/ru/business/kbli-2025-food-beverage-fnb" className="underline underline-offset-4">Гид по KBLI 2025 для ресторанов и кафе на Бали</Link></li>
          <li><Link href="/business/pt-pma-cost-calculator" className="underline underline-offset-4">Калькулятор стоимости и капитала PT PMA</Link> · <a href="/open-data/kbli-2025.json" className="underline underline-offset-4">JSON</a> · <a href="/open-data/kbli-2025.csv" className="underline underline-offset-4">CSV</a> · <Link href="/ru" className="underline underline-offset-4">Главная Bali Zero (RU)</Link></li>
        </ul>
      </nav>
    </article>
  );
}
