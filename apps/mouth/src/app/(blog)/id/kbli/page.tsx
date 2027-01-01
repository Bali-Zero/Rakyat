import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getSections } from "@/lib/kbli-data";
import {
  buildForeignOwnershipIndex,
  type BaliPostureTone,
} from "@/lib/kbli-foreign-index";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";

export const revalidate = 3600;

const PAGE_URL = "https://balizero.com/id/kbli";
const EN_INDEX_URL = "https://balizero.com/kbli/foreign-ownership-index";
const PAGE_TITLE = "Cek KBLI 2025 & Kepemilikan Asing PT PMA";
const PAGE_DESCRIPTION =
  "Cek kode KBLI 2025 (BPS 7/2025), batas saham asing PT PMA (Perpres 10/2021 jo. 49/2021), tingkat risiko PP 28/2025, dan aturan Bali.";

export const metadata: Metadata = {
  title: PAGE_TITLE,
  description: PAGE_DESCRIPTION,
  alternates: {
    canonical: PAGE_URL,
    languages: {
      id: PAGE_URL,
      en: EN_INDEX_URL,
      it: "https://balizero.com/it/kbli",
      "x-default": EN_INDEX_URL,
    },
  },
  openGraph: {
    title: `${PAGE_TITLE} | Bali Zero`,
    description: PAGE_DESCRIPTION,
    url: PAGE_URL,
    siteName: "Bali Zero",
    locale: "id_ID",
    type: "website",
    images: [
      {
        url: "/static/og-image.jpg",
        width: 1200,
        height: 630,
        alt: "Cek KBLI 2025 & Indeks Kepemilikan Asing PT PMA — Bali Zero",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    site: "@balizero",
    creator: "@balizero",
    title: `${PAGE_TITLE} | Bali Zero`,
    description: PAGE_DESCRIPTION,
  },
};

function formatBaliPostureId(tone: BaliPostureTone, rawPosture: string): string {
  const scopeMatch = /building area under 6,000 m²/i.test(rawPosture);
  if (scopeMatch) {
    return "Postur konservatif Bali: tertutup bagi PT PMA (luas bangunan di bawah 6.000 m²)";
  }
  const byTone: Record<BaliPostureTone, string> = {
    closed: "Postur konservatif Bali: tertutup bagi PT PMA (verifikasi lingkup OSS)",
    caution: "Postur konservatif Bali: verifikasi daftar OSS & zonasi",
    open: "Postur konservatif Bali: tidak di daftar tutup — cek KKPR & zonasi",
    unverified: "Belum terverifikasi (cek OSS & zonasi Bali)",
  };
  return byTone[tone];
}

function formatPmaCapId(raw: string): string {
  if (raw === "Not verified") return "Belum terverifikasi";
  if (raw === "0% (Closed to PMA)") return "0% (Tertutup PMA)";
  if (raw === "Special conditions") return "Syarat khusus";
  if (raw === "Conditions apply") return "Dengan persyaratan";
  return raw;
}

function formatRiskId(raw: string): string {
  return raw === "Not classified" ? "Belum diklasifikasi" : raw;
}

function buildIndonesianFaqs(summary: {
  totalCodes: number;
  pmaVerifiedCount: number;
  pmaUnverifiedCount: number;
}) {
  return [
    {
      q: "Apa dasar hukum KBLI 2025 dan batas kepemilikan asing PT PMA?",
      a: `KBLI 2025 ditetapkan melalui Peraturan BPS Nomor 7 Tahun 2025 (${summary.totalCodes.toLocaleString("id-ID")} kode 5 digit). Batas kepemilikan modal asing PT PMA mengacu pada Daftar Positif Investasi (Perpres 10/2021 jo. Perpres 49/2021), perizinan berbasis risiko mengacu pada PP 28/2025 (OSS RBA), dan ketentuan modal PT PMA mengacu pada Permeninvest/BKPM 5/2025 dan 7/2026.`,
    },
    {
      q: "Berapa modal disetor dan nilai investasi minimum per kode KBLI untuk PT PMA?",
      a: "Berdasarkan Permeninvest/BKPM 5/2025 dan 7/2026, modal ditempatkan dan disetor minimum PT PMA umumnya Rp 2,5 miliar pada saat pendirian, sedangkan komitmen total nilai investasi lebih dari Rp 10 miliar (di luar tanah dan bangunan kecuali diatur lain) berlaku per kode KBLI 5 digit per lokasi proyek.",
    },
    {
      q: "Mengapa kode KBLI yang terbuka secara nasional tetap bisa tertutup bagi PT PMA di Bali?",
      a: "Selain bidang usaha yang dicadangkan untuk Koperasi/UMKM secara nasional berdasarkan Lampiran II Perpres 49/2021 (misalnya KBLI 55203 Vila dengan batas asing 0%), Bali menerapkan postur pembatasan provinsi pada 18 bidang usaha tertentu (termasuk kualifikasi luas bangunan hotel di bawah 6.000 m²) serta verifikasi kesesuaian ruang (KKPR) di OSS.",
    },
    {
      q: `Mengapa ${summary.pmaUnverifiedCount.toLocaleString("id-ID")} dari ${summary.totalCodes.toLocaleString("id-ID")} kode KBLI 2025 berstatus NOT_VERIFIED?`,
      a: `KBLI 2025 diterbitkan setelah Perpres 10/2021 jo. 49/2021 yang masih memakai kode KBLI 2020. Saat ini ${summary.pmaVerifiedCount.toLocaleString("id-ID")} kode telah terverifikasi dasar hukumnya per kode, sedangkan ${summary.pmaUnverifiedCount.toLocaleString("id-ID")} kode sisanya ditandai NOT_VERIFIED hingga padanan resmi terkonfirmasi — bukan diasumsikan terbuka 100%.`,
    },
  ] as const;
}

export default function IndonesianKbliHubPage() {
  const { summary, entries } = buildForeignOwnershipIndex();
  const sections = getSections().filter((s) => s.codeCount > 0);
  const faqs = buildIndonesianFaqs(summary);

  const datasetJsonLd = {
    "@context": "https://schema.org",
    "@type": "Dataset",
    name: PAGE_TITLE,
    description: PAGE_DESCRIPTION,
    url: PAGE_URL,
    inLanguage: "id",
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
    mainEntity: faqs.map((item) => ({
      "@type": "Question",
      name: item.q,
      acceptedAnswer: { "@type": "Answer", text: item.a },
    })),
  };

  const kpis = [
    { label: "Total Kode KBLI 2025", value: summary.totalCodes.toLocaleString("id-ID") },
    { label: "PMA Terverifikasi", value: summary.pmaVerifiedCount.toLocaleString("id-ID") },
    { label: "Belum Terverifikasi", value: summary.pmaUnverifiedCount.toLocaleString("id-ID") },
    { label: "Pembatasan Provinsi Bali", value: summary.baliClosedCount.toLocaleString("id-ID") },
  ];

  return (
    <article lang="id" className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14 space-y-10">
      <ContentLangSync locale="id" />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(datasetJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(faqJsonLd) }} />
      <BreadcrumbJsonLd
        items={[
          { name: "Beranda Indonesia", url: "https://balizero.com/id" },
          { name: "Cek KBLI 2025 & PMA", url: PAGE_URL },
        ]}
      />

      <header className="space-y-4">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--text-secondary)]">
          KBLI 2025 · Peraturan BPS 7/2025 · Perpres 10/2021 jo. 49/2021 · PP 28/2025
        </p>
        <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">
          Cek KBLI 2025 &amp; Kepemilikan Asing PT PMA
        </h1>
        <p className="text-base sm:text-lg leading-relaxed text-[var(--text-secondary)]">
          Periksa {summary.totalCodes.toLocaleString("id-ID")} kode klasifikasi usaha <strong>KBLI 2025</strong> (Peraturan BPS 7/2025), batas kepemilikan saham asing PT PMA berdasarkan Daftar Positif Investasi (Perpres 10/2021 jo. 49/2021), tingkat risiko OSS RBA (PP 28/2025), serta postur pembatasan provinsi Bali. Pembaruan dataset: {summary.datasetLastModified}.
        </p>
        <div className="flex flex-wrap gap-3 text-sm font-medium pt-1">
          <Link href="/kbli/foreign-ownership-index" className="rounded-xl bg-[#1a1a1a] px-4 py-2.5 text-white hover:opacity-90">
            Buka Pencarian Interaktif {summary.totalCodes.toLocaleString("id-ID")} Kode →
          </Link>
          <Link href="/kbli" className="rounded-xl border border-[var(--border-default)] px-4 py-2.5 hover:opacity-80">
            Navigator KBLI 2025 (EN)
          </Link>
          <Link href="/id/services/company" className="rounded-xl border border-[var(--border-default)] px-4 py-2.5 hover:opacity-80">
            Layanan Pendirian PT PMA &amp; OSS
          </Link>
        </div>
      </header>

      <section aria-label="Ringkasan Dataset KBLI 2025" className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {kpis.map((kpi) => (
          <div key={kpi.label} className="rounded-xl border border-[var(--border-default)] p-4">
            <div className="text-2xl font-extrabold">{kpi.value}</div>
            <div className="mt-1 text-xs text-[var(--text-secondary)]">{kpi.label}</div>
          </div>
        ))}
      </section>

      <section aria-labelledby="top-codes-heading" className="space-y-3">
        <h2 id="top-codes-heading" className="text-xl font-bold">
          50 Kode KBLI 2025 Pilihan untuk Investor PT PMA
        </h2>
        <p className="text-sm text-[var(--text-secondary)]">
          Klik kode 5 digit untuk melihat dasar pasal Perpres, persyaratan perizinan OSS RBA, padanan KBLI 2020, dan analisis lokal Bali.
        </p>
        <div className="overflow-x-auto rounded-xl border border-[var(--border-default)]">
          <table className="w-full text-left text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-default)]">
                <th scope="col" className="px-3 py-3 font-semibold">Kode</th>
                <th scope="col" className="px-3 py-3 font-semibold">Klasifikasi Usaha (BPS 2025)</th>
                <th scope="col" className="px-3 py-3 font-semibold">Status PMA</th>
                <th scope="col" className="px-3 py-3 font-semibold">Risiko PP 28/2025</th>
                <th scope="col" className="px-3 py-3 font-semibold">Postur Bali</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)]">
              {entries.map((entry) => (
                <tr key={entry.code}>
                  <th scope="row" className="px-3 py-2.5 font-mono font-bold whitespace-nowrap">
                    <Link href={`/kbli/${entry.code}`} className="underline underline-offset-4">
                      {entry.code}
                    </Link>
                  </th>
                  <td className="px-3 py-2.5">
                    <div className="font-medium">{entry.titleId}</div>
                    <div className="text-xs text-[var(--text-secondary)]">{entry.titleEn}</div>
                  </td>
                  <td className="px-3 py-2.5 whitespace-nowrap">
                    {entry.pmaDisplayStatus} ({formatPmaCapId(entry.pmaMaxForeignDisplay)})
                  </td>
                  <td className="px-3 py-2.5">{formatRiskId(entry.riskTiers)}</td>
                  <td className="px-3 py-2.5 text-xs">{formatBaliPostureId(entry.baliTone, entry.baliPosture)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="sectors-heading" className="space-y-3">
        <h2 id="sectors-heading" className="text-xl font-bold">Jelajahi {sections.length} Sektor Ekonomi KBLI 2025</h2>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          {sections.map((s) => (
            <Link key={s.id} href={`/kbli/sectors/${s.id}`} className="rounded-xl border border-[var(--border-default)] p-3.5 text-sm hover:opacity-80">
              <span className="font-mono font-bold">Sektor {s.id}</span> · {s.nameId || s.nameEn}{" "}
              <span className="text-xs text-[var(--text-secondary)]">({s.codeCount} kode)</span>
            </Link>
          ))}
        </div>
      </section>

      <section aria-labelledby="faq-id-heading" className="space-y-4">
        <h2 id="faq-id-heading" className="text-xl font-bold">Pertanyaan yang Sering Diajukan (FAQ)</h2>
        <div className="space-y-3">
          {faqs.map((item) => (
            <div key={item.q} className="rounded-xl border border-[var(--border-default)] p-4">
              <h3 className="text-base font-semibold">{item.q}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">{item.a}</p>
            </div>
          ))}
        </div>
      </section>

      <nav aria-label="Tautan Terkait KBLI dan PT PMA" className="rounded-xl border border-[var(--border-default)] p-5 text-sm space-y-2">
        <p className="font-semibold">Panduan Lanjutan &amp; Data Terbuka (CC-BY 4.0)</p>
        <ul className="list-disc pl-5 space-y-1">
          <li><Link href="/id/services/company" className="underline underline-offset-4">Jasa Pendirian PT PMA di Bali &amp; Indonesia</Link> · <Link href="/kbli/2020-to-2025" className="underline underline-offset-4">Tabel Konversi KBLI 2020 ke KBLI 2025 (55193 → 55203)</Link></li>
          <li><Link href="/id/business/setting-up-a-pt-pma-in-indonesia-what-foreign-investors-must-know" className="underline underline-offset-4">Panduan Pendirian PT PMA di Indonesia untuk Investor Asing</Link></li>
          <li><Link href="/id/business/kbli-2025-food-beverage-fnb" className="underline underline-offset-4">Panduan KBLI 2025 Restoran, Kafe &amp; F&amp;B di Bali</Link></li>
          <li><a href="/open-data/kbli-2025.json" className="underline underline-offset-4">Unduh Dataset JSON</a> · <a href="/open-data/kbli-2025.csv" className="underline underline-offset-4">Unduh CSV</a> · <Link href="/id" className="underline underline-offset-4">Beranda Bali Zero Indonesia</Link></li>
        </ul>
      </nav>
    </article>
  );
}
