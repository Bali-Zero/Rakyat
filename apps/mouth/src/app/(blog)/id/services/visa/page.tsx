import type { Metadata } from "next";
import {
  buildLocalizedVisaMetadata,
  VISA_SERVICE_ALTERNATES,
  LocalizedVisaServicePage,
} from "../../../_lib/localized-visa-service";

export const revalidate = 3600;
const baseMeta = buildLocalizedVisaMetadata("id");
export const metadata: Metadata = {
  ...baseMeta,
  alternates: {
    canonical: "https://balizero.com/id/services/visa",
    languages: { ...VISA_SERVICE_ALTERNATES },
  },
};

export default function IndonesianVisaServicePage() {
  return <LocalizedVisaServicePage locale="id" />;
}
