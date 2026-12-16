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
  /\b(?:article content|content of the article) (?:is|was|were) (?:not (?:provided|available)|unavailable)/i,
  /\b(?:article content|details?|total|responsibilities|report|regulation)\b[^.]{0,80} (?:were|was|are|is|have|has) not (?:been )?(?:made )?available in the (?:provided|source|sourced|available) (?:article|content|data|information|material|report|reporting|source|sources|text)\b/i,
  /\b(?:article content|details?)\b[^.]{0,80} (?:were|was|are|is) not (?:made )?available for review/i,
  /\bno (?:article|body) content\b|\bsource material examined\b|\blimited source detail\b/i,
  /\b(?:source|article|regulation)\b[^.]{0,40} (?:could not be independently verified|lacks verification)/i,
  /\bnot (?:been )?disclosed in available sources\b|\bin the available source material\b/i,
  /\bthe article (?:likely|probably) (?:address|cover|describe|discuss|examine|explain|explore|focus|include|outline)\w*|\b(?:article content|this article|the article) is empty\b/i,
  /\bthis article appears to (?:address|be|cover|describe|discuss|examine|explain|explore|focus|include|outline|report)\b|\bthe topic reflects\b/i,
  /\blacks substantive content\b/i,
  /\bavailable from the source article\b|\bcheck_failed\b|\boriginal source index\b/i,
  /\bwithout access to the full article\b|\bcontent field is empty\b|\bnot provided in this article\b/i,
  /\bsource verification could not be confirmed\b|\b(?:organi[sz]ational context is limited|appointment lacks full context)\b/i,
  /\bverification of timelines and specifications was not possible\b|\b(?:source for this case|official press release) has not been independently verified\b/i,
  // id
  /\bkonten (?:lengkap )?artikel (?:spesifik |lengkap )?tidak (?:tersedia|disediakan)/i,
  /\btidak tersedia (?:dalam (?:konten yang diberikan|bahan|materi sumber)|untuk ditinjau)|\bbelum tersedia dalam materi sumber/i,
  /\b(?:sumber asli(?:nya)?|artikel sumber|sumber (?:untuk|dari) (?:artikel|kasus|berita)|peraturan ini)\b[^.]{0,60} (?:tidak|belum) (?:dapat )?(?:di|ter)verifikasi/i,
  /\btanpa konten artikel\b|\bartikel ini tampaknya (?:merupakan|memuat|membahas|mencakup|menjelaskan|berisi|mengulas)\b|\btidak memiliki konten substantif\b|\bdetail sumber yang terbatas\b/i,
  /\bartikel (?:ini|tersebut) (?:kemungkinan|mungkin) (?:membahas|memuat|menjelaskan|mencakup|mengulas|berisi)|\b(?:(?:isi|konten) )?artikel (?:ini )?kosong\b/i,
  /\bdari artikel sumber\b|\bindeks sumber asli\b|\btanpa akses ke konten artikel\b|\btidak disampaikan dalam artikel ini\b/i,
  /\bverifikasi sumber tidak dapat dikonfirmasi\b|\bkonteks organisasinya terbatas\b/i,
  // it
  /\bcontenuto (?:specifico |completo )?dell['’]articolo non (?:è|sia|fosse) (?:stato )?(?:fornito|disponibile)/i,
  /\bnon (?:siano|fossero|erano|sono) (?:stati )?disponibili (?:nel (?:contenuto fornito|materiale)|per la revisione)/i,
  /\b(?:fonte originale|articolo di origine)\b[^.]{0,40} non (?:ha|è|hanno) (?:potuto essere|stat[oa]) verificat/i,
  /\bregolamento\b[^.]{0,40} non (?:ha potuto essere|è stato) verificat[oa] in modo indipendente/i,
  /\bl['’]articolo probabilmente\b|\b(?:contenuto dell['’]articolo|questo articolo|l['’]articolo) è vuoto(?!\p{L})/iu,
  /\bsenza contenuti? dell['’]articolo\b|\bquesto articolo sembra (?:essere|trattare|coprire|descrivere|parlare|riguardare|esaminare|raccontare)\b|\bmanca di contenuti sostanziali\b|\bfonte originale non forniva\b/i,
  /\bdall['’]articolo di fonte\b|\bindice della fonte originale\b|\bsenza accesso al contenuto completo\b|\bnon sia fornito in questo articolo\b/i,
  /\bverifica della fonte non ha potuto\b|\bcontesto organizzativo è limitato(?!\p{L})/iu,
  // fr
  /\bcontenu (?:spécifique |complet )?de l['’]article (?:(?:ne soit pas|n['’]est pas|n['’]a(?:it)? pas été) (?:fourni|disponible)|est indisponible)/i,
  /\bpas disponibles? dans le matériel source\b|\bsans contenu d['’]article\b|\bcet article semble (?:être|couvrir|décrire|traiter|parler|aborder|porter|examiner)\b|\bmanque de contenu substantiel\b/i,
  /\bl['’]article (?:aborde|couvre|décrit|examine|explique|parle|présente|relate|traite) probablement(?!\p{L})|(?:\bcontenu de |\b)(?:l['’]|cet )article est vide(?!\p{L})|\bsource de cette affaire n['’]a pas été vérifiée/iu,
  /\bdisponible dans l['’]article source\b|\bsans accès au contenu complet\b|\bpas fourni dans cet article\b|\bvérification de la source n['’]a pu être\b/i,
  /\b(?:source originale|article source|règlement)\b[^.]{0,60} (?:n['’]a pas pu être vérifié|manque de vérification|n['’]a fourni aucun contenu)/i,
  // ru
  /(?:содержание|текст) статьи (?:не был[оа]? (?:предоставлен|доступ)|недоступ)/i,
  /не были доступны в исходном материале|эта статья, по-видимому/i,
  /статья, вероятно, (?:рассматривает|описывает|посвящена|охватывает|обсуждает|касается|содержит|объясняет)|не содержит (?:существенного контента|контента, кроме заголовка)|(?:содержание|текст) статьи (?:пуст|отсутствует)|(?:эта )?статья пуст(?:ая|а)(?!\p{L})/iu,
  /из исходной статьи|без доступа к полному содержанию|не приводится в этой статье|подтверждение источника не могло/i,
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
    "This article appears to be a service listing for a professional services firm.",
    "Questo articolo sembra essere una guida di riferimento.",
    "Cet article semble être une liste de services.",
    "Artikel ini tampaknya merupakan daftar layanan.",
    "The article titled 'Custom Report Excerpts' lacks substantive content.",
    "Artikel berjudul 'Custom Report Excerpts' tidak memiliki konten substantif.",
    "L'articolo intitolato 'Custom Report Excerpts' manca di contenuti sostanziali.",
    "L'article intitulé 'Custom Report Excerpts' manque de contenu substantiel.",
    "Статья под названием «Custom Report Excerpts» не содержит существенного контента.",
    "The article is empty.",
    "Artikel ini kosong.",
    "L'articolo è vuoto.",
    "L'article est vide.",
    "Эта статья пустая.",
    "Однако представленная статья не содержит контента, кроме заголовка.",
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
    "No breakdown by sector is available from the source article at this time.",
    "However, the source article behind this report carries a **check_failed** verification status.",
    "Without access to the full article content, this brief is based on the regulation's known scope.",
    "The source for this case has not been independently verified by Bali Zero.",
    "The article likely addresses Indonesia's capacity to absorb external shocks.",
    "Artikel tersebut kemungkinan membahas kapasitas Indonesia.",
    "L'articolo probabilmente affronta la capacità dell'Indonesia.",
    "L'article aborde probablement la capacité de l'Indonésie.",
    "La source de cette affaire n'a pas été vérifiée de manière indépendante.",
    "Le contenu de l'article est vide.",
    "Konten artikel kosong.",
    "Содержание статьи отсутствует.",
    "Статья, вероятно, рассматривает способность Индонезии.",
    "Belum ada rincian berdasarkan sektor yang tersedia dari artikel sumber saat ini.",
    "Tanpa akses ke konten artikel lengkap, ringkasan ini didasarkan pada cakupan regulasi.",
    "Non è disponibile alcuna ripartizione per settore dall'articolo di fonte.",
    "Senza accesso al contenuto completo dell'articolo, questa sintesi si basa sull'ambito noto.",
    "Aucun détail par secteur n'est disponible dans l'article source à ce stade.",
    "Sans accès au contenu complet de l'article, ce résumé est basé sur la portée connue.",
    "Из исходной статьи не доступна разбивка по секторам.",
    "Без доступа к полному содержанию статьи, этот обзор основан на известной сфере действия.",
  ])("catches: %s", (line) => {
    expect(tellsItHadNoSource(line)).toBe(true);
  });

  it.each([
    "Le contenu de l'article est disponible gratuitement.",
    "L'article est vidéo-illustré.",
    "No official number of affected travelers has been published.",
    "The first reports did not give the dates, the venue, or the reasons for the move.",
    "The visa is not available for citizens of these countries.",
    "The form is not available online: bring it to the office.",
    "This article covers the rules for a PT PMA.",
    "This article appears to apply to foreign companies only.",
    "Questo articolo sembra imporre un permesso anche agli stranieri.",
    "Cet article semble exiger une autorisation.",
    "Эта статья, вероятно, применяется и к иностранным компаниям.",
    "The sponsor could not be verified, so the application was refused.",
    "Formulir ini tidak tersedia secara daring.",
    "Il modulo non è disponibile online.",
    "Le visa n'est pas disponible pour ces nationalités.",
    "Эта статья описывает правила для PT PMA.",
    "Sumber dana yang tidak dapat diverifikasi menjadi alasan penolakan visa.",
    "The ministry's report was not available for review by the DPRD.",
    "Streaming content is not available in Indonesia.",
    "Konten tidak tersedia dalam bahasa Inggris.",
    "Data ini ada dalam sumber yang tersedia untuk umum.",
    "The statement was not detailed in the first reports.",
    "Il regolamento interno non è stato verificato dal notaio.",
    "The article of the law likely applies to a PT PMA.",
    "The sponsor's details were not available in the provided form.",
    "Artikel ini mungkin diperbarui bila aturannya berubah.",
    "L'article 33 de la loi impose probablement une autorisation.",
    "Dans ce cas, l'article impose probablement une autorisation.",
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
