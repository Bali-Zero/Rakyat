import type { Metadata } from "next";
import {
  buildLocalizedPropertyIdRuMetadata,
  LocalizedPropertyIdRuPage,
  PROPERTY_ID_RU_ALTERNATES,
} from "../../../_lib/localized-property-id-ru";

export const revalidate = 3600;

export const metadata: Metadata = {
  ...buildLocalizedPropertyIdRuMetadata("ru"),
  alternates: {
    canonical: "https://balizero.com/ru/services/property",
    languages: { ...PROPERTY_ID_RU_ALTERNATES },
  },
};

export default function RussianPropertyServicePage() {
  return <LocalizedPropertyIdRuPage locale="ru" />;
}
