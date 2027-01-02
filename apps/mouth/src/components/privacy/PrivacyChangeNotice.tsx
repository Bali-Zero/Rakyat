"use client";

import { useEffect, useState } from "react";

import type { Locale } from "@/i18n/types";
import { policyPath } from "./policy/path";

const CHANGED_FROM = Date.parse("2027-01-16T00:00:00+08:00");
const GONE_FROM = Date.parse("2027-02-16T00:00:00+08:00");

const TEXTS: Record<
  Locale,
  { page: string; ours: string; next: string; done: string; what: string }
> = {
  en: {
    page: "this page",
    ours: "our privacy page",
    next: "From 16 January 2027 {page} changes:",
    done: "On 16 January 2027 {page} changed:",
    what: "it says more precisely what data we keep, where it goes and for how long, and you can ask for yours from here.",
  },
  id: {
    page: "halaman ini",
    ours: "halaman privasi kami",
    next: "Mulai 16 Januari 2027 {page} berubah:",
    done: "Pada 16 Januari 2027 {page} telah berubah:",
    what: "isinya menjelaskan dengan lebih tepat data apa yang kami simpan, ke mana data itu dikirim dan berapa lama disimpan, dan dari sini Anda bisa meminta data Anda.",
  },
  it: {
    page: "questa pagina",
    ours: "la nostra pagina privacy",
    next: "Dal 16 gennaio 2027 {page} cambia:",
    done: "Il 16 gennaio 2027 {page} è cambiata:",
    what: "dice con più precisione quali dati teniamo, dove vanno e per quanto tempo, e da qui puoi chiedere i tuoi.",
  },
  ru: {
    page: "эта страница",
    ours: "наша страница о конфиденциальности",
    next: "С 16 января 2027 года {page} меняется:",
    done: "16 января 2027 года {page} изменилась:",
    what: "в ней точнее сказано, какие данные мы храним, куда они передаются и как долго, и отсюда можно запросить свои.",
  },
  fr: {
    page: "cette page",
    ours: "notre page de confidentialité",
    next: "À partir du 16 janvier 2027, {page} change :",
    done: "Le 16 janvier 2027, {page} a changé :",
    what: "elle précise quelles données nous conservons, où elles vont et pendant combien de temps, et vous pouvez demander les vôtres d’ici.",
  },
};

/**
 * One line about the new privacy page, until 15 February 2027 in Bali. The pages are prerendered,
 * so the date is read after mount; until then the line holds its place unseen.
 */
export function PrivacyChangeNotice({
  locale,
  portal = false,
}: {
  locale: Locale;
  portal?: boolean;
}) {
  const [now, setNow] = useState<number>();
  useEffect(() => setNow(Date.now()), []);
  if (now !== undefined && now >= GONE_FROM) return null;

  const { page, ours, next, done, what } = TEXTS[locale];
  const line = `${(now !== undefined && now >= CHANGED_FROM ? done : next).replace("{page}", portal ? ours : page)} ${what}`;

  return (
    <p
      lang={locale}
      className={`border-l-2 border-current pl-3 text-sm ${portal ? "mb-5 text-[var(--bz-text-1)]" : "mb-8 text-[var(--text-primary)]"} ${now === undefined ? "invisible" : ""}`}
    >
      {portal ? (
        <a href={policyPath(locale)} className="underline">
          {line}
        </a>
      ) : (
        line
      )}
    </p>
  );
}
