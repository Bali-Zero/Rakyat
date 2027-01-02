import type { Metadata } from "next";
import { POLICY_ALTERNATES, policyMetadata } from "@/components/privacy/policy";
import { PrivacyPolicy } from "@/components/privacy/policy/PrivacyPolicy";

export const metadata: Metadata = {
  ...policyMetadata("en"),
  // Written here: metadata-title-template.test.ts and metadata-canonical.test.ts read this file.
  title: "Privacy Policy",
  alternates: {
    canonical: "https://balizero.com/privacy",
    languages: POLICY_ALTERNATES,
  },
};

export default function PrivacyPolicyPage() {
  return <PrivacyPolicy locale="en" />;
}
