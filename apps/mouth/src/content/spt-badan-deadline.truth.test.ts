import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: the verified rule spt_tahunan_badan of
// apps/backend-rag/backend/data/obligations_catalog.yaml, from UU KUP art.
// 3(3)(c): the corporate annual return is due four months after the tax year
// end (30 April for a December year end). For tax year 2025 only, KEP-71/PJ/2026
// WAIVES the late-filing and late-payment penalty for one month (through 31 May
// 2026). It is a penalty waiver, NOT an extension of the statutory date.
const slug = "coretax-spt-tahunan-2025-panduan-bali-zero";
const root = path.join(process.cwd(), "src/content/articles/tax");
const locales = ["", ".id", ".it"];

// The wrong claim: the waiver presented as a relaxation/extension (relaksasi,
// perpanjangan, proroga) of the corporate deadline. Indonesian files and the
// Italian one phrase it differently; the Italian "non una proroga" that denies
// the extension is the right sentence and is spared by the lookbehind.
const wrongId =
  /relaksasi|perpanjangan\s+(?:hingga|pelaporan)|dari\s+30\s+April\s+ke\s+\*{0,2}31\s+Mei/i;
const wrongIt =
  /(?<!non è una |non una )\bproroga\b|da\s+30\s+aprile\s+a\s+\*{0,2}31\s+maggio/i;
// The timeline must not schedule the final filing after 30 April: a timeline
// row is a table row whose bold first cell names a phase; one naming May is wrong.
const lateTimeline =
  /^\|\s*\*\*[^|*]*\b(?:Mei|Maggio|May|Awal Mei|Inizio Maggio|Early May)\b[^|*]*\*\*/im;
const rightId = /KEP-71\/PJ\/2026/;
const rightIdPhrase = /bukan perpanjangan batas waktu/;
const rightIt = /KEP-71\/PJ\/2026/;
const rightItPhrase = /non (?:è )?una proroga/i;

describe("corporate SPT Tahunan 2025: 31 May is a penalty waiver, not an extension", () => {
  it.each([
    "DJP memberikan relaksasi perpanjangan hingga 31 Mei 2026",
    "(relaksasi s/d 31 Mei 2026)",
    "memberikan perpanjangan pelaporan SPT Tahunan Badan",
    "dari 30 April ke **31 Mei 2026**",
  ])("id rejects the extension claim: %s", (sample) =>
    expect(wrongId.test(sample)).toBe(true),
  );
  it.each([
    "Batas waktu tidak diperpanjang, tetapi KEP-71/PJ/2026 menghapus sanksi",
    "perpanjangan KITAS/ITAS yang memerlukan bukti kepatuhan pajak",
    "SPT Tahunan Badan: 30 April 2026",
  ])("id spares: %s", (sample) => expect(wrongId.test(sample)).toBe(false));
  it.each([
    "con una proroga fino al 31 maggio 2026 senza multe",
    "ha concesso una proroga per la presentazione",
    "da 30 aprile a **31 maggio 2026**",
  ])("it rejects the extension claim: %s", (sample) =>
    expect(wrongIt.test(sample)).toBe(true),
  );
  it.each([
    "è una cancellazione delle sanzioni, non una proroga della scadenza",
    "rinnovo del KITAS/ITAS che richiede la prova della conformità fiscale",
    "La scadenza resta il 30 aprile 2026",
  ])("it spares: %s", (sample) => expect(wrongIt.test(sample)).toBe(false));

  it.each([
    "| **Sebelum 31 Mei**         | Pengiriman passphrase |",
    "| **Akhir April / Awal Mei** | Input ke CoreTax |",
    "| **Prima del 31 Maggio**         | Invio della passphrase |",
    "| **Fine Aprile / Inizio Maggio** | Inserimento in CoreTax |",
    "| **Before 31 May** | Final filing |",
    "| **Late April / Early May** | Input in CoreTax |",
  ])("rejects a May filing slot: %s", (sample) =>
    expect(lateTimeline.test(sample)).toBe(true),
  );
  it.each([
    "| **Sebelum 30 April**         | Pengiriman passphrase |",
    "| **Fine Aprile** | Inserimento in CoreTax |",
    "| **Before 30 April** | Final filing |",
    "| **Febbraio – Marzo** | Raccolta documenti |",
    "Sanzioni cancellate fino al 31 maggio 2026, non una proroga",
  ])("spares: %s", (sample) => expect(lateTimeline.test(sample)).toBe(false));

  it.each(locales)("%s timeline does not file after 30 April", (locale) => {
    const raw = fs.readFileSync(
      path.join(root, `${slug}${locale}.mdx`),
      "utf8",
    );
    expect(raw).not.toMatch(lateTimeline);
  });

  it.each(locales)("%s keeps 30 April and denies the extension", (locale) => {
    const raw = fs.readFileSync(
      path.join(root, `${slug}${locale}.mdx`),
      "utf8",
    );
    if (locale === ".it") {
      expect(raw).not.toMatch(wrongIt);
      expect(raw).toMatch(rightIt);
      expect(raw).toMatch(rightItPhrase);
      expect(raw).toMatch(/30 aprile 2026/);
    } else {
      expect(raw).not.toMatch(wrongId);
      expect(raw).toMatch(rightId);
      expect(raw).toMatch(rightIdPhrase);
      expect(raw).toMatch(/30 April 2026/);
    }
  });
});
