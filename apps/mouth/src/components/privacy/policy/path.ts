import type { Locale } from "@/i18n/types";

export const policyPath = (locale: Locale) =>
  locale === "en" ? "/privacy" : `/${locale}/privacy`;
