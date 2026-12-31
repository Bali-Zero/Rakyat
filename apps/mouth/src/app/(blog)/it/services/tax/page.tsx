import type { Metadata } from "next";
import {
  buildLocalizedTaxMetadata,
  TAX_SERVICE_ALTERNATES,
  LocalizedTaxServicePage,
} from "../../../_lib/localized-tax-service";

export const revalidate = 3600;
const baseMeta = buildLocalizedTaxMetadata("it");
export const metadata: Metadata = {
  ...baseMeta,
  alternates: {
    canonical: "https://balizero.com/it/services/tax",
    languages: { ...TAX_SERVICE_ALTERNATES },
  },
};

export default function ItalianTaxServicePage() {
  return <LocalizedTaxServicePage locale="it" />;
}
