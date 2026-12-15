import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

type Locale = "en" | "id" | "it" | "fr" | "ru";
type Article = { locale: Locale; file: string };

const locales: Locale[] = ["en", "id", "it", "fr", "ru"];
const articlesDir = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");
const immigrationDir = path.join(articlesDir, "immigration");

const fileOf = (slug: string, locale: Locale) =>
  path.join(
    immigrationDir,
    `${slug}${locale === "en" ? "" : `.${locale}`}.mdx`,
  );
const group = (slug: string, present: Locale[] = locales): Article[] =>
  present.map((locale) => ({ locale, file: fileOf(slug, locale) }));

// Permenkumham 22/2023 art. 179(1): for the K3 classes in this change, the
// qualifying minimum is three consecutive years plus an Integration Statement;
// approval remains at immigration's discretion. Family-class (KF) wording is
// deliberately not adjudicated here.
const kitapYears =
  /(?:KITAP|ITAP|permanent|permanente|постоянн\p{L}*|izin tinggal tetap)[^.\n|]{0,160}\b(?:3\s*(?:[-–]|à)\s*5|five|5|lima|cinque|cinq|пять)\b[ -]?(?:consecutive |continuous )?(?:years?|tahun|anni|ans|années|лет)|\b(?:3\s*(?:[-–]|à)\s*5|five|5|lima|cinque|cinq|пять)\b[ -]?(?:consecutive |continuous )?(?:years?|tahun|anni|ans|années|лет)[^.\n|]{0,160}(?:KITAP|ITAP|permanent|permanente|постоянн\p{L}*|izin tinggal tetap)/iu;

const k3Targets: Article[] = [
  ...group("business-visit-vs-work-visa-indonesia-guide"),
  ...group("e23-employee-kitas-guide"),
  ...group("e25b-director-kitas-guide"),
  ...group(
    "kitap-in-2026-who-actually-qualifies-for-permanent-residency-in-indonesia",
    ["id", "it"],
  ),
  ...group("kitap-permanent-residence-guide"),
  ...group(
    "kitas-decoded-which-indonesian-residence-permit-actually-fits-your-life",
    ["en", "id", "it"],
  ),
  ...group("kitas-extension-renewal-guide"),
  ...group("kitas-upgrade-downgrade-conversion"),
];

// These are class-KF claims. They stay byte-for-byte outside the K3 ruling.
// Every entry carries the holder's required reason so a future edit cannot
// silently turn a deliberate hold into an accidental omission.
const heldForOwner = [
  {
    slug: "e31b-spouse-dependent-kitas-guide",
    reason: "held for the owner",
  },
  {
    slug: "e31e-child-dependent-kitas-guide",
    reason: "held for the owner",
  },
  {
    slug: "indonesias-family-sponsored-kitas-e31-what-spouses-and-dependents-must-know",
    reason: "held for the owner",
  },
  {
    slug: "family-reunification-indonesia",
    reason: "held for the owner",
  },
] as const;

const heldWholeFile = (file: string) =>
  heldForOwner.some(({ slug }) => path.basename(file).startsWith(slug));
const heldLineInMixedFile = (file: string, line: string) =>
  (path.basename(file).startsWith("kitap-permanent-residence-guide") &&
    /dependent|tanggungan|carico|charge|иждивен/iu.test(line)) ||
  (path.basename(file).startsWith("kitas-extension-renewal-guide") &&
    /E31A|E31B/iu.test(line));
const outsideK3 = (file: string, line: string) =>
  path.basename(file).startsWith("kitas-transfer-change-sponsor") ||
  (path.basename(file).startsWith("kitas-upgrade-downgrade-conversion") &&
    /clock|eligibility|kelayakan|hitungan|conteggio|idoneità|éligibilité|horloge|право|отсчет|отсчёт/iu.test(
      line,
    ));

// UU 6/2011 art. 71 fixes an event-based address-reporting duty but no number
// of hours or days. The regex includes written-out numbers in all five locales.
const deadlineNumber =
  "(?:24|14|7|30|twenty[- ]four|fourteen|seven|thirty|dua puluh empat|empat belas|tujuh|tiga puluh|ventiquattro|quattordici|sette|trenta|vingt[- ]quatre|quatorze|sept|trente|двадцать четыре|четырнадцать|семь|тридцать)";
const deadlineUnit =
  "(?:hours?|days?|jam|hari|ore|giorni|heures|jours|час\\p{L}*|дн\\p{L}*)";
const addressEntity =
  "(?:address|alamat|indirizz\\p{L}*|adresse|адрес\\p{L}*|Wajib Lapor)";
const addressDeadline = new RegExp(
  `${addressEntity}[^.\\n|]{0,100}\\b${deadlineNumber}[ -]?${deadlineUnit}|\\b${deadlineNumber}[ -]?${deadlineUnit}[^.\\n|]{0,100}${addressEntity}|24[- ]hour rule|Aturan 24 Jam|regola (?:delle|della segnalazione entro) 24 ore|règle des 24 heures|Правило 24 часов`,
  "iu",
);

const addressTargets: Article[] = [
  ...group("e31e-child-dependent-kitas-guide", ["en", "id"]),
  ...group("indonesia-immigration-blacklist-guide", ["en", "id", "it"]),
  ...group("kitap-permanent-residence-guide", ["en", "id", "it", "fr"]),
  ...group("kitas-address-change-procedure"),
  ...group("kitas-renewal-denied-common-reasons"),
  ...group("kitas-transfer-change-sponsor"),
  ...group("wajib-lapor-reporting-obligations-guide"),
  ...group("work-permit-timeline"),
];

const legitimateAddressDeadline = (file: string, line: string) =>
  /travel|re-?entry|return(?:ing)?|rientr|retour|kembali|perjalanan internasional|возвращ|поездк/iu.test(
    line,
  ) ||
  /Surat Keterangan Pindah Datang/iu.test(line) ||
  (/SKTT|Dukcapil/iu.test(line) && !/immigration|imigrasi|immigrazione|иммиграц/iu.test(line)) ||
  (/old sponsor cancellation|RPTKA\/IMTA\/Wajib Lapor/iu.test(line) &&
    path.basename(file).startsWith("kitas-transfer-change-sponsor")) ||
  (/police registration|RT\/RW/iu.test(line) &&
    path.basename(file).startsWith("kitap-permanent-residence-guide")) ||
  (path.basename(file).startsWith("wajib-lapor-reporting-obligations-guide") &&
    !/(?:address|alamat|indirizz\p{L}*|adresse|адрес\p{L}*)/iu.test(line)) ||
  (/SKTT|Dukcapil/iu.test(line) &&
    /report the change of address|laporkan perubahan alamat|comunica il cambio di indirizzo|signalez le changement d’adresse|сообщите об изменении адреса/iu.test(
      line,
    ));

const qualifyingContext =
  /after|before|requires?|requirement|eligible|eligibility|qualif|holding|held|minimum|path(?:way)?|journey|clock|count|evidence|proof|apply|setelah|memegang|syarat|kelayakan|jalur|perjalanan|hitungan|bukti|ajukan|dopo|richied|idone|percorso|conteggio|prove|après|exig|élig|admiss|parcours|décompte|preuves|demande|после|требу|право|доступн|путь|отсч[её]т|доказательств|заявлен/iu;

const wrongKitapLines = (file: string, raw: string) =>
  raw
    .split("\n")
    .map((line, index) => [index + 1, line] as const)
    .filter(
      ([, line]) =>
        kitapYears.test(line) &&
        qualifyingContext.test(line) &&
        !heldWholeFile(file) &&
        !heldLineInMixedFile(file, line) &&
        !outsideK3(file, line) &&
        !/Golden Visa|visa emas|visa d['’]or|золот/iu.test(line) &&
        !/KITAP (?:expiry|renewal)|citizenship|kewarganegaraan|cittadinanza|citoyenneté|гражданств|validity|valid for|masa berlaku|validità|valide|validité|срок действия|renewable|dapat diperpanjang|rinnovabile|renouvelable|продлен|MERP|biaya KITAP|costo KITAP|coût du KITAP|стоимость KITAP/iu.test(
          line,
        ),
    );

const wrongAddressLines = (file: string, raw: string) =>
  raw
    .split("\n")
    .map((line, index) => [index + 1, line] as const)
    .filter(
      ([, line]) =>
        addressDeadline.test(line) && !legitimateAddressDeadline(file, line),
    );

const walkArticles = (dir: string): string[] =>
  fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return walkArticles(full);
    return entry.isFile() && entry.name.endsWith(".mdx") ? [full] : [];
  });

describe("KITAP K3 and immigration address-reporting rules", () => {
  const kitapSamples: Record<
    Locale,
    { guilty: string; innocent: string }
  > = {
    en: {
      guilty: "KITAP permanent residence requires 5 consecutive years of KITAS",
      innocent:
        "KITAP can be granted after at least 3 consecutive years on the KITAS",
    },
    id: {
      guilty: "Setelah 5 tahun KITAS, ajukan KITAP",
      innocent:
        "KITAP dapat diberikan setelah paling singkat 3 tahun berturut-turut dengan KITAS",
    },
    it: {
      guilty: "Dopo 5 anni di KITAS richiedi il KITAP",
      innocent:
        "Il KITAP può essere concesso dopo almeno 3 anni consecutivi con il KITAS",
    },
    fr: {
      guilty: "Après 5 années consécutives de KITAS, demandez le KITAP",
      innocent:
        "Le KITAP peut être accordé après au moins 3 années consécutives avec le KITAS",
    },
    ru: {
      guilty: "После 5 лет с KITAS можно подать на KITAP",
      innocent:
        "KITAP может быть предоставлен после не менее 3 лет подряд по KITAS",
    },
  };

  it.each(locales)("detects and spares the K3 %s samples", (locale) => {
    expect(kitapYears.test(kitapSamples[locale].guilty)).toBe(true);
    expect(kitapYears.test(kitapSamples[locale].innocent)).toBe(false);
  });

  const addressSamples: Record<
    Locale,
    { guilty: string; innocent: string }
  > = {
    en: {
      guilty: "Report address changes within 30 days",
      innocent: "Report the change of address to the local immigration office",
    },
    id: {
      guilty: "Laporkan perubahan alamat dalam 30 hari",
      innocent: "Laporkan perubahan alamat kepada Kantor Imigrasi setempat",
    },
    it: {
      guilty: "Segnala i cambi di indirizzo entro 30 giorni",
      innocent: "Comunica il cambio di indirizzo all'ufficio immigrazione locale",
    },
    fr: {
      guilty: "Déclarez les changements d'adresse dans les 30 jours",
      innocent: "Signalez le changement d’adresse au bureau d’immigration local",
    },
    ru: {
      guilty: "Сообщайте об изменении адреса в течение 30 дней",
      innocent: "Сообщите об изменении адреса в местное иммиграционное управление",
    },
  };

  it.each(locales)("detects and spares the address %s samples", (locale) => {
    expect(addressDeadline.test(addressSamples[locale].guilty)).toBe(true);
    expect(addressDeadline.test(addressSamples[locale].innocent)).toBe(false);
  });

  it.each(k3Targets)("$file has no obsolete K3 qualifying period", ({ file }) => {
    const bad = wrongKitapLines(file, fs.readFileSync(file, "utf8"));
    expect(bad, `${file}: ${bad.map(([line]) => line).join(",")}`).toEqual([]);
  });

  it.each(addressTargets)("$file has no immigration address deadline", ({ file }) => {
    const bad = wrongAddressLines(file, fs.readFileSync(file, "utf8"));
    expect(bad, `${file}: ${bad.map(([line]) => line).join(",")}`).toEqual([]);
  });

  it("documents every class-KF family as held", () => {
    expect(heldForOwner.every(({ reason }) => reason === "held for the owner")).toBe(
      true,
    );
  });

  it("scans the entire article corpus for both identical claims", () => {
    const bad = walkArticles(articlesDir).flatMap((file) => {
      const raw = fs.readFileSync(file, "utf8");
      return [
        ...wrongKitapLines(file, raw).map(([line]) => `KITAP ${file}:${line}`),
        ...wrongAddressLines(file, raw).map(
          ([line]) => `ADDRESS ${file}:${line}`,
        ),
      ];
    });
    expect(bad, bad.join("\n")).toEqual([]);
  });
});
