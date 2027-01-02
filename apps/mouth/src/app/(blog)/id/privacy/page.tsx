import type { Metadata } from "next";
import { POLICY_ALTERNATES, policyMetadata } from "@/components/privacy/policy";
import { PrivacyPolicy } from "@/components/privacy/policy/PrivacyPolicy";

export const metadata: Metadata = {
  ...policyMetadata("id"),
  // Written here: metadata-title-template.test.ts and metadata-canonical.test.ts read this file.
  title: "Kebijakan Privasi",
  alternates: {
    canonical: "https://balizero.com/id/privacy",
    languages: POLICY_ALTERNATES,
  },
};

export default function IndonesianPrivacyPage() {
  return <PrivacyPolicy locale="id" />;
}
