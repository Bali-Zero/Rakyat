import type { Metadata } from "next";
import { POLICY_ALTERNATES, policyMetadata } from "@/components/privacy/policy";
import { PrivacyPolicy } from "@/components/privacy/policy/PrivacyPolicy";

export const metadata: Metadata = {
  ...policyMetadata("fr"),
  // Written here: metadata-title-template.test.ts and metadata-canonical.test.ts read this file.
  title: "Politique de confidentialité",
  alternates: {
    canonical: "https://balizero.com/fr/privacy",
    languages: POLICY_ALTERNATES,
  },
};

export default function FrenchPrivacyPage() {
  return <PrivacyPolicy locale="fr" />;
}
