import { describe, expect, it } from "vitest";

import en from "./locales/en.json";
import fr from "./locales/fr.json";
import id from "./locales/id.json";
import itLocale from "./locales/it.json";
import ru from "./locales/ru.json";

/**
 * Immigration lets the holder of an E33 or an E33E work by reporting the additional activity to the office that issued the
 * stay permit. On the Second Home pages no sentence may say "you can work" without that condition, in any language.
 */
const LANGUAGES = {
  en: {
    page: en.secondHome,
    canWork: /\bcan (?:also )?work\b/i,
    condition:
      "by reporting the additional activity to the immigration office that issued your stay permit",
    noE33F: "The E33F gives no right to work.",
  },
  it: {
    page: itLocale.secondHome,
    canWork: /\b(?:puoi|può|possono) (?:anche )?lavorare\b/i,
    condition:
      "segnalando l'attività aggiuntiva all'ufficio immigrazione che ha rilasciato il tuo permesso di soggiorno",
    noE33F: "L'E33F non dà diritto a lavorare.",
  },
  id: {
    page: id.secondHome,
    canWork: /\b(?:dapat|bisa|boleh) (?:juga )?bekerja\b/i,
    condition:
      "dengan melakukan pelaporan rangkap kegiatan ke kantor imigrasi yang menerbitkan izin tinggal Anda",
    noE33F: "E33F tidak memberikan hak bekerja.",
  },
  fr: {
    page: fr.secondHome,
    canWork: /\b(?:pouvez|peut|peuvent) (?:aussi )?travailler\b/i,
    condition:
      "en déclarant l'activité supplémentaire au bureau de l'immigration qui a délivré votre permis de séjour",
    noE33F: "L'E33F ne donne pas le droit de travailler.",
  },
  ru: {
    page: ru.secondHome,
    canWork: /(?:можете|может|могут|можно) (?:также )?работать/i,
    condition:
      "если сообщите о дополнительной деятельности в иммиграционный офис, который выдал ваш вид на жительство",
    noE33F: "E33F не даёт права на работу.",
  },
};

function strings(node: unknown): string[] {
  if (typeof node === "string") return [node];
  if (node === null || typeof node !== "object") return [];
  return Object.values(node).flatMap(strings);
}

describe.each(Object.entries(LANGUAGES))(
  "Second Home page in %s",
  (_language, { page, canWork, condition, noE33F }) => {
    const sentences = strings(page).flatMap((text) =>
      text.split(/(?<=[.!?])\s/),
    );

    it("says that one can work only with the condition, in the same sentence", () => {
      // a question ("can I work?") promises nothing
      const claims = sentences.filter(
        (sentence) => canWork.test(sentence) && !sentence.endsWith("?"),
      );
      expect(claims.length).toBeGreaterThanOrEqual(3);
      expect(claims.filter((claim) => !claim.includes(condition))).toEqual([]);
    });

    it("keeps the no of the E33F next to both answers on work", () => {
      expect(page.who.nowork.body).toContain(noE33F);
      expect(page.faq.a3).toContain(noE33F);
    });
  },
);
