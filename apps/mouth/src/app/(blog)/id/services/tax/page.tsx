import type { Metadata } from "next";
import {
  buildLocalizedTaxMetadata,
  TAX_SERVICE_ALTERNATES,
  LocalizedTaxServicePage,
} from "../../../_lib/localized-tax-service";

export const revalidate = 3600;
const baseMeta = buildLocalizedTaxMetadata("id");
export const metadata: Metadata = {
  ...baseMeta,
  alternates: {
    canonical: "https://balizero.com/id/services/tax",
    languages: { ...TAX_SERVICE_ALTERNATES },
  },
};

export default function IndonesianTaxServicePage() {
  return <LocalizedTaxServicePage locale="id" />;
}
