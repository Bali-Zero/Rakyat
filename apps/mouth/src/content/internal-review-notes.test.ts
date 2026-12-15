// =============================================================================
// INTERNAL REVIEW NOTES — what the team writes to itself is not published.
//
// The committed AI exports (public/llms-full.txt, public/llms-id.txt) carried
// review blocks copied from three tax articles: a heading addressed to the
// team, a validation line naming the reviewers, and the questions to answer
// "before publication". The articles were cured; the committed exports were
// not, because only the build regenerates them.
//
// Two surfaces, both read here: every article in every language (the source of
// the exports) and the committed exports themselves. The build runs
// scripts/generate-llms-full.ts, so a clean source gives a clean served file.
//
// A failure prints path:line and the rule, never the text: the line can name a
// person, and the CI log is public.
// =============================================================================

import fs from "fs";
import path from "path";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR =
  process.env.ARTICLES_TEST_DIR ??
  path.join(process.cwd(), "src/content/articles");
const EXPORTS_DIR =
  process.env.LLMS_EXPORTS_TEST_DIR ?? path.join(process.cwd(), "public");
const EXPORTS = ["llms.txt", "llms-full.txt", "llms-id.txt", "llms-kbli.txt"];

const RULES: { id: string; pattern: RegExp }[] = [
  {
    // "## Catatan untuk Tim <name>": a heading addressed to the team.
    id: "team-note-heading",
    pattern:
      /^#{1,6}\s+(?:Notes? (?:for|to) the [^\n]*\bteam\b|Team notes?\b|Not[ae] per il team\b|Catatan untuk tim\b|Notes? pour l['’]équipe\b|(?:Заметк|Примечани)\S* для команды)/iu,
  },
  {
    // "**Status: PARTIALLY VALIDATED — <reviewer>": a sign-off line.
    id: "validation-status-line",
    pattern:
      /^\**(?:Status|Stato|Statut|Статус)\s*:\**\s*(?:(?:FULLY|PARTIALLY|NOT|COMPLETAMENTE|PARZIALMENTE|NON|ENTIÈREMENT|PARTIELLEMENT|SEPENUHNYA|SEBAGIAN|BELUM|ПОЛНОСТЬЮ|ЧАСТИЧНО|НЕ)\s+)?(?:VALIDATED|VALIDATO|VALIDÉE?|TERVALIDASI|DIVALIDASI|ПРОВЕРЕНО|ПОДТВЕРЖДЕНО)(?![\p{L}])/u,
  },
  {
    // "- Q6 (<topic>): VALIDATED — ...": the answer sheet under the sign-off.
    id: "review-answer-line",
    pattern:
      /^\s*[-*]\s+\**Q\d+\b[^:\n]*:\**\s*(?:VALIDATED|VALIDATO|VALIDÉE?|TERVALIDASI|ПРОВЕРЕНО|ПОДТВЕРЖДЕНО)(?![\p{L}])/u,
  },
  {
    // "Questions for regulatory review — WAJIB sebelum publikasi".
    id: "before-publication-questions",
    pattern:
      /(?:Questions for regulatory review|Domande per la revisione regolamentare|(?:MANDATORY|REQUIRED) before publi|WAJIB sebelum publikasi|OBBLIGATORIE prima della pubblicazione|OBLIGATOIRES avant (?:la )?publication|ОБЯЗАТЕЛЬНО до публикации)/u,
  },
];

function notesIn(text: string): { line: number; id: string }[] {
  const found: { line: number; id: string }[] = [];
  text.split("\n").forEach((line, i) => {
    for (const { id, pattern } of RULES) {
      if (pattern.test(line)) found.push({ line: i + 1, id });
    }
  });
  return found;
}

describe("internal review notes", () => {
  it.each([
    ["## Note per il Team Placeholder", "team-note-heading"],
    ["## Catatan untuk Tim Placeholder", "team-note-heading"],
    ["### Notes for the Placeholder team", "team-note-heading"],
    ["## Notes pour l’équipe Placeholder", "team-note-heading"],
    ["## Заметки для команды", "team-note-heading"],
    [
      "**Stato: PARZIALMENTE VALIDATO — Placeholder (1 gen 2026)**",
      "validation-status-line",
    ],
    [
      "**Status: FULLY VALIDATED — Placeholder (1 Jan 2026)**",
      "validation-status-line",
    ],
    ["- Q4 (SPT Masa): VALIDATED — wajib lapor", "review-answer-line"],
    ["- Q4 (SPT Masa): VALIDATO — obbligo", "review-answer-line"],
    [
      "**Questions for regulatory review — WAJIB sebelum publikasi:**",
      "before-publication-questions",
    ],
    [
      "**Domande — OBBLIGATORIE prima della pubblicazione:**",
      "before-publication-questions",
    ],
  ])("guilt: %s", (line, id) => {
    expect(notesIn(line).map((n) => n.id)).toContain(id);
  });

  it.each([
    "## Questions for an investor's document review",
    "## Domande per la revisione documentale di un investitore",
    "### Errore 2: Non saldare il PBB prima della pubblicazione dell'annuncio",
    "3. **Validare lo Status di Residenza Fiscale**: Confermare lo status",
    "| **Menengah Rendah** | **Не проверено — подтвердите в OSS** |",
    "**Status:** Active from 1 January 2026",
    "Our team notes the deadline in your calendar.",
    "## Catatan Penting",
    "Catatan untuk tim keuangan: simpan bukti potong.",
    "**Q1: Is the KITAS validated at the airport?**",
  ])("innocence: %s", (line) => {
    expect(notesIn(line)).toEqual([]);
  });

  it("no article in any language carries one", () => {
    const offenders: string[] = [];
    let read = 0;
    for (const folder of fs.readdirSync(ARTICLES_DIR)) {
      const dir = path.join(ARTICLES_DIR, folder);
      if (!fs.statSync(dir).isDirectory()) continue;
      for (const file of fs.readdirSync(dir)) {
        if (!file.endsWith(".mdx")) continue;
        read += 1;
        for (const { line, id } of notesIn(
          fs.readFileSync(path.join(dir, file), "utf8"),
        )) {
          offenders.push(`${folder}/${file}:${line} ${id}`);
        }
      }
    }
    expect(read).toBeGreaterThan(1000);
    expect(offenders).toEqual([]);
  });

  it.each(EXPORTS)("the committed public/%s carries none", (name) => {
    const text = fs.readFileSync(path.join(EXPORTS_DIR, name), "utf8");
    expect(text.length).toBeGreaterThan(1000);
    expect(
      notesIn(text).map(({ line, id }) => `public/${name}:${line} ${id}`),
    ).toEqual([]);
  });
});
