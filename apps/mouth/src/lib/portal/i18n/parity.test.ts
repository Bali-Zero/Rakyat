import { describe, expect, it } from "vitest";
import { PORTAL_COPY, formatTemplate, translateNextStep } from "./index";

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
});
