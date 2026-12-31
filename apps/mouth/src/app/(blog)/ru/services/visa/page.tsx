import type { Metadata } from "next";
import {
  buildLocalizedVisaFrRuMetadata,
  LocalizedVisaFrRuPage,
  VISA_FR_RU_ALTERNATES,
} from "../../../_lib/localized-visa-fr-ru";

export const revalidate = 3600;

export const metadata: Metadata = {
  ...buildLocalizedVisaFrRuMetadata("ru"),
  alternates: {
    canonical: "https://balizero.com/ru/services/visa",
    languages: { ...VISA_FR_RU_ALTERNATES },
  },
};

export default function RussianVisaServicePage() {
  return <LocalizedVisaFrRuPage locale="ru" />;
}
