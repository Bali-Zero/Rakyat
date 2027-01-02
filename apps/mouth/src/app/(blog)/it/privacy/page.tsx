import type { Metadata } from "next";
import { POLICY_ALTERNATES, policyMetadata } from "@/components/privacy/policy";
import { PrivacyPolicy } from "@/components/privacy/policy/PrivacyPolicy";

export const metadata: Metadata = {
  ...policyMetadata("it"),
  // Written here: metadata-title-template.test.ts and metadata-canonical.test.ts read this file.
  title: "Informativa sulla privacy",
  alternates: {
    canonical: "https://balizero.com/it/privacy",
    languages: POLICY_ALTERNATES,
  },
};

export default function ItalianPrivacyPage() {
  return <PrivacyPolicy locale="it" />;
}
