import type { Metadata } from "next";
import { POLICY_ALTERNATES, policyMetadata } from "@/components/privacy/policy";
import { PrivacyPolicy } from "@/components/privacy/policy/PrivacyPolicy";

export const metadata: Metadata = {
  ...policyMetadata("ru"),
  // Written here: metadata-title-template.test.ts and metadata-canonical.test.ts read this file.
  title: "Политика конфиденциальности",
  alternates: {
    canonical: "https://balizero.com/ru/privacy",
    languages: POLICY_ALTERNATES,
  },
};

export default function RussianPrivacyPage() {
  return <PrivacyPolicy locale="ru" />;
}
