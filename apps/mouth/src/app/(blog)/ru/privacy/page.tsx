import type { Metadata } from "next";
import { POLICY_ALTERNATES, policyMetadata } from "@/components/privacy/policy";
import { PrivacyPolicy } from "@/components/privacy/policy/PrivacyPolicy";

export const metadata: Metadata = {
  ...policyMetadata("ru"),
  // Self-canonical, and written here: app/metadata-canonical.test.ts reads this file.
  alternates: {
    canonical: "https://balizero.com/ru/privacy",
    languages: POLICY_ALTERNATES,
  },
};

export default function RussianPrivacyPage() {
  return <PrivacyPolicy locale="ru" />;
}
