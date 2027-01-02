"use client";

import { useEffect, useState } from "react";

import type { Locale } from "@/i18n/types";
import { policyPath } from "./policy/path";

const GONE_FROM = Date.parse("2027-02-16T00:00:00+08:00");

const TEXTS: Record<Locale, { page: string; ours: string; what: string }> = {
  en: {
    page: "This page changed in January 2027:",
    ours: "Our privacy page changed in January 2027:",
    what: "it says more precisely what data we keep, where it goes and for how long, and you can ask for yours from here.",
  },
  id: {
    page: "Halaman ini berubah pada Januari 2027:",
    ours: "Halaman privasi kami berubah pada Januari 2027:",
    what: "isinya menjelaskan dengan lebih tepat data apa yang kami simpan, ke mana data itu dikirim dan berapa lama disimpan, dan dari sini Anda bisa meminta data Anda.",
  },
  it: {
    page: "Questa pagina è cambiata a gennaio 2027:",
    ours: "La nostra pagina privacy è cambiata a gennaio 2027:",
    what: "dice con più precisione quali dati teniamo, dove vanno e per quanto tempo, e da qui puoi chiedere i tuoi.",
  },
  ru: {
    page: "Эта страница изменилась в январе 2027 года:",
    ours: "Наша страница о конфиденциальности изменилась в январе 2027 года:",
    what: "в ней точнее сказано, какие данные мы храним, куда они передаются и как долго, и отсюда можно запросить свои.",
  },
  fr: {
    page: "Cette page a changé en janvier 2027 :",
    ours: "Notre page de confidentialité a changé en janvier 2027 :",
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

  const { page, ours, what } = TEXTS[locale];

  return (
    <p
      lang={locale}
      className={`border-l-2 border-current pl-3 text-sm ${portal ? "mb-5 text-[var(--bz-text-1)]" : "mb-8 text-[var(--text-primary)]"} ${now === undefined ? "invisible" : ""}`}
    >
      {portal ? (
        <a href={policyPath(locale)} className="underline">
          {ours} {what}
        </a>
      ) : (
        <>
          {page} {what}
        </>
      )}
    </p>
  );
}
