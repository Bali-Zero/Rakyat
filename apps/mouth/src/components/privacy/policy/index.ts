import type { Metadata } from "next";

import type { Locale } from "@/i18n/types";
import { legalMetadata } from "../legal-metadata";
import { en } from "./en";
import { fr } from "./fr";
import { id } from "./id";
import { it } from "./it";
import { ru } from "./ru";
import type { Policy } from "./types";

export const POLICIES: Record<Locale, Policy> = { en, id, it, ru, fr };

export const policyPath = (locale: Locale) =>
  locale === "en" ? "/privacy" : `/${locale}/privacy`;

const url = (locale: Locale) => `https://balizero.com${policyPath(locale)}`;

/** The same page in each language, for search engines. */
export const POLICY_ALTERNATES = {
  en: url("en"),
  id: url("id"),
  it: url("it"),
  ru: url("ru"),
  fr: url("fr"),
  "x-default": url("en"),
};

export const policyMetadata = (locale: Locale): Metadata =>
  legalMetadata(locale, POLICIES[locale], policyPath(locale));
