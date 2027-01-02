"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { api } from "@/lib/api";
import { Language } from "@/lib/schemas/settings";
import { logger } from "@/lib/logger";

const COOKIE_NAME = "bz_lang";
const ONE_YEAR_SECONDS = 60 * 60 * 24 * 365;
export const LANGUAGE_CHANGE_EVENT = "bz:lang-change";

function cookieDomainAttr(): string {
  if (typeof window === "undefined") return "";
  const host = window.location.hostname;
  if (host === "balizero.com" || host.endsWith(".balizero.com")) {
    return "; Domain=.balizero.com";
  }
  return "";
}

/**
 * Read `bz_lang` from document.cookie. Returns `null` if missing or SSR.
 */
export function readLanguageCookie(): Language | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(/(?:^|; )bz_lang=([^;]+)/);
  if (!match) return null;
  const parsed = Language.safeParse(decodeURIComponent(match[1]));
  return parsed.success ? parsed.data : null;
}

/**
 * Detect preferred portal language from `navigator.language` when no cookie is saved.
 */
export function detectBrowserLanguage(): Language {
  if (typeof navigator === "undefined" || !navigator.language) return "en";
  const prefix = navigator.language.toLowerCase().split(/[-_]/)[0];
  const parsed = Language.safeParse(prefix);
  return parsed.success ? parsed.data : "en";
}

/**
 * Write `bz_lang` to document.cookie and broadcast `bz:lang-change` so every
 * mounted portal component updates immediately.
 */
export function writeLanguageCookie(lang: Language): void {
  if (typeof document === "undefined") return;
  const isSecure =
    typeof window !== "undefined" && window.location.protocol === "https:";
  const parts = [
    `${COOKIE_NAME}=${encodeURIComponent(lang)}`,
    "Path=/",
    `Max-Age=${ONE_YEAR_SECONDS}`,
    "SameSite=Lax",
  ];
  if (isSecure) parts.push("Secure");
  parts.push(cookieDomainAttr().replace(/^; /, ""));
  document.cookie = parts.filter(Boolean).join("; ");
  if (typeof document.documentElement !== "undefined") {
    document.documentElement.lang = lang;
  }
  if (typeof window !== "undefined") {
    window.dispatchEvent(
      new CustomEvent<Language>(LANGUAGE_CHANGE_EVENT, { detail: lang }),
    );
  }
}

async function syncLanguageToBackend(lang: Language): Promise<boolean> {
  try {
    await api.patch("/api/portal/settings", { language: lang });
    return true;
  } catch (err) {
    logger.debug("useLanguage: BE sync failed (cookie still authoritative)", {
      component: "useLanguage",
      action: "be_sync_failure",
      metadata: { error: String(err) },
    });
    return false;
  }
}

export interface UseLanguageResult {
  /** Current language (cookie-first, then browser locale, falls back to `en`). */
  language: Language;
  /** Set language: writes cookie synchronously, fires BE sync in background. */
  setLanguage: (lang: Language) => void;
  /** True while a BE sync is in flight (UI can show a spinner). */
  isSyncing: boolean;
}

const PortalLanguageContext = createContext<UseLanguageResult | null>(null);

function useLanguageState(active: boolean = true): UseLanguageResult {
  const [language, setLanguageState] = useState<Language>("en");
  const [isSyncing, setIsSyncing] = useState(false);
  const syncSeqRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // Hydrate from cookie (preferred) or browser language on mount.
  useEffect(() => {
    if (!active) return;
    const initial = readLanguageCookie() ?? detectBrowserLanguage();
    setLanguageState(initial);
    if (typeof document !== "undefined" && document.documentElement) {
      document.documentElement.lang = initial;
    }
  }, [active]);

  // Stay in sync when another control calls writeLanguageCookie() or setLanguage().
  useEffect(() => {
    if (!active || typeof window === "undefined") return;
    const onLangChange = (event: Event) => {
      const detail = (event as CustomEvent<unknown>).detail;
      const parsed = Language.safeParse(detail);
      if (parsed.success) {
        setLanguageState(parsed.data);
        if (typeof document !== "undefined" && document.documentElement) {
          document.documentElement.lang = parsed.data;
        }
      }
    };
    window.addEventListener(LANGUAGE_CHANGE_EVENT, onLangChange);
    return () =>
      window.removeEventListener(LANGUAGE_CHANGE_EVENT, onLangChange);
  }, [active]);

  const setLanguage = useCallback((lang: Language) => {
    const parsed = Language.safeParse(lang);
    if (!parsed.success) return;

    writeLanguageCookie(parsed.data);
    setLanguageState(parsed.data);

    const seq = ++syncSeqRef.current;
    setIsSyncing(true);
    void syncLanguageToBackend(parsed.data).finally(() => {
      if (mountedRef.current && syncSeqRef.current === seq) {
        setIsSyncing(false);
      }
    });
  }, []);

  return useMemo(
    () => ({ language, setLanguage, isSyncing }),
    [language, setLanguage, isSyncing],
  );
}

/**
 * Shared portal language provider so switching language updates every consumer
 * in the same React tree without a full reload.
 */
export function PortalLanguageProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const value = useLanguageState();
  return React.createElement(PortalLanguageContext.Provider, { value }, children);
}

/**
 * Cookie-first language preference hook. Works both inside
 * `PortalLanguageProvider` and standalone (via `bz:lang-change` event).
 */
export function useLanguage(): UseLanguageResult {
  const ctx = useContext(PortalLanguageContext);
  const standalone = useLanguageState(ctx === null);
  return ctx ?? standalone;
}
