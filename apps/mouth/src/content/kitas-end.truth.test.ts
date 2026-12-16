import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// What happens when a KITAS ends early. Permenkumham 22/2023 art. 142(3): after
// a cancellation, 7 days to leave. Art. 144(6): after an exit permit, 7 days.
// Arts. 86A and 94A (added by 11/2024): a transition stay permit of up to 60
// days, asked at the latest 3 days before the permit ends. No rule gives a
// "grace period" of 30 or 60 days. A phrase guard: it reads sentences that use
// the words "grace period"; it cannot judge the same promise in other words.
const articlesDir =
  process.env.ARTICLES_TEST_DIR ?? path.join(__dirname, "articles");
const CUTOFF = "2026-12-16";
const files = fs
  .readdirSync(articlesDir, { withFileTypes: true })
  .filter((dir) => dir.isDirectory())
  .flatMap((dir) =>
    fs
      .readdirSync(path.join(articlesDir, dir.name))
      .filter((name) => name.endsWith(".mdx"))
      .map((name) => `${dir.name}/${name}`),
  );

const grace =
  /\bgrace periods?\b|\bmasa tenggang\b|\bperiod\p{L} di (?:grazia|tolleranza)\b|\b(?:période|délai)s? de grâce|льготн\p{L}+ период\p{L}*/iu;
const given =
  /\d+\s?(?:[-–]|to|hingga|sampai|a|à|до)?\s?\d*[\s-]?(?:days?|hari|giorni|jours|дн\p{L}+)|\b(?:typically|usually|possible|extended|during|within|before|expires?|biasanya|selama|dalam|sebelum|berakhir|diperpanjang|di solito|durante|entro|prima|scad\p{L}+|prolungat\p{L}+|généralement|pendant|avant|expir\p{L}*|prolongé\p{L}*)\b|(?<!\p{L})(?:обычно|возмож\p{L}*|во время|в течение|до|истеч\p{L}*|продл\p{L}*)(?!\p{L})/iu;
const denied =
  /\b(?:no|not|never|nor|without|none|tidak|bukan|tanpa|non|nessun\p{L}*|senza|pas|aucun\p{L}*|sans|n['’]accorde|n['’]existe)\b|(?<!\p{L})(?:нет|не|без|никак\p{L}*)(?!\p{L})/iu;
const sentences = (line: string) => line.split(/(?<=[.!?])\s+|\s*\|\s*/u);
const givesGrace = (line: string) =>
  sentences(line).some(
    (s) => grace.test(s) && given.test(s) && !denied.test(s),
  );

const kitas = /\b(?:KITAS|ITAS|E2[38]\p{L}?|E31\p{L}?|E33\p{L}?|sponsor)\b/iu;
const published = (raw: string) =>
  raw.match(/^publishedAt: ["']?(\d{4}-\d{2}-\d{2})/m)?.[1] ?? "";

describe("the end of a KITAS", () => {
  it.each([
    "After formal cancellation, the E31B holder typically receives a **grace period** of 30-60 days.",
    "   - Grace period: Usually 60 days to arrange departure or status change",
    "You must resolve your immigration status before the grace period expires:",
    "- Immigration authorities generally provide extended grace periods in DV cases",
    "- Possible grace period with medical documentation",
    "- Masa tenggang: biasanya 60 hari untuk mengatur keberangkatan",
    "- Periodo di grazia: di solito 60 giorni per organizzare la partenza",
    "- Période de grâce : généralement 60 jours pour organiser le départ",
    "- Льготный период: обычно 60 дней, чтобы организовать выезд",
  ])("catches a promised grace period: %s", (line) => {
    expect(givesGrace(line)).toBe(true);
  });
  it.each([
    "There is no 30-60 day grace period.",
    "The regulation gives no 30-60 day grace period. Apply while the KITAS is valid.",
    "Tidak ada masa tenggang 30-60 hari.",
    "Non esiste un periodo di tolleranza di 60 giorni.",
    "Il n'y a pas de période de grâce de 60 jours.",
    "Льготного периода в 60 дней нет.",
    "You must leave Indonesia within 7 days of the stamp in your passport.",
    "The transition stay permit lasts up to 60 days and cannot be extended.",
  ])("spares: %s", (line) => {
    expect(givesGrace(line)).toBe(false);
  });

  it("no immigration guide promises time after a KITAS ends", () => {
    expect(files.length).toBeGreaterThan(1000);
    const offenders = files.flatMap((rel) => {
      if (!/^(?:immigration|tax-legal)\//u.test(rel)) return [];
      const raw = fs
        .readFileSync(path.join(articlesDir, rel), "utf8")
        .replace(/[\u00a0\u202f]/g, " ");
      if (published(raw) > CUTOFF || !kitas.test(raw)) return [];
      return raw
        .split("\n")
        .flatMap((line, i) =>
          givesGrace(line) ? [`${rel}:${i + 1}: ${line.slice(0, 160)}`] : [],
        );
    });
    expect(offenders).toEqual([]);
  });
});
