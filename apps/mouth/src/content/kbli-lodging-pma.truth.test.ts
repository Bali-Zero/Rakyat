import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: Perpres 10/2021 as amended by Perpres 49/2021, Lampiran II
// (bidang usaha DIALOKASIKAN untuk Koperasi dan UMKM), p.15, entry 48: the
// "Vila" row (KBLI 55203, ex-55193) and the "Pondok Wisata" row (KBLI 55201).
// Both are reserved: max foreign 0%, a PT PMA cannot register them anywhere in
// Indonesia (apps/mouth/data/kbli-gold-all.json, entries 55201 and 55203,
// whatYouNeed). The articles below must never call them open to PMA.
const root = path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it", ".fr", ".ru"];
const read = (rel: string) => fs.readFileSync(path.join(root, rel), "utf8");

// A table row of the two reserved codes that still carries a 100% cap.
const openRow = /^\|\s*(?:55201|55203)\s*\|[^\n]*\|\s*100%\s*\|/m;
const reservedRow = (code: string) =>
  new RegExp(`^\\|\\s*${code}\\s*\\|[^\\n]*\\|\\s*0%\\s*\\|`, "m");
// "PT PMA can operate / own under 55203" in its open-claim shapes, per language.
const openClaim =
  /55203[^\n]{0,80}100% (?:open to foreign ownership|foreign ownership)|PT PMA with 100% foreign ownership can operate under 55203|permits 100% foreign ownership|mengizinkan 100% kepemilikan asing|consente il 100% di proprietà straniera|PT PMA with the correct Villa KBLI|PT PMA dengan lisensi Villa KBLI|PT PMA con la corretta licenza Villa KBLI|\*\*PT PMA \+ KBLI 55203\*\*|(?:Yes|Ya|Sì|Oui|Да) \((?:100% PMA|PMA al 100%)[^)]*\)|(?:Yes|Ya|Sì|Oui|Да)[^|\n]{0,4}\(100% PMA|Ya \(100% PMA diizinkan\)|Semua kode terbuka 100% untuk PMA|All codes are 100% open to PMA|Tutti i codici sono aperti al 100% a PMA|Tous les codes sont ouverts à 100% aux PMA|Все коды на 100% открыты для PMA/;

describe("detectors: guilt and innocence", () => {
  it.each([
    "| 55203 | Vila (commercial villa activity)  | 100% | Critical |",
    "| 55201 | Homestay | 100% | De facto WNI only |",
    "Yes. KBLI 55203 (commercial villa) is 100% open to foreign ownership (PMA).",
    "All codes are 100% open to PMA (foreign investment).",
    "the correct structure is **PT PMA + KBLI 55203**, never the homestay",
    "| PMA eligible | De facto no | Yes (100% PMA permitted) |",
    "Semua kode terbuka 100% untuk PMA (penanaman modal asing).",
  ])("flags the wrong claim: %s", (s) => {
    expect(openRow.test(s) || openClaim.test(s)).toBe(true);
  });
  it.each([
    "| 55204 | Apartemen Hotel | 100% | Digital nomad segment |",
    "| 55203 | Vila (commercial villa activity)  | 0%   | Reserved |",
    "| 55201 | Homestay | 0% | Reserved for Koperasi/UMKM |",
    "KBLI 55203 is reserved for cooperatives and MSMEs, so a PT PMA cannot register it.",
    "PT PMA with 100% foreign ownership can operate under 55204 apart-hotel.",
  ])("spares the right or unrelated text: %s", (s) => {
    expect(openRow.test(s) || openClaim.test(s)).toBe(false);
  });
});

describe("KBLI 55201 / 55203 are reserved for Koperasi/UMKM (0% foreign)", () => {
  const guide =
    "business/kbli-2025-hospitality-villa-hotel-bali-investment-guide";
  const airbnb =
    "business_regulations/balis-airbnb-era-under-pressure-what-the-2026-rules-mean-for-short-stay-rentals";
  const nominee = "business_regulations/pt-pma-vs-nominee-the-math-of-the-bet";

  it.each(locales)("hospitality guide%s: reserved, never open to PMA", (l) => {
    const raw = read(`${guide}${l}.mdx`);
    expect(raw).not.toMatch(openRow);
    expect(raw).not.toMatch(openClaim);
    expect(raw).toMatch(reservedRow("55201"));
    expect(raw).toMatch(reservedRow("55203"));
    expect(raw).toMatch(/Koperasi\/UMKM|cooperatives and MSMEs/);
  });

  it.each(locales)(
    "hospitality guide%s: no PT PMA route for 55203 in capital cell or Path 1",
    (l) => {
      const raw = read(`${guide}${l}.mdx`);
      expect(raw).not.toMatch(
        /IDR 2[.,]5B\+ (?:for|untuk|per|для) PT PMA|2,5 milliards d'IDR\+ pour PT PMA/,
      );
      expect(raw).not.toMatch(
        /(?:Best for: single villa|Terbaik untuk: satu vila|Ideale per: singola villa|Idéal pour : villa unique|подходит для: одной виллы)/,
      );
      // Path 1 lists only the codes the data files give as open to PMA.
      expect(raw).toMatch(/55101-55104, 55204, 55209, 55901/);
      expect(raw).not.toMatch(/55101-55106/);
      // Table: 55105 closed to foreign investment, 55106 allocated to Koperasi/UMKM.
      expect(raw).not.toMatch(
        /^\|\s*(?:55105|55106)\s*\|[^\n]*\|\s*100%\s*\|/m,
      );
      expect(raw).toMatch(reservedRow("55105"));
      expect(raw).toMatch(reservedRow("55106"));
      // Frontmatter description, capital paradox, InfoCard, alternative line.
      expect(raw).not.toMatch(
        /PT PMA compliance architecture for hotel, villa, and management operators/,
      );
      expect(raw).toMatch(
        /why villa and homestay codes are reserved for Koperasi\/UMKM/,
      );
      expect(raw).not.toMatch(
        /For a single villa operation|Untuk operasi satu vila|Per la gestione di una singola villa|Pour une seule opération de villa|Для одной виллы:/,
      );
      expect(raw).not.toMatch(
        /Most luxury villas in Canggu|Sebagian besar vila mewah|La maggior parte delle villa di lusso|La plupart des villas de luxe|Большинство роскошных вилл/,
      );
      expect(raw).not.toMatch(/Running villas or a hotel through a company/);
      expect(raw).not.toMatch(
        /Alternative: PMDN operating company with PMA as silent investor|Alternatif: perusahaan operasional PMDN dengan PMA|Alternativa: società operativa PMDN con PMA|Альтернатива: операционная компания PMDN с PMA/,
      );
      // The no-path sentence: licence holder is Koperasi/UMKM, and no "itself".
      expect(raw).not.toMatch(
        /No path below lets a PT PMA register|mendaftarkan sendiri 55203|registrare da sola 55203|d'enregistrer elle-même le 55203|самостоятельно зарегистрировать 55203/,
      );
      expect(raw).toMatch(
        /(?:For a villa \(55203\) or a homestay \(55201\), whatever the path, the licence holder \(NIB and TDUP\) must be a Koperasi\/UMKM entity; a PT PMA can only hold the codes open to PMA in the table above\.|Untuk vila \(55203\) atau homestay \(55201\), apa pun jalurnya, pemegang izin \(NIB dan TDUP\) harus berupa entitas Koperasi\/UMKM; PT PMA hanya dapat memegang kode yang terbuka untuk PMA pada tabel di atas\.|Per una villa \(55203\) o un homestay \(55201\), qualunque sia il percorso, il titolare della licenza \(NIB e TDUP\) deve essere un soggetto Koperasi\/UMKM; una PT PMA può detenere solo i codici aperti alle PMA nella tabella sopra\.|Pour une villa \(55203\) ou un homestay \(55201\), quelle que soit la voie, le titulaire de la licence \(NIB et TDUP\) doit être une entité Koperasi\/UMKM ; une PT PMA ne peut détenir que les codes ouverts aux PMA dans le tableau ci-dessus\.|Для виллы \(55203\) или homestay \(55201\) при любом пути держателем лицензии \(NIB и TDUP\) должна быть структура Koperasi\/UMKM; PT PMA может держать только коды, открытые для PMA, из таблицы выше\.)/,
      );
    },
  );

  it.each(["", ".id", ".it"])(
    "airbnb article%s: villa KBLI is no PMA route",
    (l) => {
      const raw = read(`${airbnb}${l}.mdx`);
      expect(raw).not.toMatch(openClaim);
      expect(raw).toMatch(/55203/);
      expect(raw).toMatch(
        /Koperasi|cooperatives and MSMEs|cooperative e MSME|koperasi/,
      );
    },
  );

  it.each(["", ".id", ".it"])(
    "nominee article%s: 55201 and 55203 named as reserved, not TERTUTUP or open",
    (l) => {
      const raw = read(`${nominee}${l}.mdx`);
      expect(raw).not.toMatch(/55201[^\n]{0,80}TERTUTUP/);
      expect(raw).not.toMatch(
        /55203[^\n]{0,80}(?:100% open nationally|100% terbuka secara nasional|aperta? al 100% a livello nazionale)/,
      );
      expect(raw).toMatch(/55201[^\n]{0,160}(?:Koperasi\/UMKM)/);
      expect(raw).toMatch(
        /55203[^\n]{0,160}(?:Koperasi\/UMKM|cooperatives and MSMEs)/,
      );
    },
  );
});
