import type { Metadata } from "next";
import {
  buildLocalizedPropertyMetadata,
  PROPERTY_SERVICE_ALTERNATES,
  LocalizedPropertyServicePage,
} from "../../../_lib/localized-property-service";

export const revalidate = 3600;
const baseMeta = buildLocalizedPropertyMetadata("it");
export const metadata: Metadata = {
  ...baseMeta,
  alternates: {
    canonical: "https://balizero.com/it/services/property",
    languages: { ...PROPERTY_SERVICE_ALTERNATES },
  },
};

export default function ItalianPropertyServicePage() {
  return <LocalizedPropertyServicePage locale="it" />;
}
