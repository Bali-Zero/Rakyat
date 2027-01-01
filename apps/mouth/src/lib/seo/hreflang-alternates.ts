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
  "x-default": `${ORIGIN}/services/company`,
} as const;

export const VISA_SERVICE_ALTERNATES = {
  en: `${ORIGIN}/services/visa`,
  it: `${ORIGIN}/it/services/visa`,
  id: `${ORIGIN}/id/services/visa`,
  "x-default": `${ORIGIN}/services/visa`,
} as const;
