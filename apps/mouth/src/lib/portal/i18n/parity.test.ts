import { describe, expect, it } from "vitest";
import {
  PORTAL_COPY,
  formatTemplate,
  localizePortalNavigation,
  translateNextStep,
} from "./index";
import { partnerPortalNavigation, portalNavigation } from "@/types/navigation";

function flatten(
  obj: Record<string, unknown>,
  prefix = "",
): Map<string, string> {
  const out = new Map<string, string>();
  for (const [key, value] of Object.entries(obj)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") {
      out.set(path, value);
    } else if (value && typeof value === "object" && !Array.isArray(value)) {
      for (const [nestedKey, nestedValue] of flatten(
        value as Record<string, unknown>,
        path,
      )) {
        out.set(nestedKey, nestedValue);
      }
    }
  }
  return out;
}

function placeholdersOf(text: string): string[] {
  return Array.from(text.matchAll(/\{(\w+)\}/g))
    .map((m) => m[1])
    .sort();
}

describe("portal 5-language i18n parity", () => {
  const enFlat = flatten(PORTAL_COPY.en as unknown as Record<string, unknown>);
  const locales = ["en", "it", "id", "fr", "ru"] as const;

  it.each(locales)(
    "locale %s has every EN key, non-empty strings, and matching placeholders",
    (locale) => {
      const flat = flatten(
        PORTAL_COPY[locale] as unknown as Record<string, unknown>,
      );
      expect([...flat.keys()].sort()).toEqual([...enFlat.keys()].sort());
      for (const [key, enVal] of enFlat.entries()) {
        const val = flat.get(key) ?? "";
        expect(val.trim().length, `${locale}:${key}`).toBeGreaterThan(0);
        expect(placeholdersOf(val), `${locale}:${key} placeholders`).toEqual(
          placeholdersOf(enVal),
        );
      }
    },
  );

  it("translates known backend next_step_code values and falls back on unknown codes", () => {
    expect(
      translateNextStep(PORTAL_COPY.it, "reviewing_request", "EN fallback"),
    ).toBe("Il team sta esaminando la tua richiesta");
    expect(
      translateNextStep(PORTAL_COPY.ru, "upload_documents", "EN fallback"),
    ).toBe("Загрузите запрошенные документы");
    expect(
      translateNextStep(PORTAL_COPY.fr, "unknown_code", "Server sentence"),
    ).toBe("Server sentence");
  });

  it("formats template placeholders safely", () => {
    expect(formatTemplate(PORTAL_COPY.fr.hero.messageFirstName, { name: "Alex" })).toBe(
      "Écrire à Alex",
    );
  });

  it("localizes client and partner navigation sections and items without mutating hrefs or icons", () => {
    const itClient = localizePortalNavigation(portalNavigation, PORTAL_COPY.it);
    expect(itClient[0].items[0].title).toBe("Panoramica");
    expect(itClient[0].items[0].href).toBe("/portal");
    expect(itClient[0].items[0].icon).toBe("Home");
    expect(itClient[1].title).toBe("Servizi");
    expect(itClient[1].items[1].title).toBe("Visti");

    const ruPartner = localizePortalNavigation(
      partnerPortalNavigation,
      PORTAL_COPY.ru,
    );
    expect(ruPartner[0].items.map((item) => item.title)).toEqual([
      "Обзор",
      "Рефералы",
      "Комиссии",
      "Профиль",
    ]);
    expect(ruPartner[0].items[1].href).toBe("/portal/partner/referrals");
  });

  it("enforces Opus wording refinements in IT and ID", () => {
    expect(PORTAL_COPY.it.hero.pills.needsYou).toBe("Tocca a te");
    expect(PORTAL_COPY.it.home.noDeadline).toBe("Nessuna scadenza");
    expect(PORTAL_COPY.it.home.noneTracked).toBe("Non seguita");
    expect(PORTAL_COPY.it.home.noneTracked).not.toBe(
      PORTAL_COPY.it.home.noDeadline,
    );
    expect(PORTAL_COPY.id.home.daysLeft).toContain("hari");
    expect(PORTAL_COPY.id.home.expiredAgo).toContain("hari");
    expect(PORTAL_COPY.id.profile.passportDaysLeft).toContain("hari");
    expect(PORTAL_COPY.en.sidebar.clientPortal).toBe("Client Portal");
    expect(PORTAL_COPY.ru.profile.spanYearsMany).toBe("{n} л.");
    expect(PORTAL_COPY.ru.profile.memberSince).toContain(":");
    expect(PORTAL_COPY.it.hero.nextSteps.action_needed).toContain("Bali Zero");
    expect(PORTAL_COPY.fr.hero.submittedWithEta).toContain("au plus tard le");
    expect(PORTAL_COPY.ru.hero.submittedWithEta).toContain("не позднее");
    expect(PORTAL_COPY.id.home.expiresOn).toContain("hingga");
    expect(PORTAL_COPY.ru.home.expiresOn).toContain("Действует до");
    expect(PORTAL_COPY.it.home.daysLeftOne).toContain("giorno rimasto");
    expect(PORTAL_COPY.fr.home.daysLeftOne).toContain("jour restant");
  });
});
