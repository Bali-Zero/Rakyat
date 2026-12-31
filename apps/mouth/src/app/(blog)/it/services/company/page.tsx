import type { Metadata } from "next";
import {
  buildLocalizedCompanyMetadata,
  COMPANY_SERVICE_ALTERNATES,
  LocalizedCompanyServicePage,
} from "../../../_lib/localized-company-service";

export const revalidate = 3600;
const baseMeta = buildLocalizedCompanyMetadata("it");
export const metadata: Metadata = {
  ...baseMeta,
  alternates: {
    canonical: "https://balizero.com/it/services/company",
    languages: { ...COMPANY_SERVICE_ALTERNATES },
  },
};

export default function ItalianCompanyServicePage() {
  return <LocalizedCompanyServicePage locale="it" />;
}
