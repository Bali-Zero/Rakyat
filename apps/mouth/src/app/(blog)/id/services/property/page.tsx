import type { Metadata } from "next";
import {
  buildLocalizedPropertyIdRuMetadata,
  LocalizedPropertyIdRuPage,
  PROPERTY_ID_RU_ALTERNATES,
} from "../../../_lib/localized-property-id-ru";

export const revalidate = 3600;

export const metadata: Metadata = {
  ...buildLocalizedPropertyIdRuMetadata("id"),
  alternates: {
    canonical: "https://balizero.com/id/services/property",
    languages: { ...PROPERTY_ID_RU_ALTERNATES },
  },
};

export default function IndonesianPropertyServicePage() {
  return <LocalizedPropertyIdRuPage locale="id" />;
}
