import type { Metadata } from "next";
import {
  buildCompanyServiceMetadata,
  COMPANY_SERVICE_ALTERNATES,
  LocalizedCompanyServicePage,
} from "../../../_lib/localized-company-service";

export const revalidate = 3600;
const baseMeta = buildCompanyServiceMetadata("id");
export const metadata: Metadata = {
  ...baseMeta,
  alternates: {
    canonical: "https://balizero.com/id/services/company",
    languages: { ...COMPANY_SERVICE_ALTERNATES },
  },
};

export default function IndonesianCompanyServicePage() {
  return <LocalizedCompanyServicePage locale="id" />;
}
