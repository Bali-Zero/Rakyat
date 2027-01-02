import type { Language } from "@/lib/schemas/settings";
import type { NavSection } from "@/types/navigation";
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

const SIDEBAR_ITEM_KEY_BY_HREF: Record<
  string,
  keyof PortalCopy["sidebar"]["items"]
> = {
  "/portal": "dashboard",
  "/portal/process": "process",
  "/portal/vault": "vault",
  "/portal/messages": "messages",
  "/portal/companies": "companies",
  "/portal/visa": "visa",
  "/portal/taxes": "taxes",
  "/portal/lkpm": "lkpm",
  "/portal/billing": "billing",
  "/portal/profile": "profile",
  "/portal/family": "family",
  "/portal/settings": "settings",
  "/portal/partner/dashboard": "dashboard",
  "/portal/partner/referrals": "referrals",
  "/portal/partner/commissions": "commissions",
  "/portal/partner/profile": "profile",
};

const SIDEBAR_SECTION_KEY_BY_TITLE: Record<
  string,
  keyof PortalCopy["sidebar"]["sections"]
> = {
  Services: "services",
  Account: "account",
};

export function localizePortalNavigation(
  sections: NavSection[],
  copy: PortalCopy,
): NavSection[] {
  return sections.map((section) => {
    const sectionKey =
      section.title &&
      Object.prototype.hasOwnProperty.call(
        SIDEBAR_SECTION_KEY_BY_TITLE,
        section.title,
      )
        ? SIDEBAR_SECTION_KEY_BY_TITLE[section.title]
        : undefined;
    return {
      ...section,
      title: sectionKey ? copy.sidebar.sections[sectionKey] : section.title,
      items: section.items.map((item) => {
        const itemKey = Object.prototype.hasOwnProperty.call(
          SIDEBAR_ITEM_KEY_BY_HREF,
          item.href,
        )
          ? SIDEBAR_ITEM_KEY_BY_HREF[item.href]
          : undefined;
        return {
          ...item,
          title: itemKey ? copy.sidebar.items[itemKey] : item.title,
        };
      }),
    };
  });
}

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

function splitLongSpan(days: number): { years: number; months: number } {
  const whole = Math.max(0, Math.floor(days));
  const years = Math.floor(whole / 365);
  const months =
    years === 0
      ? Math.floor(whole / 30)
      : Math.min(11, Math.floor((whole % 365) / 30));
  return { years, months };
}

export function isSingularLongSpan(days: number): boolean {
  const { years, months } = splitLongSpan(days);
  return years === 1 && months === 0;
}

export function formatLocalizedLongSpan(
  days: number,
  copy: PortalCopy,
  language: Language = "en",
): string {
  const { years, months } = splitLongSpan(days);
  const monthText = formatTemplate(
    months === 1 ? copy.profile.spanMonthOne : copy.profile.spanMonths,
    { n: months },
  );
  if (years === 0) return monthText;

  const yearTemplate =
    language === "ru"
      ? (() => {
          const cat = new Intl.PluralRules("ru").select(years);
          if (cat === "one") return copy.profile.spanYearOne;
          if (cat === "few") return copy.profile.spanYears;
          return copy.profile.spanYearsMany;
        })()
      : years === 1
        ? copy.profile.spanYearOne
        : years >= 5
          ? copy.profile.spanYearsMany
          : copy.profile.spanYears;

  const yearText = formatTemplate(yearTemplate, { n: years });
  return months === 0 ? yearText : `${yearText} ${monthText}`;
}
