import type { Metadata } from "next";
import {
  buildLocalizedVisaMetadata,
  LocalizedVisaServicePage,
} from "@/app/(blog)/_lib/localized-visa-service";

export const revalidate = 3600;
export const metadata: Metadata = buildLocalizedVisaMetadata("it");

export default function ItalianVisaServicePage() {
  return <LocalizedVisaServicePage locale="it" />;
}
