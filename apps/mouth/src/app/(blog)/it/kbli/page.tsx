import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getSections } from "@/lib/kbli-data";
import { buildForeignOwnershipIndex, type BaliPostureTone } from "@/lib/kbli-foreign-index";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";

export const revalidate = 3600;

const PAGE_URL = "https://balizero.com/it/kbli";
const EN_INDEX_URL = "https://balizero.com/kbli/foreign-ownership-index";
const META_TITLE = "Codici KBLI 2025, Villa e Ristorante Bali | Bali Zero";
const PAGE_DESCRIPTION =
  "Verifica i codici KBLI 2025 (BPS 7/2025), il passaggio 55193 → 55203 per ville e 56101 ristoranti a Bali, quote PT PMA e rischio OSS PP 28/2025.";

export const metadata: Metadata = {
  title: { absolute: META_TITLE },
  description: PAGE_DESCRIPTION,
  alternates: {
    canonical: "https://balizero.com/it/kbli",
    languages: {
      en: EN_INDEX_URL,
      id: "https://balizero.com/id/kbli",
      it: PAGE_URL,
      "x-default": EN_INDEX_URL,
    },
  },
  openGraph: {
    title: META_TITLE,
    description: PAGE_DESCRIPTION,
    url: PAGE_URL,
    siteName: "Bali Zero",
    locale: "it_IT",
    type: "website",
    images: [{ url: "/static/og-image.jpg", width: 1024, height: 1024, alt: META_TITLE }],
  },
  twitter: { card: "summary_large_image", site: "@balizero", creator: "@balizero", title: META_TITLE, description: PAGE_DESCRIPTION },
};

function formatBaliPostureIt(tone: BaliPostureTone, rawPosture: string): string {
  if (/building area under 6,000 m²/i.test(rawPosture)) {
    return "Postura conservativa Bali: chiuso a PT PMA (superficie edificata inferiore a 6.000 m²)";
  }
  const byTone: Record<BaliPostureTone, string> = {
    closed: "Postura conservativa Bali: chiuso a PT PMA (verificare perimetro OSS)",
    caution: "Postura conservativa Bali: verificare lista OSS e zonizzazione",
    open: "Postura conservativa Bali: non in lista chiusa — verificare KKPR e zonizzazione",
    unverified: "Non verificato (verificare OSS e zonizzazione Bali)",
  };
  return byTone[tone];
}

function formatPmaCapIt(raw: string): string {
  if (raw === "Not verified") return "Non verificato";
  if (raw === "0% (Closed to PMA)") return "0% (Chiuso a PMA)";
  if (raw === "Special conditions") return "Condizioni speciali";
  if (raw === "Conditions apply") return "Con requisiti";
  return raw;
}

function formatRiskIt(raw: string): string {
  return raw === "Not classified" ? "Non classificato" : raw;
}

function buildItalianFaqs(summary: { totalCodes: number; pmaVerifiedCount: number; pmaUnverifiedCount: number }) {
  return [
    {
      q: "Cosa cambia da KBLI 2020 (55193) a KBLI 2025 (55203) per le ville a Bali?",
      a: "Con il Regolamento BPS n. 7/2025 il codice storico KBLI 2020 55193 (Vila) è confluito nel codice KBLI 2025 55203 (Aktivitas Vila). La gestione di ville è riservata in tutta l'Indonesia a cooperative e micro, piccole e medie imprese locali (UMKM) secondo l'Allegato II del Perpres 49/2021: quota estera 0% per PT PMA. Gli hotel hanno codici distinti (55101–55103), con proprie restrizioni a Bali.",
    },
    {
      q: "Quale codice KBLI 2025 serve per aprire un ristorante a Bali con PT PMA?",
      a: "Il codice principale per ristoranti è KBLI 56101 (Restoran), aperto al 100% a PT PMA: su scala piccola, media e grande il rischio è Menengah Tinggi e richiede NIB, Sertifikat Standar, certificazione igienico-sanitaria SLHS, verifica di zonizzazione KKPR ed eventuali licenze alcolici (SKPL/NPBBKC). I caffè (KBLI 56303) risultano invece chiusi a nuove PT PMA a Bali secondo la postura provinciale conservativa.",
    },
    {
      q: "Quali sono il capitale versato e il piano di investimento per codice KBLI di una PT PMA?",
      a: "Ai sensi del Regolamento BKPM 5/2025 come modificato dal Perka BKPM 7/2026 Art. 26, il capitale versato minimo (Modal Disetor) è di IDR 2,5 miliardi (vincolato sul conto bancario della società per almeno 12 mesi ai sensi dell'Art. 27(1), salvo acquisto di beni strumentali, costruzioni o macchinari) e la regola generale prevede un piano di investimento superiore a IDR 10 miliardi per codice KBLI a 5 cifre per sede (esclusi terreno ed edificio, con eccezioni settoriali di legge tra cui F&B aggregato per KBLI a 2 cifre per kabupaten/kota ex Art. 26(3)(b) e 26(4), e strutture ricettive comprensive di terreno ed edificio ex Art. 26(5)).",
    },
    {
      q: `Perché ${summary.pmaUnverifiedCount.toLocaleString("it-IT")} codici KBLI 2025 su ${summary.totalCodes.toLocaleString("it-IT")} sono segnati come NOT_VERIFIED?`,
      a: `KBLI 2025 (BPS 7/2025) è successivo al Perpres 10/2021 jo. 49/2021 basato su KBLI 2020. Oggi ${summary.pmaVerifiedCount.toLocaleString("it-IT")} codici hanno base normativa verificata per singolo codice, mentre ${summary.pmaUnverifiedCount.toLocaleString("it-IT")} restano NOT_VERIFIED fino a conferma ufficiale, senza mai presumere apertura 100% o 0%.`,
    },
  ] as const;
}

export default function ItalianKbliHubPage() {
  const { summary, entries } = buildForeignOwnershipIndex();
  const sections = getSections().filter((s) => s.codeCount > 0);
  const faqs = buildItalianFaqs(summary);

  const datasetJsonLd = {
    "@context": "https://schema.org",
    "@type": "Dataset",
    name: META_TITLE,
    description: PAGE_DESCRIPTION,
    url: PAGE_URL,
    inLanguage: "it",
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
    { label: "Codici KBLI 2025 Totali", value: summary.totalCodes.toLocaleString("it-IT") },
    { label: "PMA Verificati", value: summary.pmaVerifiedCount.toLocaleString("it-IT") },
    { label: "Non Verificati", value: summary.pmaUnverifiedCount.toLocaleString("it-IT") },
    { label: "Chiusi a Bali", value: summary.baliClosedCount.toLocaleString("it-IT") },
  ];

  return (
    <article lang="it" className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14 space-y-10">
      <ContentLangSync locale="it" />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(datasetJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(faqJsonLd) }} />
      <BreadcrumbJsonLd items={[{ name: "Home Italiano", url: "https://balizero.com/it" }, { name: "Codici KBLI 2025 & PT PMA", url: PAGE_URL }]} />

      <header className="space-y-4">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--text-secondary)]">
          KBLI 2025 · Regolamento BPS 7/2025 · Perpres 10/2021 jo. 49/2021 · PP 28/2025
        </p>
        <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">
          Codici KBLI 2025 a Bali: Ville (55193 → 55203), Ristoranti (56101) e Quote PT PMA
        </h1>
        <p className="text-base sm:text-lg leading-relaxed text-[var(--text-secondary)]">
          Consulta tutti i {summary.totalCodes.toLocaleString("it-IT")} codici attività <strong>KBLI 2025</strong> (BPS 7/2025), i limiti di proprietà straniera PT PMA (Perpres 10/2021 jo. 49/2021), le classi di rischio OSS RBA (PP 28/2025) e la postura provinciale di Bali prima di firmare un contratto di affitto o costituire società. Dataset aggiornato al {summary.datasetLastModified}.
        </p>
        <div className="flex flex-wrap gap-3 text-sm font-medium pt-1">
          <Link href="/kbli/foreign-ownership-index" className="rounded-xl bg-[#1a1a1a] px-4 py-2.5 text-white hover:opacity-90">
            Cerca tutti i {summary.totalCodes.toLocaleString("it-IT")} Codici (Indice Interattivo) →
          </Link>
          <Link href="/kbli/2020-to-2025" className="rounded-xl border border-[var(--border-default)] px-4 py-2.5 hover:opacity-80">Tabella KBLI 2020 → 2025 (55193 → 55203)</Link>
          <Link href="/it/services/company" className="rounded-xl border border-[var(--border-default)] px-4 py-2.5 hover:opacity-80">Aprire PT PMA &amp; Licenze OSS</Link>
        </div>
      </header>

      <section aria-label="Riepilogo Dataset KBLI 2025" className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {kpis.map((kpi) => (
          <div key={kpi.label} className="rounded-xl border border-[var(--border-default)] p-4">
            <div className="text-2xl font-extrabold">{kpi.value}</div>
            <div className="mt-1 text-xs text-[var(--text-secondary)]">{kpi.label}</div>
          </div>
        ))}
      </section>

      <section aria-labelledby="top-codes-it-heading" className="space-y-3">
        <h2 id="top-codes-it-heading" className="text-xl font-bold">50 Codici KBLI 2025 Selezionati per Investitori a Bali</h2>
        <p className="text-sm text-[var(--text-secondary)]">
          Include <strong>55203</strong> (ex KBLI 2020 55193 Vila), <strong>56101</strong> (Restoran), <strong>56303</strong> (Kafe) e hotel (55101/55102/55103 con soglia Bali sotto 6.000 m²). Clicca ogni codice per i dettagli normativi completi.
        </p>
        <div className="overflow-x-auto rounded-xl border border-[var(--border-default)]">
          <table className="w-full text-left text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-default)]">
                <th scope="col" className="px-3 py-3 font-semibold">Codice</th>
                <th scope="col" className="px-3 py-3 font-semibold">Attività (BPS 2025)</th>
                <th scope="col" className="px-3 py-3 font-semibold">Stato PMA</th>
                <th scope="col" className="px-3 py-3 font-semibold">Rischio PP 28/2025</th>
                <th scope="col" className="px-3 py-3 font-semibold">Postura Bali</th>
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
                  <td className="px-3 py-2.5 whitespace-nowrap">{entry.pmaDisplayStatus} ({formatPmaCapIt(entry.pmaMaxForeignDisplay)})</td>
                  <td className="px-3 py-2.5">{formatRiskIt(entry.riskTiers)}</td>
                  <td className="px-3 py-2.5 text-xs">{formatBaliPostureIt(entry.baliTone, entry.baliPosture)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="sectors-it-heading" className="space-y-3">
        <h2 id="sectors-it-heading" className="text-xl font-bold">Esplora i {sections.length} Settori Economici KBLI 2025</h2>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          {sections.map((s) => (
            <Link key={s.id} href={`/kbli/sectors/${s.id}`} className="rounded-xl border border-[var(--border-default)] p-3.5 text-sm hover:opacity-80">
              <span className="font-mono font-bold">Settore {s.id}</span> · <span lang="en">{s.nameEn}</span>{" "}
              <span className="text-xs text-[var(--text-secondary)]">({s.codeCount} codici)</span>
            </Link>
          ))}
        </div>
      </section>

      <section aria-labelledby="faq-it-heading" className="space-y-4">
        <h2 id="faq-it-heading" className="text-xl font-bold">Domande Frequenti (FAQ)</h2>
        <div className="space-y-3">
          {faqs.map((item) => (
            <div key={item.q} className="rounded-xl border border-[var(--border-default)] p-4">
              <h3 className="text-base font-semibold">{item.q}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">{item.a}</p>
            </div>
          ))}
        </div>
      </section>

      <nav aria-label="Fonti Ufficiali e Guide Correlate" className="rounded-xl border border-[var(--border-default)] p-5 text-sm space-y-2">
        <p className="font-semibold">Fonti Ufficiali, Responsabili &amp; Guide in Italiano</p>
        <p className="text-xs text-[var(--text-secondary)]">
          Fonti: <a href="https://www.bps.go.id/" target="_blank" rel="noopener noreferrer" className="underline">BPS (Reg. 7/2025)</a> · <a href="https://oss.go.id/" target="_blank" rel="noopener noreferrer" className="underline">OSS RBA (PP 28/2025)</a> · <a href="https://peraturan.bpk.go.id/Download/426840/Perka%20BKPM%20No%207%20Tahun%202026.pdf" target="_blank" rel="noopener noreferrer" className="underline">Perka BKPM 7/2026 Art. 26</a>. Supervisione: <Link href="/team" className="underline">Adit (Director)</Link> &amp; <Link href="/team" className="underline">Dian Purnomo (Corporate Manager)</Link>.
        </p>
        <ul className="list-disc pl-5 space-y-1">
          <li><Link href="/it/business/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing" className="underline underline-offset-4">Aprire una PT PMA a Bali: Costi, Capitale e Compliance</Link></li>
          <li><Link href="/it/business/kbli-2025-food-beverage-fnb" className="underline underline-offset-4">Guida KBLI 2025 Ristoranti, Bar e Caffè a Bali</Link></li>
          <li><a href="/open-data/kbli-2025.json" className="underline underline-offset-4">Dataset JSON</a> · <a href="/open-data/kbli-2025.csv" className="underline underline-offset-4">CSV</a> · <Link href="/it" className="underline underline-offset-4">Home Bali Zero Italiano</Link></li>
        </ul>
      </nav>
    </article>
  );
}
