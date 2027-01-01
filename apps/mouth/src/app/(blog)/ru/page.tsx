import type { Metadata } from "next";
import {
  buildLocaleHubMetadata,
  LOCALE_HOME_ALTERNATES,
  LocaleHomeHub,
} from "@/app/(blog)/_lib/locale-home-hub";

export const revalidate = 3600;

const baseMeta = buildLocaleHubMetadata("ru");

export const metadata: Metadata = {
  ...baseMeta,
  alternates: {
    canonical: "https://balizero.com/ru",
    languages: { ...LOCALE_HOME_ALTERNATES },
  },
};

export default function RussianHomePage() {
  return <LocaleHomeHub locale="ru" />;
}
