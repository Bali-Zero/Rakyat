import type { Metadata } from "next";
import {
  buildLocalizedVisaMetadata,
  LocalizedVisaServicePage,
} from "@/app/(blog)/_lib/localized-visa-service";

export const revalidate = 3600;
export const metadata: Metadata = buildLocalizedVisaMetadata("id");

export default function IndonesianVisaServicePage() {
  return <LocalizedVisaServicePage locale="id" />;
}
