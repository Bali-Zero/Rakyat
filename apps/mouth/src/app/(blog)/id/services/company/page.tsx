import type { Metadata } from "next";
import {
  buildLocalizedCompanyMetadata,
  LocalizedCompanyServicePage,
} from "@/app/(blog)/_lib/localized-company-service";

export const revalidate = 3600;
export const metadata: Metadata = buildLocalizedCompanyMetadata("id");

export default function IndonesianCompanyServicePage() {
  return <LocalizedCompanyServicePage locale="id" />;
}
