import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record (KBLI data files under apps/mouth/data):
// - kbli-gold-all.json, key 56101, whatYouNeed: the Restoran scope is
//   "NIB + Standard Certificate" at Medium-Low risk for micro businesses and
//   at Medium-High risk (Gubernur, 14 Hari) for small, medium and large ones.
//   It is never Low risk with NIB only. 56101 is open to PMA at 100% and sits
//   on no Lampiran II row, so it is not reserved for MSMEs.
// - kbli-pma-review-notices.json, key 56102: no foreign-ownership reservation
//   was located, but OSS lists the code only at Mikro and Kecil scale, so PT
//   PMA eligibility must be confirmed in OSS. It is neither "closed" nor
//   "reserved for UMKM" (kbli-faq-hold-review.test.ts pins the same stance).
const articles = path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it", ".fr", ".ru"];
const read = (category: string, slug: string, locale: string) =>
  fs.readFileSync(
    path.join(articles, category, `${slug}${locale}.mdx`),
    "utf8",
  );

const RIGHT_RISK =
  /Medium-High|Menengah Tinggi|medio-alto|Moyen-[ÉE]lev[ée]|Средне-Высокий/i;
// A low-risk verdict in the same clause as the code 56101. "Medium-Low risk"
// is the micro-scale truth, so a preceding "medium-" spares it.
const LOW_VERDICT_56101 =
  /56101[^.\n|]{0,140}?(?:(?<!medium-)low[- ]risk|risiko rendah|basso rischio|rischio basso|faible risque|risque faible|низк[а-яё]*\s+риск)/i;
const LOW_CELL = /^(?:Low|Rendah|Basso|Faible|Низкий)(?![\p{L}-])/iu;
const NIB_ONLY = /\b(?:only|saja|Solo NIB|uniquement)\b|Только NIB/i;

const rowOf = (raw: string, code: string) =>
  raw
    .split("\n")
    .filter((l) => new RegExp(`^\\|(?:[^|]*\\|)?[^|]*\\b${code}\\b`).test(l));

describe("56101 wrong-claim detectors (guilt and innocence)", () => {
  it.each([
    "KBLI 56101 (Restoran) allows 100% foreign ownership through PT PMA with low risk classification.",
    "restoran menggunakan kode 56101 (risiko rendah, 100% PMA diperbolehkan)",
    "il 56101 (Restoran) è a basso rischio con un iter semplice",
    "un restaurant (56101, faible risque), et non",
    "это ресторан (56101, низкий риск), а не",
  ])("flags: %s", (s) => expect(LOW_VERDICT_56101.test(s)).toBe(true));
  it.each([
    "**56101** (restaurant, Medium-Low risk at micro scale)",
    "restaurant (56101), not a food stall (56103, medium risk)",
    "cafes use 56303 (low risk), restaurants use 56101. Bars are low risk",
    "56101 risque Moyen-Élevé au-delà de l'échelle micro",
    "56303 is low risk",
  ])("spares: %s", (s) => expect(LOW_VERDICT_56101.test(s)).toBe(false));
  it.each(["Low", "Rendah", "Basso", "Faible", "Низкий"])(
    "low risk cell: %s",
    (s) => expect(LOW_CELL.test(s)).toBe(true),
  );
  it.each(["Medium-Low (micro) / Medium-High (small)", "Menengah Tinggi"])(
    "not a low risk cell: %s",
    (s) => expect(LOW_CELL.test(s)).toBe(false),
  );
});

describe("KBLI 56101 is never Low risk with NIB only", () => {
  const slug = "kbli-2025-license-permit-requirements";
  it.each(locales)("%s license table rows for 56101", (locale) => {
    const rows = rowOf(read("business", slug, locale), "56101");
    expect(rows.length).toBe(2);
    for (const row of rows) {
      const cells = row.split("|").map((c) => c.trim());
      expect(cells[3]).not.toMatch(LOW_CELL);
      expect(cells[3]).toMatch(RIGHT_RISK);
      expect(cells[4]).not.toMatch(NIB_ONLY);
      expect(cells[4]).toContain("Sertifikat Standar");
    }
  });
  it.each(locales)("%s never calls a restaurant low risk", (locale) => {
    const raw = read("business", slug, locale);
    expect(raw).not.toMatch(
      /(?:restaurant|restoran|ristorante)\s+(?:berisiko rendah|a basso rischio|à faible risque)|low-risk restaurant|Ресторану с низким риском/i,
    );
  });

  const fnb = "kbli-2025-food-beverage-fnb";
  it.each(locales)("%s F&B guide gives 56101 its real risk", (locale) => {
    const raw = read("business", fnb, locale);
    expect(raw).not.toMatch(LOW_VERDICT_56101);
    expect(raw).not.toMatch(/(?:Codes?|Kode|Codici|Коды)\s*:\s*56101\b/);
    expect(raw).not.toMatch(/\(56101,\s*56109/);
    const [row] = rowOf(raw, "56101").filter((l) => l.includes("**56101**"));
    expect(row).not.toMatch(/\|\s*Rendah\b/);
    expect(row).toMatch(RIGHT_RISK);
    expect(row).toContain("Sertifikat Standar");
    expect(raw).toMatch(RIGHT_RISK);
  });

  const conv = "kbli-2025-regulatory-convergence";
  it.each(locales)(
    "%s beach-club scenario puts 56101 at Medium-High",
    (locale) => {
      const raw = read("business", conv, locale);
      const m = raw.match(/\*\*56101\*\*\s*\(([^)]*)\)/);
      expect(m).not.toBeNull();
      expect(m?.[1]).toMatch(RIGHT_RISK);
      expect(m?.[1]).not.toMatch(
        /Medium-Low|Menengah Rendah|medio-basso|Moyen-Faible|Средне-Низкий/i,
      );
    },
  );
});

describe("KBLI 56101 restaurants are not reserved for MSMEs", () => {
  const reserved =
    /^.*(?:restaurant|ristorant|restoran|рестор).*(?:reserved|dicadangkan|riservat|réservé|зарезервирован).*$/im;
  it.each([
    "Small restaurants reserved for local MSMEs.",
    "- Small restaurants (reserved for MSME)",
    "- Restoran kecil (dicadangkan untuk UMKM)",
    "- Ristoranti di piccole dimensioni (riservati alle MSME)",
    "Les petits restaurants sont réservés aux PME locales.",
    "- Небольшие рестораны (зарезервированы для MSME)",
  ])("flags: %s", (s) => expect(reserved.test(s)).toBe(true));
  it.each([
    "- Small retail (reserved for MSME)",
    "Restaurant codes are not limited to MSMEs",
    "Les codes de restauration ne sont pas limités aux PME",
    "- Travel agencies (49% foreign cap)",
  ])("spares: %s", (s) => expect(reserved.test(s)).toBe(false));

  const guide = "starting-a-business-in-indonesia-complete-guide";
  it.each(locales)("%s starting guide", (locale) => {
    const raw = read("business", guide, locale);
    expect(raw).not.toMatch(reserved);
    expect(raw).toMatch(
      /^.*(?:Restaurant codes|Les codes de restauration|Коды ресторанной).*Usaha Besar.*$/m,
    );
  });

  const dining = "bali-opens-new-dining-frontiers-march-2026s-restaurant-wave";
  const wrongDining =
    /majority stakes in large-scale|saham mayoritas dalam operasi makanan|quote maggioritarie in grandi operazioni|smaller neighborhood establishments retain|usaha kecil di lingkungan tetangga tetap|piccoli stabilimenti di quartiere mantengono/i;
  it.each(["", ".id", ".it"])("%s dining article", (locale) => {
    const raw = read("immigration", dining, locale);
    expect(raw).not.toMatch(wrongDining);
    expect(raw).toMatch(/^(?=.*56101)(?=.*100\s?%)(?=.*PT PMA).*$/m);
  });
});

describe("KBLI 56102 PT PMA eligibility is confirm-in-OSS", () => {
  const closed =
    /Closed|Tertutup|Chiuso|Fermé|Закрыт|reserved|dikhususkan|riservat|réservé|зарезервирован/i;
  const section = (raw: string) =>
    raw.match(/### KBLI 56102[\s\S]*?(?=\n### )/)?.[0] ?? "";
  it.each([
    "**PMA Access: Closed (micro/small only)**",
    "KBLI 56102 is explicitly reserved for micro and small enterprises",
    "**Akses PMA: Tertutup (hanya mikro/kecil)**",
    "**Accès PMA : Fermé (micro/petit uniquement)**",
    "**Доступ для PMA: Закрыт (только микро/малый бизнес)**",
  ])("flags: %s", (s) => expect(closed.test(s)).toBe(true));
  it.each([
    "**PMA Access: Confirm in OSS (OSS lists Mikro and Kecil scale only)**",
    "no foreign-ownership reservation for KBLI 56102 was located",
    "aucune réserve de propriété étrangère",
    "резервирования в пользу национального капитала",
  ])("spares: %s", (s) => expect(closed.test(s)).toBe(false));

  const fps = "kbli-2025-fnb-personal-services-bali-2026";
  it.each(locales)("%s F&B and personal services guide", (locale) => {
    const raw = read("business", fps, locale);
    const sec = section(raw);
    expect(sec).not.toBe("");
    expect(sec).not.toMatch(closed);
    expect(sec).toMatch(/OSS/);
    const [row] = rowOf(raw, "56102");
    expect(row).not.toContain("❌");
    expect(row).toMatch(/OSS/);
    const faq =
      raw.match(
        /^ *answer: ".*56102 food trucks?.*$|^ *answer: ".*food truck KBLI 56102.*$/m,
      )?.[0] ?? "";
    expect(faq).not.toMatch(closed);
  });

  const rbg = "restaurant-business-guide";
  it.each(locales)("%s restaurant guide scopes 56102 correctly", (locale) => {
    const raw = read("business", rbg, locale);
    expect(raw).not.toMatch(/56101 \(restaurant\) or 56102/);
    expect(raw).not.toMatch(/56102 \((?:cafe|café)/i);
    expect(raw).toMatch(/56102 covers food stalls[^.]*confirm in OSS/);
  });
});

describe("PMA Accessibility Rule and the 56101 versus 56103 comparison", () => {
  const umkmReserved =
    /(?:reserved|dikhususkan|riservat[eoi]|réservées?|зарезервирован\w*)[^\n]{0,40}UMKM|(?:for Indonesian entrepreneurs|untuk pengusaha Indonesia|per imprenditori indonesiani|aux entrepreneurs indonésiens|для индонезийских предпринимателей)/i;
  it.each([
    "**micro and small-scale activities are reserved for Indonesian UMKM**.",
    "**aktivitas skala mikro dan kecil dikhususkan untuk UMKM Indonesia**.",
    "- Un singolo caffè o una lavanderia sono per imprenditori indonesiani.",
    "- Un seul café ou une seule laverie est destiné aux entrepreneurs indonésiens",
    "- Отдельное кафе или прачечная предназначены для индонезийских предпринимателей",
  ])("flags: %s", (s) => expect(umkmReserved.test(s)).toBe(true));
  it.each([
    "The consumer-facing laundry model is UMKM territory.",
    "**a PT PMA is by law a large enterprise (Usaha Besar)**",
    "- A single café or laundry is unlikely to reach the large-enterprise threshold on its own",
  ])("spares: %s", (s) => expect(umkmReserved.test(s)).toBe(false));

  const fps = "kbli-2025-fnb-personal-services-bali-2026";
  it.each(locales)("%s states the PMA rule from the data", (locale) => {
    const raw = read("business", fps, locale);
    expect(raw).not.toMatch(umkmReserved);
    expect(raw).toMatch(
      /^(?=.*Usaha Besar)(?=.*56101)(?=.*56102)(?=.*OSS).*$/m,
    );
  });

  const lowerOrBetter =
    /56103[^.\n]{0,80}(?:medium[- ]risk|risiko menengah|rischio medio|a medio rischio|risque moyen|средн[а-яё]* риск)|(?:better choice|pilihan yang lebih baik|scelta migliore|meilleur choix|лучшим выбором)|no advantage to registering|Tidak ada keuntungan dari mendaftarkan|Non esiste alcun vantaggio nel registrarsi|aucun avantage à s'enregistrer|Нет никаких преимуществ в регистрации|(?:additional|tambahan|aggiuntiva) LSPr|LSPr (?:additional|tambahan|aggiuntiva)|additional LSPr certification/i;
  it.each([
    "while 56103 (Kedai Makanan/Food Stall) is medium risk requiring additional LSPr certification.",
    "the medium-risk classification makes 56101 the better choice for most formal restaurant concepts",
    "not a food stall (56103, medium risk). Choosing 56103 unnecessarily subjects you",
    "bukan kedai makanan (56103, risiko menengah)",
    "Non esiste alcun vantaggio nel registrarsi con una classificazione di rischio più alta.",
    "а не продуктовый ларек (56103, средний риск)",
  ])("flags: %s", (s) => expect(lowerOrBetter.test(s)).toBe(true));
  it.each([
    "Medium-risk F&B businesses (56103 and 56210) submit a self-assessment",
    "Codes: 56103, 56210.",
    "(56103 in KBLI 2020, now 56102). The two codes cover different activities",
    "| **56103** | Food Stall | Kedai Makanan | Sedang (Medium) | Yes | HSP, SLHS, LSPr |",
  ])("spares: %s", (s) => expect(lowerOrBetter.test(s)).toBe(false));

  const fnb = "kbli-2025-food-beverage-fnb";
  it.each(locales)("%s never ranks 56101 against a 56103 stall", (locale) => {
    const raw = read("business", fnb, locale);
    expect(raw).not.toMatch(lowerOrBetter);
    const maps = raw
      .split("\n")
      .filter((l) => /56103[^\n]{0,200}56102/.test(l));
    expect(maps.length).toBeGreaterThanOrEqual(2);
  });
});

describe("56103 and 56109 are KBLI 2020 codes, not live 2025 risk levels", () => {
  const live2020 =
    /^\| \*\*56103\*\*|^### 56103|(?:Codes?|Kode|Codici|Коды)\s*:\s*56103|\(56103 (?:and|dan|e|et|и) 56210\)|(?:Codes?|Kode|Codici|Коды)\s*:\s*56109|(?:Low-risk businesses|risiko rendah|basso rischio|faible risque|низким риском)[^\n]{0,40}\(56109|^\| \*\*56109\*\*[^\n]*\|\s*Rendah|56103[^.\n|]{0,80}(?:medium risk|risiko menengah|rischio medio|risque moyen|средний риск)/im;
  it.each([
    "| **56103** | Food Stall | Kedai Makanan | Sedang (Medium) | Yes | HSP, SLHS, LSPr |",
    "### 56103 — Kedai Makanan (Food Stall)",
    "Codes: 56103, 56210.",
    "Medium-risk F&B businesses (56103 and 56210) submit",
    "Low-risk businesses (56109, 56290, 56302)",
    "Kode: 56109, 56290, 56302",
    "| **56109** | Other Restaurants | Restoran | Rendah (Low) | Yes | HSP |",
    "a food stall (56103, medium risk)",
  ])("flags: %s", (s) => expect(live2020.test(s)).toBe(true));
  it.each([
    "### 56102 — Kedai Makanan (Food Stall; KBLI 2020 code 56103)",
    "| **56102** | Food Stall (KBLI 2020: 56103) | Kedai Makanan | Confirm in OSS | Confirm in OSS | HSP |",
    "KBLI 2020 code 56103 no longer exists in KBLI 2025. That activity maps to 56102",
    "Codes: 56210.",
    "Low-risk businesses (56290, 56302, 56303)",
    "| **56109** | Other Restaurants | Restoran | See 56101 (KBLI 2020 code) | Yes | HSP |",
    "(56103 in KBLI 2020, now 56102)",
  ])("spares: %s", (s) => expect(live2020.test(s)).toBe(false));

  const fnb = "kbli-2025-food-beverage-fnb";
  it.each(locales)("%s maps the 2020 codes forward", (locale) => {
    const raw = read("business", fnb, locale);
    expect(raw).not.toMatch(live2020);
    const sec = raw.match(/### 56102 —[\s\S]*?(?=\n### )/)?.[0] ?? "";
    expect(sec).toMatch(/56103/);
    expect(sec).toMatch(/OSS/);
    const s109 = raw.match(/### 56109 —[\s\S]*?(?=\n### )/)?.[0] ?? "";
    expect(s109).not.toBe("");
    expect(s109).not.toMatch(/\*\*Rendah/);
    expect(s109).toMatch(/56101/);
  });

  const inference =
    /unlikely to reach|sulit mencapai|difficilmente raggiungono|atteint difficilement|вряд ли/i;
  it.each(locales)("%s states only the investment threshold", (locale) => {
    const raw = read(
      "business",
      "kbli-2025-fnb-personal-services-bali-2026",
      locale,
    );
    expect(raw).not.toMatch(inference);
    expect(raw).toMatch(
      /^- .*(?:10 billion|10 miliar|10 miliardi|10 milliards|10 миллиардов).*$/m,
    );
  });
});

describe("mobile food is 56102, not 56101, and 56103 is not a live 2025 code", () => {
  const foodTruckTo56101 =
    /(?:food trucks?|фуд-трак\w*)[^.\n]{0,160}56101|56101[^.\n]{0,160}(?:food trucks?|фуд-трак\w*)|Mobile Food Service[^\n]{0,200}56101[^\n]{0,200}Menengah Tinggi/i;
  const catchAll =
    /catch-all code|kode serbaguna|codice generico|code fourre-tout|общий код/i;
  const stall56103Medium =
    /\|\s*56103\s*\|\s*(?:Medium|Menengah|Medio|Moyen|Средний)/;
  it.each([
    "Food trucks — Mobile food service operations carried by 56101 (Restoran)",
    "in KBLI 2025 the 56101 code covers food trucks",
    "Mobile Food Service: these activities are carried by 56101, Menengah Tinggi",
    "This is the catch-all code for F&B concepts",
    "Ini adalah kode serbaguna untuk konsep F&B",
    "| Food Stall | 56103 | Medium | NIB + Sertifikat Standar |",
    "| Kedai Makanan | 56103 | Menengah | NIB |",
  ])("flags: %s", (s) =>
    expect(
      foodTruckTo56101.test(s) || catchAll.test(s) || stall56103Medium.test(s),
    ).toBe(true),
  );
  it.each([
    "food trucks, pop-up stands and food stands — is 56102 in KBLI 2025: confirm in OSS. Food service in a permanent building is 56101",
    "Food service in a permanent building is 56101 (Restoran)",
    "| Food Stall / Food Truck (KBLI 2020: 56103) | 56102 | Confirm in OSS | Confirm in OSS |",
    "- 56210 — Event Catering",
  ])("spares: %s", (s) =>
    expect(
      foodTruckTo56101.test(s) || catchAll.test(s) || stall56103Medium.test(s),
    ).toBe(false),
  );

  const fnb = "kbli-2025-food-beverage-fnb";
  it.each(locales)("%s F&B guide routes mobile food to 56102", (locale) => {
    const raw = read("business", fnb, locale);
    expect(raw).not.toMatch(foodTruckTo56101);
    expect(raw).not.toMatch(catchAll);
    const s109 = raw.match(/### 56109 —[\s\S]*?(?=\n\n---|\n### )/)?.[0] ?? "";
    expect(s109).toMatch(/(?:food truck|фуд-трак)[^.]{0,200}56102/i);
    expect(s109).toMatch(/permanent|permanen|permanente|постоянн/i);
    const [row] = rowOf(raw, "56102").filter((l) => l.includes("**56102**"));
    expect(row).toMatch(/SLHS/);
    expect(row).not.toMatch(/LSPr/);
  });

  const lpr = "kbli-2025-license-permit-requirements";
  it.each(locales)("%s license guide has no live 56103", (locale) => {
    const raw = read("business", lpr, locale);
    expect(raw).not.toMatch(stall56103Medium);
    expect(raw).not.toMatch(/^- 56103\b/m);
    expect(raw).not.toMatch(/^\|[^|]*\|\s*56103\s*\|/m);
    const [row] = rowOf(raw, "56102");
    expect(row).toMatch(/OSS/);
    expect(row).not.toMatch(/LSPr/);
  });

  it.each(locales)("%s restaurant guide states the 56101 risk", (locale) => {
    const raw = read("business", "restaurant-business-guide", locale);
    expect(raw).not.toMatch(/Risk levels vary from low to medium/);
    expect(raw).toMatch(
      /56101 is Medium-Low risk at micro scale and Medium-High from small scale up/,
    );
  });

  // Threshold basis: F&B (56xxx) counts per 2-digit KBLI (56) per Kabupaten/Kota
  // (Permen BKPM 5/2025 Pasal 26); personal services (96xxx) keep the general
  // basis, more than IDR 10 billion per KBLI per location (Perpres 10/2021
  // Pasal 7(1); BKPM 5/2025 Pasal 26(1)-(2)).
  const fnbBasis: Record<string, RegExp> = {
    en: /per 2-digit KBLI \(56\) per Kabupaten\/Kota/,
    id: /per KBLI 2 digit \(56\) per Kabupaten\/Kota/,
    it: /per KBLI a 2 cifre \(56\) per (?:ogni )?Kabupaten\/Kota/,
    fr: /par KBLI à 2 chiffres \(56\) et par Kabupaten\/Kota/,
    ru: /на 2-значный KBLI \(56\) на (?:каждый )?Kabupaten\/Kota/,
  };
  const generalBasis: Record<string, RegExp> = {
    en: /per KBLI per location/,
    id: /per KBLI per lokasi/,
    it: /per KBLI per località/,
    fr: /par KBLI et par emplacement/,
    ru: /на KBLI на локацию/,
  };
  it.each(locales)(
    "%s personal-services states each threshold basis where it applies",
    (locale) => {
      const raw = read(
        "business",
        "kbli-2025-fnb-personal-services-bali-2026",
        locale,
      );
      const key = locale === "" ? "en" : locale.slice(1);
      // The rule paragraph carries both bases and the statute cites.
      const rule = raw
        .split("\n")
        .find((l) => /Perpres 10\/2021 Pasal 7\(1\)/.test(l));
      expect(rule).toBeDefined();
      expect(rule).toMatch(generalBasis[key]);
      expect(rule).toMatch(/Pasal 26\(1\)/);
      expect(rule).toMatch(fnbBasis[key]);
      expect(rule).toMatch(/Permen BKPM 5\/2025 Pasal 26\)/);
      // The F&B bullet uses the F&B basis, the 96xxx part the general one.
      const bullet = raw.split("\n").find((l) => /^- .*96xxx/.test(l));
      expect(bullet).toBeDefined();
      expect(bullet).toMatch(fnbBasis[key]);
      expect(bullet).toMatch(generalBasis[key]);
      // The F&B FAQ answer uses the F&B basis (it concerns a cafe/food truck).
      const faq = raw
        .split("\n")
        .find((l) => /^\s+answer:.*KBLI 56102/.test(l));
      expect(faq).toBeDefined();
      expect(faq).toMatch(
        // en/fr/ru carry the English FAQ answer
        ["", ".fr", ".ru"].includes(locale) ? fnbBasis.en : fnbBasis[key],
      );
    },
  );

  const fnbPlain = "kbli-2025-food-beverage-fnb";
  it.each(locales)(
    "%s food-truck rows: HSP only, SLHS at Kecil for Kedai Makan, KBLI 2020 label",
    (locale) => {
      for (const stem of [fnbPlain, lpr]) {
        const raw = read("business", stem, locale);
        const row = raw
          .split("\n")
          .find(
            (l) =>
              /^\|/.test(l) &&
              /food truck|фуд-трак/i.test(l) &&
              /56102/.test(l),
          );
        expect(row, stem).toBeDefined();
        expect(row).toMatch(/HSP; SLHS \(Kecil, Kedai Makan\)/);
        expect(row).not.toMatch(/HSP, SLHS \(Kecil\)/);
        expect(row).toMatch(/KBLI 2020 ?: 56103\/56104\/56109/);
        expect(row).not.toMatch(/KBLI 2020 ?: 56103\)/);
      }
      const raw = read("business", fnbPlain, locale);
      const [row109] = rowOf(raw, "56109");
      expect(row109).toMatch(/OSS/);
    },
  );
});
