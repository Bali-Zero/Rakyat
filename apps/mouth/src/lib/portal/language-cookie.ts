import { Language } from "@/lib/schemas/settings";

// No API import here: the public sign-in screens use this module.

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
  // No decoding: a language is two letters, and a broken escape would throw.
  const parsed = Language.safeParse(match[1]);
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
