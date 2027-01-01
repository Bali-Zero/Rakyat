import type { Metadata } from "next";
import {
  buildLocalizedTaxFrRuMetadata,
  LocalizedTaxFrRuPage,
  TAX_SERVICE_ALTERNATES,
} from "../../../_lib/localized-tax-fr-ru";

export const revalidate = 3600;
const baseMeta = buildLocalizedTaxFrRuMetadata("fr");
export const metadata: Metadata = {
  ...baseMeta,
  alternates: {
    canonical: "https://balizero.com/fr/services/tax",
    languages: { ...TAX_SERVICE_ALTERNATES },
  },
};

export default function FrenchTaxServicePage() {
  return <LocalizedTaxFrRuPage locale="fr" />;
}
