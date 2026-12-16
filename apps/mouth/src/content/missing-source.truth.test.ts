import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// An article never tells the reader that its own source was missing: «the
// article content was not provided», «could not be verified at the time of
// publication», «this article appears to cover…». Such a sentence is a note of
// the news pipeline. What the source does not say is left out.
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

// A page with no content at all. Whether it stays online is the owner's choice.
const waitsForTheOwner =
  /^[a-z_-]+\/press-release-february-2026-board-of-commissioners/;

const missing = [
  // en
  /\bcontent (?:of the article )?(?:is|was|were) (?:not (?:provided|available)|unavailable)/i,
  /\b(?:article content|details?|total|responsibilities|report|regulation)\b[^.]{0,80} (?:were|was|are|is|have|has) not (?:been )?(?:made )?available (?:in the (?:provided|source|sourced|available)|for review)/i,
  /\bno (?:article|body) content\b|\bsource material examined\b|\blimited source detail\b/i,
  /\b(?:source|article|regulation)\b[^.]{0,40} (?:could not be independently verified|lacks verification)/i,
  /\bnot (?:been )?disclosed in available sources\b|\bin the available source material\b/i,
  /\bthis article appears to\b|\bthe topic reflects\b/i,
  // id
  /\bkonten (?:lengkap )?(?:artikel )?(?:spesifik |lengkap )?tidak (?:tersedia|disediakan)/i,
  /\btidak tersedia (?:dalam (?:konten yang diberikan|bahan|materi sumber)|untuk ditinjau)|\bbelum tersedia dalam materi sumber/i,
  /\b(?:sumber|peraturan)\b[^.]{0,60} (?:tidak|belum) (?:dapat di)?verifikasi|\bsumber asli(?:nya)?\b[^.]{0,40} belum terverifikasi/i,
  /\btanpa konten artikel\b|\bartikel ini tampaknya\b|\bdetail sumber yang terbatas\b|\bdalam sumber yang tersedia\b/i,
  // it
  /\bcontenuto (?:specifico |completo )?dell['’]articolo non (?:è|sia|fosse) (?:stato )?(?:fornito|disponibile)/i,
  /\bnon (?:siano|fossero|erano|sono) (?:stati )?disponibili (?:nel (?:contenuto fornito|materiale)|per la revisione)/i,
  /\b(?:fonte originale|articolo di origine|regolamento)\b[^.]{0,40} non (?:ha|è|hanno) (?:potuto essere|stat[oa]) verificat/i,
  /\bsenza contenuti? dell['’]articolo\b|\bquesto articolo sembra\b|\bfonte originale non forniva\b/i,
  // fr
  /\bcontenu (?:spécifique |complet )?de l['’]article (?:ne soit pas|n['’]est pas|n['’]a(?:it)? pas été|est) (?:fourni|disponible|indisponible)/i,
  /\bpas disponibles? dans le matériel source\b|\bsans contenu d['’]article\b|\bcet article semble\b/i,
  /\b(?:source originale|article source|règlement)\b[^.]{0,60} (?:n['’]a pas pu être vérifié|manque de vérification|n['’]a fourni aucun contenu)/i,
  // ru
  /(?:содержание|текст) статьи (?:не был[оа]? (?:предоставлен|доступ)|недоступ)/i,
  /не были доступны в исходном материале|эта статья, по-видимому/i,
  /(?:первоисточник|исходная статья|постановления)[^.]{0,40} (?:не мог(?:ла)? быть независимо проверен|не имеет подтверждения|не содержал основного)/i,
];
const tellsItHadNoSource = (line: string) => missing.some((p) => p.test(line));

describe("articles do not say that their source was missing", () => {
  it.each([
    "The article content was not provided, preventing a specific analysis.",
    "While the specific article content is unavailable, several jurisdictions moved.",
    "With no article content available, analysis is based on contextual knowledge.",
    "The breakdown by visa category was not available in the source material examined.",
    "While the full details of the article content were not available for review, policy changed.",
    "The original source for this article could not be independently verified at time of publication.",
    "The paper reported the story, but the original source article lacks verification at time of publication.",
    "This article appears to cover a travel narrative about a journey in Lombok.",
    "Konten artikel tidak disediakan, sehingga analisis spesifik tidak dapat dilakukan.",
    "Meskipun konten artikel spesifik tidak tersedia, beberapa negara mengubah aturannya.",
    "Rincian per kategori visa tidak tersedia dalam materi sumber yang diperiksa.",
    "Sumber asli untuk artikel ini tidak dapat diverifikasi secara independen pada saat publikasi.",
    "Artikel ini tampaknya memuat narasi perjalanan.",
    "Il contenuto dell'articolo non è stato fornito, impedendo un'analisi specifica.",
    "I dettagli della gara non erano disponibili nel materiale di fonte.",
    "La fonte originale di questo articolo non ha potuto essere verificata in modo indipendente.",
    "Questo articolo sembra trattare un racconto di viaggio.",
    "Le contenu de l'article n'a pas été fourni, empêchant une analyse spécifique.",
    "Bien que le contenu spécifique de l'article ne soit pas disponible, les règles changent.",
    "La source originale de cet article n'a pas pu être vérifiée de manière indépendante.",
    "Cet article semble couvrir un récit de voyage.",
    "Содержание статьи не было предоставлено, что препятствует конкретному анализу.",
    "Хотя полный текст статьи недоступен, тема важна.",
    "Исходная статья не могла быть независимо проверена на момент публикации.",
    "Эта статья, по-видимому, описывает путешествие.",
  ])("catches: %s", (line) => {
    expect(tellsItHadNoSource(line)).toBe(true);
  });

  it.each([
    "No official number of affected travelers has been published.",
    "The first reports did not give the dates, the venue, or the reasons for the move.",
    "The visa is not available for citizens of these countries.",
    "The form is not available online: bring it to the office.",
    "This article covers the rules for a PT PMA.",
    "The sponsor could not be verified, so the application was refused.",
    "Formulir ini tidak tersedia secara daring.",
    "Il modulo non è disponibile online.",
    "Le visa n'est pas disponible pour ces nationalités.",
    "Эта статья описывает правила для PT PMA.",
  ])("spares: %s", (line) => {
    expect(tellsItHadNoSource(line)).toBe(false);
  });

  // Headings of a section that the pipeline left without any text under them.
  const isHollow = (section: string) =>
    /^### /m.test(section) &&
    section
      .split("\n")
      .slice(1)
      .every((line) => /^\s*$|^#{3,6} |^---\s*$/.test(line));

  it("tells a hollow section from a written one", () => {
    expect(
      isHollow("Bali Zero Take\n\n### Insight\n\n### Advice\n\n---\n"),
    ).toBe(true);
    expect(
      isHollow("Bali Zero Take\n\n### Insight\n\nText.\n\n### Advice\n"),
    ).toBe(false);
    expect(isHollow("Common Questions\n\n")).toBe(false);
  });

  it("no article keeps a section of headings without text", () => {
    const offenders = files.flatMap((rel) =>
      fs
        .readFileSync(path.join(articlesDir, rel), "utf8")
        .split(/^## /m)
        .slice(1)
        .filter(isHollow)
        .map((section) => `${rel}: ## ${section.split("\n")[0]}`),
    );
    expect(offenders).toEqual([]);
  });

  it("no article keeps one of them", () => {
    const offenders = files
      .filter((rel) => !waitsForTheOwner.test(rel))
      .flatMap((rel) =>
        fs
          .readFileSync(path.join(articlesDir, rel), "utf8")
          .replace(/[  ]/g, " ")
          .split("\n")
          .flatMap((line, i) =>
            tellsItHadNoSource(line)
              ? [`${rel}:${i + 1}: ${line.slice(0, 200)}`]
              : [],
          ),
      );
    expect(files.length).toBeGreaterThan(1000);
    expect(offenders).toEqual([]);
  });
});
