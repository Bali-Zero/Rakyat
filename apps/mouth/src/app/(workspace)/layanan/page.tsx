"use client";

import { useMemo, useState } from "react";
import { Check, ChevronDown, ChevronUp, Copy, Search } from "lucide-react";
import { cn } from "@/lib/utils";
import {
  CARD,
  EYEBROW,
  EmptyState,
  FOCUS,
  Masthead,
  StatePill,
} from "@/components/workspace/r19";
import {
  CATEGORY_LABELS,
  PLAYBOOK_SERVICES_2027,
  resolvePlaybookPrice,
  type PlaybookCategory,
  type PlaybookServiceCard,
} from "./_lib/playbook-data";

type FilterCategory = PlaybookCategory | "all";

const CATEGORIES: readonly FilterCategory[] = [
  "all",
  "visa",
  "company",
  "tax",
  "property",
  "compliance",
];

function matchesQuery(card: PlaybookServiceCard, rawQuery: string): boolean {
  const q = rawQuery.trim().toLowerCase();
  if (!q) return true;
  const tokens = q.split(/\s+/).filter(Boolean);
  const haystack = [
    card.code,
    card.title,
    card.ringkasan,
    card.estimasiWaktu,
    ...card.aturan2027,
    ...card.dokumenKlien,
    ...card.jebakanFatal,
    ...card.sumberHukum,
    ...card.kataKunci,
  ]
    .join(" ")
    .toLowerCase();
  return tokens.every((t) => haystack.includes(t));
}

function buildDocsClipboardText(card: PlaybookServiceCard): string {
  const bullets = card.dokumenKlien.map((doc, i) => `${i + 1}. ${doc}`).join("\n");
  return `Dokumen yang dibutuhkan untuk ${card.title} (${card.code}):\n${bullets}`;
}

export default function LayananPlaybookPage() {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<FilterCategory>("all");
  const [openIds, setOpenIds] = useState<Record<string, boolean>>({});
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const counts = useMemo(() => {
    const map: Record<FilterCategory, number> = {
      all: PLAYBOOK_SERVICES_2027.length,
      visa: 0,
      company: 0,
      tax: 0,
      property: 0,
      compliance: 0,
    };
    for (const card of PLAYBOOK_SERVICES_2027) {
      map[card.category] += 1;
    }
    return map;
  }, []);

  const filtered = useMemo(() => {
    return PLAYBOOK_SERVICES_2027.filter(
      (card) =>
        (category === "all" || card.category === category) &&
        matchesQuery(card, query),
    );
  }, [category, query]);

  const toggleCard = (id: string) => {
    setOpenIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleCopyDocs = async (card: PlaybookServiceCard) => {
    const text = buildDocsClipboardText(card);
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(card.id);
      window.setTimeout(() => {
        setCopiedId((current) => (current === card.id ? null : current));
      }, 2000);
    } catch {
      // Clipboard API unavailable in restricted contexts; fail quietly.
    }
  };

  return (
    <div className="space-y-5 p-4 md:p-6">
      <Masthead
        eyebrow="Playbook Tim · 2027"
        title="Playbook Layanan 2027"
        sub="20 layanan utama Bali Zero dalam Bahasa Indonesia: aturan 2027 terverifikasi sumber resmi, tarif live katalog, dokumen klien, dan jebakan fatal."
      />

      {/* Search + category filters */}
      <div className="space-y-3">
        <div className="relative">
          <Search
            aria-hidden="true"
            size={16}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--tx-secondary)]"
          />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Cari layanan, kode visa, atau aturan (mis. E23, C1, CoreTax, Perpres 117, SLHS, B211A)..."
            aria-label="Cari layanan di Playbook 2027"
            className={cn(
              "w-full rounded-lg border border-[var(--line-control)] bg-[var(--bz-card)] py-2.5 pl-9 pr-3 text-sm text-[var(--tx-pure)] placeholder:text-[var(--tx-secondary)]",
              FOCUS,
            )}
          />
        </div>

        <div
          role="group"
          aria-label="Filter kategori layanan"
          className="flex flex-wrap gap-2"
        >
          {CATEGORIES.map((cat) => {
            const active = category === cat;
            return (
              <StatePill
                key={cat}
                tone="wait"
                label={`${CATEGORY_LABELS[cat]} (${counts[cat]})`}
                pressed={active}
                onClick={() => setCategory(cat)}
              />
            );
          })}
        </div>
      </div>

      {/* Results count */}
      <p className="text-xs text-[var(--tx-secondary)]" aria-live="polite">
        Menampilkan {filtered.length} dari {PLAYBOOK_SERVICES_2027.length} layanan
        terverifikasi 2027 · Tarif dibaca langsung dari katalog resmi Bali Zero.
      </p>

      {/* Cards list */}
      {filtered.length === 0 ? (
        <EmptyState
          action={
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setCategory("all");
              }}
              className={cn(
                "rounded border border-[var(--line-control)] px-3 py-1.5 text-xs font-medium text-[var(--tx-pure)]",
                FOCUS,
              )}
            >
              Reset pencarian
            </button>
          }
        >
          Layanan tidak ditemukan. Coba kata kunci lain (E23, PT PMA, CoreTax,
          SKTT, SLHS, atau Leasehold).
        </EmptyState>
      ) : (
        <div className="space-y-3">
          {filtered.map((card) => {
            const isOpen = Boolean(openIds[card.id]);
            const headlinePrice =
              card.skus.length > 0
                ? resolvePlaybookPrice(card.skus[0])
                : "Sesuai transaksi";

            return (
              <article key={card.id} className={cn(CARD, "overflow-hidden")}>
                <button
                  type="button"
                  aria-expanded={isOpen}
                  aria-controls={`playbook-panel-${card.id}`}
                  onClick={() => toggleCard(card.id)}
                  className={cn(
                    "flex w-full items-start justify-between gap-3 p-4 text-left transition-opacity hover:opacity-90",
                    FOCUS,
                  )}
                >
                  <div className="min-w-0 flex-1 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatePill tone="ours" label={card.code} />
                      <span className={EYEBROW}>
                        {CATEGORY_LABELS[card.category]}
                      </span>
                      <StatePill tone="ok" label={headlinePrice} />
                    </div>
                    <h2 className="text-base font-semibold leading-snug text-[var(--tx-pure)]">
                      {card.title}
                    </h2>
                    <p className="text-sm leading-relaxed text-[var(--tx-secondary)]">
                      {card.ringkasan}
                    </p>
                    <p className="text-xs text-[var(--tx-secondary)]">
                      Estimasi waktu: {card.estimasiWaktu}
                    </p>
                  </div>
                  <span
                    aria-hidden="true"
                    className="mt-1 shrink-0 text-[var(--tx-secondary)]"
                  >
                    {isOpen ? (
                      <ChevronUp size={18} />
                    ) : (
                      <ChevronDown size={18} />
                    )}
                  </span>
                </button>

                {isOpen && (
                  <div
                    id={`playbook-panel-${card.id}`}
                    className="space-y-5 border-t border-[var(--bz-border)] p-4 text-sm"
                  >
                    {/* Live prices */}
                    <section className="space-y-2">
                      <h3 className={EYEBROW}>Tarif Resmi Live Bali Zero</h3>
                      {card.skus.length > 0 ? (
                        <div className="grid gap-2 sm:grid-cols-2">
                          {card.skus.map((sku) => (
                            <div
                              key={`${sku.category}:${sku.key}`}
                              className="flex items-center justify-between gap-2 rounded border border-[var(--bz-border)] px-3 py-2"
                            >
                              <span className="text-xs text-[var(--tx-secondary)]">
                                {sku.label}
                              </span>
                              <span className="font-semibold tabular-nums text-[var(--tx-pure)]">
                                {resolvePlaybookPrice(sku)}
                              </span>
                            </div>
                          ))}
                        </div>
                      ) : null}
                      {card.catatanHarga ? (
                        <p className="text-xs text-[var(--tx-secondary)]">
                          {card.catatanHarga}
                        </p>
                      ) : null}
                    </section>

                    {/* 2027 Rules */}
                    <section className="space-y-2">
                      <h3 className={EYEBROW}>Aturan Resmi 2027</h3>
                      <ul className="list-disc space-y-1.5 pl-5 text-[var(--tx-pure)]">
                        {card.aturan2027.map((rule) => (
                          <li key={rule} className="leading-relaxed">
                            {rule}
                          </li>
                        ))}
                      </ul>
                    </section>

                    {/* Client Documents + Copy button */}
                    <section className="space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h3 className={EYEBROW}>
                          Dokumen yang Diminta dari Klien
                        </h3>
                        <button
                          type="button"
                          onClick={() => void handleCopyDocs(card)}
                          className={cn(
                            "inline-flex items-center gap-1.5 rounded border border-[var(--line-control)] px-2.5 py-1 text-xs font-medium text-[var(--tx-pure)] hover:border-[var(--tx-pure)]",
                            FOCUS,
                          )}
                        >
                          {copiedId === card.id ? (
                            <>
                              <Check size={13} aria-hidden="true" />
                              Tersalin
                            </>
                          ) : (
                            <>
                              <Copy size={13} aria-hidden="true" />
                              Salin daftar dokumen
                            </>
                          )}
                        </button>
                      </div>
                      <ul className="list-disc space-y-1 pl-5 text-[var(--tx-pure)]">
                        {card.dokumenKlien.map((doc) => (
                          <li key={doc} className="leading-relaxed">
                            {doc}
                          </li>
                        ))}
                      </ul>
                    </section>

                    {/* 3 Fatal Traps */}
                    <section className="space-y-2 rounded-md border border-[var(--bz-copper-text)] p-3">
                      <h3 className="text-[10px] font-[650] uppercase tracking-[0.14em] text-[var(--bz-copper-text)]">
                        Jebakan Fatal yang Harus Dihindari
                      </h3>
                      <ul className="list-disc space-y-1.5 pl-5 text-[var(--tx-pure)]">
                        {card.jebakanFatal.map((trap) => (
                          <li key={trap} className="leading-relaxed">
                            {trap}
                          </li>
                        ))}
                      </ul>
                    </section>

                    {/* Official Legal Sources */}
                    <section className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--bz-border)] pt-3 text-xs text-[var(--tx-secondary)]">
                      <div>
                        <span className="font-semibold text-[var(--tx-pure)]">
                          Sumber hukum:{" "}
                        </span>
                        {card.sumberHukum.join(" · ")}
                      </div>
                      <span>Verifikasi: {card.verifikasi}</span>
                    </section>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
