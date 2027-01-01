import type { Metadata } from "next";
import {
  buildLocalizedVisaFrRuMetadata,
  VISA_SERVICE_ALTERNATES,
  LocalizedVisaFrRuPage,
} from "../../../_lib/localized-visa-fr-ru";

export const revalidate = 3600;
const baseMeta = buildLocalizedVisaFrRuMetadata("ru");
export const metadata: Metadata = {
  ...baseMeta,
  alternates: {
    canonical: "https://balizero.com/ru/services/visa",
    languages: { ...VISA_SERVICE_ALTERNATES },
  },
};

export default function RussianVisaServicePage() {
  return <LocalizedVisaFrRuPage locale="ru" />;
}
