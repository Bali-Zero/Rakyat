import type { Metadata } from "next";
import { POLICY_ALTERNATES, policyMetadata } from "@/components/privacy/policy";
import { PrivacyPolicy } from "@/components/privacy/policy/PrivacyPolicy";

export const metadata: Metadata = {
  ...policyMetadata("id"),
  // Self-canonical, and written here: app/metadata-canonical.test.ts reads this file.
  alternates: {
    canonical: "https://balizero.com/id/privacy",
    languages: POLICY_ALTERNATES,
  },
};

export default function IndonesianPrivacyPage() {
  return <PrivacyPolicy locale="id" />;
}
