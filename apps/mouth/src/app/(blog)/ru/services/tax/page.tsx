import type { Metadata } from "next";
import {
  buildLocalizedTaxFrRuMetadata,
  LocalizedTaxFrRuPage,
} from "../../../_lib/localized-tax-fr-ru";

export const revalidate = 3600;
export const metadata: Metadata = buildLocalizedTaxFrRuMetadata("ru");

export default function RussianTaxServicePage() {
  return <LocalizedTaxFrRuPage locale="ru" />;
}
