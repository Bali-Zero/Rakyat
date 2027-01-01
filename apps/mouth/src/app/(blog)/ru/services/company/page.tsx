import type { Metadata } from "next";
import {
  buildCompanyFrRuMetadata,
  COMPANY_FR_RU_ALTERNATES,
  LocalizedCompanyFrRuPage,
} from "../../../_lib/localized-company-fr-ru";

export const revalidate = 3600;
const baseMeta = buildCompanyFrRuMetadata("ru");
export const metadata: Metadata = {
  ...baseMeta,
  alternates: {
    canonical: "https://balizero.com/ru/services/company",
    languages: { ...COMPANY_FR_RU_ALTERNATES },
  },
};

export default function RussianCompanyServicePage() {
  return <LocalizedCompanyFrRuPage locale="ru" />;
}
