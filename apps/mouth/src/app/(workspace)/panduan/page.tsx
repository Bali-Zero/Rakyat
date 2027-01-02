import type { Metadata } from "next";
import Link from "next/link";
import {
  LedgerSection,
  Masthead,
  Notice,
  NumberedList,
  SERIF,
} from "@/components/workspace/r19";
import { BASICS, DEPARTMENTS } from "./_lib/content";

export const metadata: Metadata = {
  title: "Panduan Kita",
  robots: { index: false, follow: false },
};

/**
 * The guide's front door: the morning basics every member shares, then one
 * card per department. Every card opens a page that reads in about two
 * minutes on a phone.
 */
export default function PanduanIndexPage() {
  return (
    <div className="mx-auto w-full max-w-[720px] pb-10">
      <Masthead
        eyebrow="PANDUAN KITA"
        title="Cara pakai Kita"
        sub="Panduan kerja untuk tim Bali Zero. Pilih divisimu, baca dua menit, langsung siap kerja."
      />

      <LedgerSection n={1} title="Untuk semua orang">
        <NumberedList
          items={BASICS.map((item, i) => ({
            id: `basic-${i}`,
            title: item.href ? (
              <Link
                href={item.href}
                className="underline decoration-[var(--bz-border-hover)] underline-offset-2 transition-colors hover:text-[var(--bz-copper-text)]"
              >
                {item.text}
              </Link>
            ) : (
              item.text
            ),
            detail: item.detail,
          }))}
        />
      </LedgerSection>

      <LedgerSection n={2} title="Pilih divisimu" className="mt-6">
        <div className="grid gap-3 pt-3 sm:grid-cols-2">
          {DEPARTMENTS.map((dept) => (
            <Link
              key={dept.slug}
              href={`/panduan/${dept.slug}`}
              className="block rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] p-4 transition-colors hover:border-[var(--bz-border-hover)] hover:bg-[var(--bz-card-hover)]"
            >
              <span className="block text-[15px] font-semibold" style={SERIF}>
                {dept.title}
              </span>
              <span className="mt-1 block text-[12px] leading-relaxed text-[var(--tx-secondary)]">
                {dept.who}
              </span>
            </Link>
          ))}
        </div>
      </LedgerSection>

      <Notice tone="wait" className="mt-6">
        Panduan ini mengikuti tampilan Kita saat ini. Kalau tampilan di
        layarmu berbeda, ikuti petunjuk di layar dulu, lalu tanya{" "}
        <strong style={SERIF}>Zantara</strong> di menu kiri (⌘J / Ctrl+J).
      </Notice>
    </div>
  );
}
