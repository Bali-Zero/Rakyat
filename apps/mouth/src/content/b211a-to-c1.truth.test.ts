import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: the verified claim VISA-B211A-60 of
// src/content/_regulatory-claim-ledger.json ("B211A is superseded by C1; C1 is
// 60 days initial, extendable up to a maximum total stay of 180 days") and the
// canonical price list apps/backend-rag/backend/data/bali_zero_official_prices_2026.json,
// which sells only the C-codes (C1 Tourism and C6 Social Activity: first stay
// up to 60 days, extendable to 180 days in total; C2 Business: valid 60 days)
// and no B211A product. An article may still name the B211A, but only as the
// former code of the C1, never as the visa a reader should apply for today.
const root = path.join(process.cwd(), "src/content/articles/immigration");
const all = ["", ".id", ".it", ".fr", ".ru"];

type Case = {
  slug: string;
  locales: string[];
  wrong: Record<string, RegExp[]>;
  right: Record<string, string[]>;
};

const cases: Case[] = [
  {
    slug: "border-runs-indonesia-reality-check-2026",
    locales: all,
    wrong: {
      "": [/B211A Extended Visitor Visa/, /180-day B211A visa/],
      ".id": [/B211A Extended Visitor Visa/, /[Vv]isa B211A 180 hari/],
      ".it": [/B211A Extended Visitor Visa/, /visto B211A di 180 giorni/i],
      ".fr": [/Visa visiteur prolongé B211A/, /180-day B211A visa/],
      ".ru": [/B211A Extended Visitor Visa/, /180-day B211A visa/],
    },
    right: {
      "": [
        "C1 Tourist Visa (formerly B211A) (180 days)",
        "180-day C1 tourist visa (formerly B211A)",
      ],
      ".id": [
        "C1 Tourist Visa (formerly B211A) (180 hari)",
        "visa turis C1 (sebelumnya B211A) 180 hari",
      ],
      ".it": [
        "C1 Tourist Visa (formerly B211A) (180 giorni)",
        "visto turistico C1 (ex B211A) di 180 giorni",
      ],
      ".fr": [
        "Visa touristique C1 (anciennement B211A) (180 jours)",
        "180-day C1 tourist visa (formerly B211A)",
      ],
      ".ru": [
        "C1 Tourist Visa (formerly B211A) (180 дней)",
        "180-day C1 tourist visa (formerly B211A)",
      ],
    },
  },
  {
    slug: "visa-free-vs-evoa-indonesia-comparison",
    locales: ["", ".id", ".it"],
    wrong: {
      "": [/\*\*B211A visa\*\*/, /\(B211A or embassy visa\)/],
      ".id": [/\*\*Visa B211A\*\*/, /\(visa B211A atau/],
      ".it": [/\*\*Visto B211A\*\*/, /\(B211A o visto/],
    },
    right: {
      "": ["**C1 visa** (replaced the B211A;", "Yes (C1 or embassy visa)"],
      ".id": [
        "**Visa C1** (menggantikan B211A;",
        "Ya (visa C1 atau visa kedutaan)",
      ],
      ".it": [
        "**Visto C1** (ha sostituito il B211A;",
        "Sì (C1 o visto consolare)",
      ],
    },
  },
  {
    slug: "bali-residency-in-2025-2026-which-visa-actually-works-for-you",
    locales: all,
    wrong: {
      "": [/Tourist Visa \(B211A\)/],
      ".id": [/Visa Turis \(B211A\)/, /Visa B211A\?/, /dari B211A hingga/],
      ".it": [
        /Visto turistico \(B211A\)/,
        /visto turistico B211A/,
        /visto B211A\?/,
      ],
      ".fr": [/Visa Touristique \(B211A\)/],
      ".ru": [/Туристическая виза \(B211A\)/],
    },
    right: {
      "": [
        "**Tourist Visa (C1, which replaced the B211A)** — Formerly called the social-cultural visa",
      ],
      ".id": [
        "**Visa Turis (C1, yang menggantikan B211A)** — Dahulu disebut visa sosial-budaya",
        "Visa Turis C1 (pengganti B211A) untuk",
      ],
      ".it": [
        "**Visto turistico (C1, che ha sostituito il B211A)** — In passato chiamato visto socio-culturale",
        "visto turistico C1 (che ha sostituito il B211A) per",
      ],
      ".fr": [
        "**Visa Touristique (C1, qui a remplacé le B211A)** — Anciennement appelé le visa socio-culturel",
      ],
      ".ru": [
        "**Туристическая виза (C1, заменившая B211A)** — Ранее называвшаяся социально-культурной визой",
      ],
    },
  },
  {
    slug: "indonesias-digital-nomad-visa-what-remote-workers-need-to-know",
    locales: ["", ".id", ".it"],
    wrong: {
      "": [
        /(?<!replaced the )B211A Visitor Visa/,
        /the B211A with WFI/,
        /the B211A and Second Home/,
      ],
      ".id": [
        /(?<!menggantikan )B211A Visitor Visa/,
        /B211A dengan endorsement WFI/,
      ],
      ".it": [
        /(?<!sostituito il )Visto per visitatori B211A/,
        /il B211A con endorsement WFI/,
        /the B211A and Second Home/,
        /the B211A Visitor Visa/,
      ],
    },
    right: {
      "": [
        "The C1 Tourist Visa, which replaced the B211A Visitor Visa, is the most widely used route.",
        "the C1 (formerly B211A) with WFI endorsement",
      ],
      ".id": [
        "Visa Turis C1, yang menggantikan B211A Visitor Visa, adalah rute yang paling banyak digunakan.",
        "C1 (sebelumnya B211A) dengan endorsement WFI",
      ],
      ".it": [
        "Il Visto turistico C1, che ha sostituito il Visto per visitatori B211A, è la soluzione più utilizzata.",
        "il C1 (ex B211A) con endorsement WFI",
      ],
    },
  },
  {
    slug: "multiple-entry-vs-single-entry-visa-indonesia",
    locales: ["", ".id", ".it"],
    wrong: {
      "": [/Visit Visa \(B211A\)\*\*/],
      ".id": [/Budaya \(B211A\)\*\*/],
      ".it": [/culturale \(B211A\)\*\*/],
    },
    right: {
      "": ["2. **C1 Tourist / C6 Social Visit Visa (formerly B211A)**"],
      ".id": ["2. **Visa Wisata C1 / Kunjungan Sosial C6 (sebelumnya B211A)**"],
      ".it": ["2. **Visto turistico C1 / di visita sociale C6 (ex B211A)**"],
    },
  },
  {
    slug: "kitas-renewal-denied-common-reasons",
    locales: all,
    wrong: {
      "": [/conversion to B211A/],
      ".id": [/visa turis B211A/],
      ".it": [/visto turistico B211A/],
      ".fr": [/visa touristique B211A/],
      ".ru": [/визу B211A/],
    },
    right: {
      "": [
        "conversion to a C1 tourist visa, which replaced the B211A (60 days, extendable to 180 days in total)",
      ],
      ".id": [
        "visa turis C1, yang menggantikan B211A, berlaku 60 hari dan dapat diperpanjang hingga total 180 hari",
      ],
      ".it": [
        "visto turistico C1, che ha sostituito il B211A, valido 60 giorni ed estendibile fino a 180 giorni in totale",
      ],
      ".fr": [
        "visa touristique C1, qui a remplacé le B211A (60 jours, prolongeable jusqu'à 180 jours au total)",
      ],
      ".ru": [
        "туристическую визу C1, заменившую B211A (60 дней, продление до 180 дней в общей сложности)",
      ],
    },
  },
  {
    slug: "e23-employee-kitas-guide",
    locales: ["", ".id", ".it"],
    wrong: {
      "": [/B211A Business Visa/],
      ".id": [/B211A Business Visa/],
      ".it": [/B211A Business Visa/],
    },
    right: {
      "": ["Use a C2 Business Visa (60 days)"],
      ".id": ["Gunakan Visa Bisnis C2 (60 hari)"],
      ".it": ["Usa un Visto Business C2 (60 giorni)"],
    },
  },
  {
    slug: "indonesia-visa-landscape-what-every-foreign-visitor-and-investor-needs-to-know",
    locales: all,
    wrong: {
      "": [/phased out in favour of the C1/],
      ".id": [/ditinggalkan demi/],
      ".it": [/gradualmente eliminato/],
      ".fr": [/progressivement abandonné/],
      ".ru": [/поэтапно отменяется/],
    },
    right: {
      "": [
        "with the B211A now replaced by the C1 Tourist Visa, which allows a first stay of up to 60 days, extendable to 180 days in total",
      ],
      ".id": [
        "dengan B211A kini digantikan oleh Visa Wisatawan C1, yang mengizinkan masa tinggal pertama hingga 60 hari dan dapat diperpanjang hingga total 180 hari",
      ],
      ".it": [
        "con il B211A ormai sostituito dal C1 Tourist Visa, che consente un primo soggiorno fino a 60 giorni, prorogabile fino a 180 giorni in totale",
      ],
      ".fr": [
        "le B211A étant désormais remplacé par le C1 Tourist Visa, qui permet un premier séjour de 60 jours au plus, prolongeable jusqu'à 180 jours au total",
      ],
      ".ru": [
        "при этом B211A теперь заменена туристической визой C1, которая позволяет первое пребывание до 60 дней с продлением до 180 дней в общей сложности",
      ],
    },
  },
];

describe("B211A is presented as the former code of the C1, never as the current visa", () => {
  const stale =
    /(?<!(?:formerly|replaced the|ex|sebelumnya|menggantikan|anciennement|заменившая) )B211A visa/;
  it.each(["the B211A visa", "Get a B211A visa today", "B211A visa (60 days)"])(
    "rejects the stale framing: %s",
    (sample) => expect(stale.test(sample)).toBe(true),
  );
  it.each([
    "C1 visa (replaced the B211A; 60 days)",
    "C1 Tourist Visa (formerly B211A)",
    "a C1 tourist visa, which replaced the B211A (60 days)",
    "the C2 Business Visa (60 days)",
  ])("spares: %s", (sample) => expect(stale.test(sample)).toBe(false));

  for (const c of cases) {
    describe(c.slug, () => {
      it.each(c.locales)(
        "%s drops the stale code and names the C1",
        (locale) => {
          const raw = fs.readFileSync(
            path.join(root, `${c.slug}${locale}.mdx`),
            "utf8",
          );
          for (const w of c.wrong[locale]) expect(raw).not.toMatch(w);
          for (const r of c.right[locale]) expect(raw).toContain(r);
        },
      );
    });
  }
});
