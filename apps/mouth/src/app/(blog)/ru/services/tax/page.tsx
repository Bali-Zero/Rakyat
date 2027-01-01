import type { Metadata } from "next";
import {
  buildLocalizedTaxFrRuMetadata,
  LocalizedTaxFrRuPage,
  TAX_SERVICE_ALTERNATES,
} from "../../../_lib/localized-tax-fr-ru";

export const revalidate = 3600;
const baseMeta = buildLocalizedTaxFrRuMetadata("ru");
export const metadata: Metadata = {
  ...baseMeta,
  alternates: {
    canonical: "https://balizero.com/ru/services/tax",
    languages: { ...TAX_SERVICE_ALTERNATES },
  },
};

export default function RussianTaxServicePage() {
  return <LocalizedTaxFrRuPage locale="ru" />;
}
