import type { Language } from "@/lib/schemas/settings";
import { useLanguage } from "@/hooks/useLanguage";
import type { PortalCopy } from "./types";
import { en } from "./en";
import { it } from "./it";
import { id } from "./id";
import { fr } from "./fr";
import { ru } from "./ru";

export type { PortalCopy } from "./types";

export const PORTAL_COPY: Record<Language, PortalCopy> = {
  en,
  it,
  id,
  fr,
  ru,
};

export function getPortalCopy(language: Language | null | undefined): PortalCopy {
  if (language && Object.prototype.hasOwnProperty.call(PORTAL_COPY, language)) {
    return PORTAL_COPY[language];
  }
  return en;
}

/**
 * Calls `useLanguage()` directly so every existing unit test that mocks
 * `@/hooks/useLanguage` keeps working with zero mock changes.
 */
export function usePortalCopy(): PortalCopy {
  const { language } = useLanguage();
  return getPortalCopy(language);
}

export function formatTemplate(
  template: string,
  values: Record<string, string | number>,
): string {
  return template.replace(/\{(\w+)\}/g, (_match, key: string) =>
    Object.prototype.hasOwnProperty.call(values, key)
      ? String(values[key])
      : `{${key}}`,
  );
}

export function translateNextStep(
  copy: PortalCopy,
  code: string | null | undefined,
  fallback: string | null | undefined,
): string | null {
  if (code && Object.prototype.hasOwnProperty.call(copy.hero.nextSteps, code)) {
    return copy.hero.nextSteps[code as keyof PortalCopy["hero"]["nextSteps"]];
  }
  return fallback ?? null;
}
