"use client";

import React, {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { Language } from "@/lib/schemas/settings";
import {
  detectBrowserLanguage,
  readLanguageCookie,
  writeLanguageCookie,
} from "@/lib/portal/language-cookie";
import { DOOR_COPY, type DoorCopy } from "./door-copy";

const DoorLanguageContext = createContext<{
  language: Language;
  choose: (language: Language) => void;
}>({ language: "en", choose: () => {} });

const NAMES: ReadonlyArray<[Language, string]> = [
  ["en", "English"],
  ["it", "Italiano"],
  ["id", "Bahasa Indonesia"],
  ["fr", "Français"],
  ["ru", "Русский"],
];

/**
 * The language of the sign-in screens: the one the person chose before, else
 * the one of their browser. It never asks the server: nobody is signed in.
 * The portal follows the same rule, so it opens in the same language.
 */
export function DoorLanguageProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const [language, setLanguage] = useState<Language>("en");

  useEffect(() => {
    setLanguage(readLanguageCookie() ?? detectBrowserLanguage());
  }, []);

  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);

  const value = useMemo(
    () => ({
      language,
      choose: (next: Language) => {
        writeLanguageCookie(next);
        setLanguage(next);
      },
    }),
    [language],
  );

  return (
    <DoorLanguageContext.Provider value={value}>
      {children}
    </DoorLanguageContext.Provider>
  );
}

export function useDoorCopy(): DoorCopy {
  return DOOR_COPY[useContext(DoorLanguageContext).language];
}

export function DoorLanguagePicker() {
  const { language, choose } = useContext(DoorLanguageContext);
  return (
    <select
      className="r19-lang"
      aria-label={DOOR_COPY[language].language}
      value={language}
      onChange={(event) => {
        const picked = Language.safeParse(event.target.value);
        if (picked.success) choose(picked.data);
      }}
    >
      {NAMES.map(([code, name]) => (
        <option key={code} value={code} lang={code}>
          {name}
        </option>
      ))}
    </select>
  );
}

/** Replaces `{key}` in a door sentence. */
export function fill(
  sentence: string,
  values: Record<string, string | number>,
): string {
  return sentence.replace(/\{(\w+)\}/g, (_, key: string) =>
    String(values[key] ?? ""),
  );
}
