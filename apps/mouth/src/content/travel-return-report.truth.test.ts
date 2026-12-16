import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source read for this rule: Law 6/2011 art. 71(a), the changes that a foreigner
// must report are those of civil status, nationality, occupation, guarantor or
// address. Neither the immigration laws (6/2011, 6/2023) nor Permenkumham 22/2023
// and 11/2024 ask a stay-permit holder to report a return from abroad, within 24
// hours or any other term.
// ARTICLES_TEST_DIR points a run at a copy of the articles (the RED check).
const articlesDir = path.resolve(
  process.env.ARTICLES_TEST_DIR ??
    path.join(process.cwd(), "src/content/articles"),
);

const files = fs
  .readdirSync(articlesDir, { withFileTypes: true })
  .filter((entry) => entry.isDirectory())
  .flatMap((dir) =>
    fs
      .readdirSync(path.join(articlesDir, dir.name))
      .filter((name) => name.endsWith(".mdx"))
      .map((name) => `${dir.name}/${name}`),
  );

const report =
  "report(?:ing)?|lapor(?:kan|an)?|melapor(?:kan)?|segnala\\p{L}*|déclar\\p{L}*|сообщ\\p{L}*|отч[её]т\\p{L}*|отчитыва\\p{L}*";
const back =
  "return\\p{L}*|re-entering|travel|kembali|kepulangan|perjalanan|rientr\\p{L}*|viaggi\\p{L}*|retours?|voyages?|rentrée|возвращ\\p{L}*|поезд\\p{L}*|въезд\\p{L}*";
const day = "24\\*{0,2}[ -](?:hours?|jam|ore|heures|час\\p{L}*)";
const has = (source: string, line: string) =>
  new RegExp(`(?<!\\p{L})(?:${source})(?!\\p{L})`, "iu").test(line);
// The three ideas in one sentence: to report, a return, 24 hours.
const returnDuty = (line: string) =>
  line
    .split(/(?<=[.!?])\s/)
    .some((part) => has(report, part) && has(back, part) && has(day, part));
// Nor do they send a stay-permit holder to the neighbourhood office (RT/RW) within a day.
const neighbourhoodDay = (line: string) => has("RT/RW", line) && has(day, line);
// The same duty as a heading or a checklist entry, without the hours.
const travelReport =
  /(?<!\p{L})(?:travel report(?:ing)?|(?:pe)?laporan (?:setelah )?perjalanan|segnalazion[ei] (?:tardiv[ae] )?(?:di|dopo un) viaggio|déclarations? (?:de |post-)voyage|rapport de voyage|отч[её]т\p{L}* (?:о|после) поездк\p{L}*)(?!\p{L})/iu;

describe("nobody has to report a return to Indonesia", () => {
  it.each([
    "Report return from international travel within 24 hours.",
    "- Report within 24 hours of returning to Indonesia after international travel",
    "Laporkan kepulangan dari perjalanan internasional dalam waktu 24 jam.",
    "Segnala il rientro da viaggi internazionali entro 24 ore.",
    "- Déclarez les retours de voyages internationaux dans les 24 heures",
    "- Сообщайте о возвращении из международных поездок в течение 24 часов",
  ])("catches the duty: %s", (line) => {
    expect(returnDuty(line)).toBe(true);
  });
  it.each([
    "Report the change of address to the local immigration office.",
    "Your host reports you to the police within 24 hours of arrival.",
    "Vous restez 24 à 48 heures, puis le retour.",
    "Laporkan perubahan alamat kepada Kantor Imigrasi setempat.",
    "Il rientro dura 24 ore di viaggio.",
    "Сообщите об изменении адреса в иммиграционное управление.",
  ])("spares: %s", (line) => {
    expect(returnDuty(line)).toBe(false);
  });

  it.each([
    "### 3. Travel Reporting (Within 24 Hours of Return)",
    "### Laporan Perjalanan Terlambat",
    "### Segnalazione tardiva di viaggio o segnalazione di viaggio",
    "3. **Déclaration de voyage :** Avez-vous déclaré les retours ?",
    "### Просроченный отчет о поездке",
    "### Segnalazione tardiva di viaggio",
    "## Pelaporan setelah perjalanan",
    "## Déclaration post-voyage",
    "## Segnalazione dopo un viaggio",
    "## Отчётность после поездки",
  ])("catches the entry: %s", (line) => {
    expect(travelReport.test(line)).toBe(true);
  });
  it.each([
    "Keep your travel documents with you.",
    "Perjalanan dinas dilaporkan oleh perusahaan.",
    "Segnalazione dell'indirizzo",
  ])("spares: %s", (line) => {
    expect(travelReport.test(line)).toBe(false);
  });

  it("catches a day to register with the neighbourhood, and spares the rest", () => {
    expect(
      neighbourhoodDay(
        "- **Police registration:** Register with local RT/RW (neighborhood) within 24 hours of arrival",
      ),
    ).toBe(true);
    expect(
      neighbourhoodDay(
        "Active participation in local RT/RW shows integration.",
      ),
    ).toBe(false);
  });

  it("no article asks for it", () => {
    const offenders = files.flatMap((rel) =>
      fs
        .readFileSync(path.join(articlesDir, rel), "utf8")
        .replace(/[\u00a0\u202f]/g, " ")
        .split("\n")
        .flatMap((line, i) =>
          returnDuty(line) ||
          neighbourhoodDay(line) ||
          (/^immigration\//.test(rel) && travelReport.test(line))
            ? [`${rel}:${i + 1}: ${line.slice(0, 120)}`]
            : [],
        ),
    );
    expect(files.length).toBeGreaterThan(1000);
    expect(offenders).toEqual([]);
  });
});
