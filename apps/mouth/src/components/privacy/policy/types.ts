/**
 * The privacy policy, one file per language with the same shape. Text may hold **bold** and
 * [links](/path); `PrivacyPolicy.tsx` reads nothing else.
 */
export type PolicyBlock =
  | { p: string }
  | { h: string }
  | { list: string[] }
  | { table: { head: string[]; rows: string[][] } };

export interface PolicySection {
  title: string;
  blocks: PolicyBlock[];
}

export interface Policy {
  title: string;
  description: string;
  eyebrow: string;
  updated: string;
  lead: string;
  sections: PolicySection[];
}
