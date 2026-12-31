import type { Metadata } from "next";
import {
  buildLocalizedVisaFrRuMetadata,
  LocalizedVisaFrRuPage,
  VISA_FR_RU_ALTERNATES,
} from "../../../_lib/localized-visa-fr-ru";

export const revalidate = 3600;

export const metadata: Metadata = {
  ...buildLocalizedVisaFrRuMetadata("fr"),
  alternates: {
    canonical: "https://balizero.com/fr/services/visa",
    languages: { ...VISA_FR_RU_ALTERNATES },
  },
};

export default function FrenchVisaServicePage() {
  return <LocalizedVisaFrRuPage locale="fr" />;
}
