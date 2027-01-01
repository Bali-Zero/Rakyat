const ORIGIN = "https://balizero.com";

export const LOCALE_HOME_ALTERNATES = {
  en: ORIGIN,
  id: `${ORIGIN}/id`,
  it: `${ORIGIN}/it`,
  ru: `${ORIGIN}/ru`,
  fr: `${ORIGIN}/fr`,
  "x-default": ORIGIN,
} as const;

export const COMPANY_SERVICE_ALTERNATES = {
  en: `${ORIGIN}/services/company`,
  it: `${ORIGIN}/it/services/company`,
  id: `${ORIGIN}/id/services/company`,
  fr: `${ORIGIN}/fr/services/company`,
  ru: `${ORIGIN}/ru/services/company`,
  "x-default": `${ORIGIN}/services/company`,
} as const;

export const VISA_SERVICE_ALTERNATES = {
  en: `${ORIGIN}/services/visa`,
  it: `${ORIGIN}/it/services/visa`,
  id: `${ORIGIN}/id/services/visa`,
  fr: `${ORIGIN}/fr/services/visa`,
  ru: `${ORIGIN}/ru/services/visa`,
  "x-default": `${ORIGIN}/services/visa`,
} as const;

export const PROPERTY_SERVICE_ALTERNATES = {
  en: `${ORIGIN}/services/property`,
  it: `${ORIGIN}/it/services/property`,
  fr: `${ORIGIN}/fr/services/property`,
  id: `${ORIGIN}/id/services/property`,
  ru: `${ORIGIN}/ru/services/property`,
  "x-default": `${ORIGIN}/services/property`,
} as const;

export const TAX_SERVICE_ALTERNATES = {
  en: `${ORIGIN}/services/tax`,
  it: `${ORIGIN}/it/services/tax`,
  id: `${ORIGIN}/id/services/tax`,
  fr: `${ORIGIN}/fr/services/tax`,
  ru: `${ORIGIN}/ru/services/tax`,
  "x-default": `${ORIGIN}/services/tax`,
} as const;

export const KBLI_HUB_ALTERNATES = {
  en: `${ORIGIN}/kbli/foreign-ownership-index`,
  id: `${ORIGIN}/id/kbli`,
  it: `${ORIGIN}/it/kbli`,
  ru: `${ORIGIN}/ru/kbli`,
  fr: `${ORIGIN}/fr/kbli`,
  "x-default": `${ORIGIN}/kbli/foreign-ownership-index`,
} as const;
