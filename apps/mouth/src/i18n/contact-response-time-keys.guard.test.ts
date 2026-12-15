import { describe, expect, it } from "vitest";

// Named `*Messages`, not `it`/`id`: a default import named `it` would shadow
// vitest's `it` (same trap as components/trust/response-time-claim.test.ts).
import enMessages from "./locales/en.json";
import frMessages from "./locales/fr.json";
import idMessages from "./locales/id.json";
import itMessages from "./locales/it.json";
import ruMessages from "./locales/ru.json";

/**
 * DAI-266: the contact copy promised a reply "within 24 hours" in all five
 * languages. No store measures reply time (see response-time-claim.test.ts),
 * so the promise is removed, not corrected. That guard's patterns did not
 * reach these strings ("we'll respond", a bare "Within 24 hours"), and its
 * regexes are not widened here: this guard pins the three keys only.
 *
 * Declared scope: only these keys. Other strings with an hour figure, such as
 * the AI assistant's "24h/24" availability in fr.json, are not reply promises
 * and are not read.
 */
type Dict = Record<string, unknown>;
const DICTIONARIES: [string, Dict][] = [
  ["en", enMessages],
  ["id", idMessages],
  ["it", itMessages],
  ["fr", frMessages],
  ["ru", ruMessages],
];
const KEYS = [
  "contact.hero.subtitle",
  "contact.form.responseTime",
  "services.contactInfo.responseValue",
];
// A number, or a unit of time, in any of the five languages.
const TIME_PROMISE =
  /\d|\b(hours?|minutes?|days?|jam|menit|hari|ore|minuti|giorni|heures?|jours?)\b|час|минут|дн[её]/i;

const at = (dict: Dict, path: string): unknown =>
  path
    .split(".")
    .reduce<unknown>((node, key) => (node as Dict | undefined)?.[key], dict);

describe("contact copy promises no reply time (DAI-266)", () => {
  for (const [locale, dict] of DICTIONARIES) {
    it.each(KEYS)(`${locale}: %s is present and names no time`, (key) => {
      const value = at(dict, key);
      expect(typeof value, `${locale} ${key} missing`).toBe("string");
      expect((value as string).length).toBeGreaterThan(10);
      expect(value).not.toMatch(TIME_PROMISE);
    });
  }

  it("positive control: the rule catches the strings that were served", () => {
    for (const old of [
      "We'll respond within 24 hours",
      "Dalam 24 jam",
      "Entro 24 ore",
      "Sous 24 heures",
      "В течение 24 часов",
      "Within a few hours",
      "dalam beberapa jam",
    ])
      expect(old).toMatch(TIME_PROMISE);
  });
});
