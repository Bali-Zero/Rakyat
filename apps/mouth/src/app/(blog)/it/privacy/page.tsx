import type { Metadata } from "next";
import { POLICY_ALTERNATES, policyMetadata } from "@/components/privacy/policy";
import { PrivacyPolicy } from "@/components/privacy/policy/PrivacyPolicy";

export const metadata: Metadata = {
  ...policyMetadata("it"),
  // Self-canonical, and written here: app/metadata-canonical.test.ts reads this file.
  alternates: {
    canonical: "https://balizero.com/it/privacy",
    languages: POLICY_ALTERNATES,
  },
};

export default function ItalianPrivacyPage() {
  return <PrivacyPolicy locale="it" />;
}
