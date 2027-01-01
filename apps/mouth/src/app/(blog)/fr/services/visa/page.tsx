import type { Metadata } from "next";
import {
  buildLocalizedVisaFrMetadata,
  VISA_SERVICE_ALTERNATES,
  LocalizedVisaFrPage,
} from "../../../_lib/localized-visa-fr-ru";

export const revalidate = 3600;
const baseMeta = buildLocalizedVisaFrMetadata("fr");
export const metadata: Metadata = {
  ...baseMeta,
  alternates: {
    canonical: "https://balizero.com/fr/services/visa",
    languages: { ...VISA_SERVICE_ALTERNATES },
  },
};

export default function FrenchVisaServicePage() {
  return <LocalizedVisaFrPage locale="fr" />;
}
