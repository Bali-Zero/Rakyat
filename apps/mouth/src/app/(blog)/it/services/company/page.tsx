import type { Metadata } from "next";
import {
  buildLocalizedCompanyMetadata,
  LocalizedCompanyServicePage,
} from "@/app/(blog)/_lib/localized-company-service";

export const revalidate = 3600;
export const metadata: Metadata = buildLocalizedCompanyMetadata("it");

export default function ItalianCompanyServicePage() {
  return <LocalizedCompanyServicePage locale="it" />;
}
