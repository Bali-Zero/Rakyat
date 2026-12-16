import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Coretax DJP, in use since 1 January 2025, needs no e-FIN: not for access, not for a new password, not
// for filing (DJP press release SP-81, October 2025; Coretaxpedia). DJP Online keeps the returns, payments
// and billing codes of tax year 2024 and before. A billing code lives 336 hours, 14 days.
const articlesDir = path.resolve(
  process.env.ARTICLES_TEST_DIR || path.join(__dirname, "articles"),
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

// A sentence that wraps over several lines is one sentence.
const paragraphs = (text: string) => {
  const out: { line: number; text: string }[] = [];
  text.split("\n").forEach((raw, i) => {
    const s = raw.trim();
    const starts = /^(?:[-*|#>]|\d+\.|[a-zA-Z_]+:|<|\{)/.test(s);
    const last = out[out.length - 1];
    if (!s) out.push({ line: i + 1, text: "" });
    else if (!starts && last?.text) last.text += ` ${s}`;
    else out.push({ line: i + 1, text: s });
  });
  return out.filter((p) => p.text);
};

const word = (list: string, flags = "iu") =>
  new RegExp(`(?<![\\p{L}\\p{N}])(?:${list})(?![\\p{L}\\p{N}])`, flags);

const efin = word("[eE]-?FIN", "u");
const denied = word(
  "no|not|nor|nobody|no one|without|never|neither|instead of|stopped|dropped|wrong|tidak|tanpa|bukan|sebagai ganti|keliru|non|senza|né|nessun\\p{L}*|al posto|sbagliato|pas|n['’]\\p{L}+ plus|ne \\p{L}+ plus|sans|aucun\\p{L}*|à la place|faux|не|без|ни|нет|вместо|неверно",
);
const oldPortal = /DJP Online|2024/iu;
const noClaim = /\?|^#|^(?:title|seoTitle|tags|coverImageAlt|entityMentions):/u;
// «Register for an EFIN; the process is not difficult» still asks for an e-FIN:
// the «not» has to stand in the same clause.
const clauses = (text: string) => text.split(/;\s+|(?<=[.!])\s+/u);
const needsEfin = (text: string) =>
  !oldPortal.test(text) &&
  !noClaim.test(text) &&
  clauses(text).some(
    (c) => efin.test(c) && !denied.test(c) && !before2025.test(c),
  );

const viaOldPortal =
  /(?<!\p{L})(?:file|filed|filing|submit|submitted|send|report|log ?in|register|generate|create|pay|lapor\p{L}*|kirim\p{L}*|masuk|login|buat|ajukan|daftar|accedi|accedere|invia\p{L}*|inoltra\p{L}*|presenta\p{L}*|registra\p{L}*|genera\p{L}*|crea|cré[eé]\p{L}*|déclar\p{L}*|dépos\p{L}*|envoy\p{L}*|connect\p{L}*|пода\p{L}*|отправ\p{L}*|войд\p{L}*|созда\p{L}*)(?!\p{L})[^.|?]{0,70}?(?<!\p{L})(?:via|through|at|to|on|in|melalui|lewat|di|ke|su|tramite|sur|par|через|на|в)\s+(?:the |il |le )?\**(?:DJP Online|djponline)/iu;
const opensOldPortal =
  /DJP Online\**:\s*(?:open|go|log|click|buka|masuk|klik|apri|accedi|clicca|ouvr|connect|clique|откро|войд|нажм)/iu;
const goesToOldPortal =
  /(?<!\p{L})(?:visit|open|go to|kunjungi|buka|visita|apri|vai su|visitez|ouvrez|allez sur|откройте|перейдите на)\s+\**(?:DJP Online|djponline\S*)\**\s+(?:to|and|untuk|dan|per|e|pour|et|чтобы|и)(?!\p{L})/iu;
const usesOldPortal =
  /(?<!\p{L})(?:use|using|gunakan|menggunakan|usa|usare|utilis\p{L}*|использ\p{L}*)\s+\**(?:DJP Online|djponline)\**\s+(?:to|for|untuk|per|pour|чтобы|для)/iu;
const warnsOff =
  /(?<!\p{L})(?:do not|don['’]t|must not|should not|cannot|can['’]t|never|tidak (?:boleh|bisa|perlu)|jangan|non|ne|не)\s+(?:use|file|submit|pay|register|log|gunakan|lapor\p{L}*|ajukan|usare|presentare|utilis\p{L}*|dépos\p{L}*|пода\p{L}*|использ\p{L}*)(?!\p{L})/iu;
const before2025 =
  /(?<![\p{L}\p{N}])20(?:1\d|2[0-4])(?!\d)|(?<!\p{L})(?:old|lama|vecchi\p{L}*|ancien\p{L}*|стар\p{L}*|legacy|already|sudah|già|replac\p{L}*|menggantikan|digantikan|sostitui\p{L}*|rempla\p{L}*|замен\p{L}*|no longer|tidak lagi|non più|previous\p{L}*|sebelumnya|precedent\p{L}*|used to|had|pernah|avevi|aviez|было?)(?!\p{L})/iu;
// The page that compares the two portals, and the news about the return of 2024.
const aboutTheOldPortal =
  /coretax-vs-djp-online-what-changed|indonesia-extends-2024-annual-tax-return/u;
const filesInOldPortal = (text: string) =>
  /djp ?online/iu.test(text) &&
  !before2025.test(text) &&
  !/\?/u.test(text) &&
  clauses(text).some(
    (c) =>
      (viaOldPortal.test(c) ||
        opensOldPortal.test(c) ||
        goesToOldPortal.test(c) ||
        usesOldPortal.test(c)) &&
      !warnsOff.test(c),
  );

const codeLife =
  /billing[^|.;]{0,120}?(?:(?<![\d.,])(?:30|7|48|24)[\s-]?(?:days?|hours?|hari|jam|giorni|ore|jours?|heures|дн\p{L}*|час\p{L}*)|one month|satu bulan|un mese|un mois|один месяц)/iu;
const lives =
  /valid|lasts?|berlaku|valab|действ|expir|kedaluwarsa|kadaluarsa|scad|time limit|batas waktu/iu;
const wrongCodeLife = (text: string) => codeLife.test(text) && lives.test(text);

describe("Coretax is how the tax office is reached today", () => {
  it.each([
    "You need an EFIN to file your annual return online.",
    "4. Masukkan EFIN Anda",
    "Register for an EFIN; the process is not difficult.",
    "Ogni titolare di NPWP deve attivare l'EFIN per i servizi telematici.",
    "Tout titulaire d'un NPWP doit activer son EFIN.",
    "Для подачи отчётности нужен EFIN.",
    "Coretax asks for an EFIN once more.",
  ])("catches an e-FIN still asked for: %s", (text) => {
    expect(needsEfin(text)).toBe(true);
  });
  it.each([
    "Coretax needs no e-FIN to log in.",
    "Instead of an EFIN, you need two things in Coretax.",
    "The EFIN matters only for a return in the old DJP Online.",
    "e-FIN tidak diperlukan.",
    "L'e-FIN non serve.",
    "EFIN не нужен.",
    "In Coretax nobody asks for an EFIN.",
    "L'EFIN n'est plus demandé dans Coretax.",
    "Coretax dropped the e-FIN.",
    "Do I still need an EFIN in Indonesia?",
  ])("spares: %s", (text) => {
    expect(needsEfin(text)).toBe(false);
  });

  it.each([
    "File your SPT through DJP Online by 31 March.",
    "Laporkan SPT Masa melalui DJP Online setiap bulan.",
    "Accedi a Coretax o presenta la dichiarazione su DJP Online.",
    "Log in at **djponline.pajak.go.id**",
    "DJP Online: open e-Filing and upload the return.",
    "Use DJP Online to file your monthly return.",
    "Créez le code de facturation sur DJP Online.",
    "Создайте платёжный код через DJP Online.",
    "Visit djponline.pajak.go.id to file the return.",
    "Kunjungi DJP Online untuk melaporkan SPT.",
    "Invia la dichiarazione tramite DJP Online.",
  ])("catches the old portal given as today's: %s", (text) => {
    expect(filesInOldPortal(text)).toBe(true);
  });
  it.each([
    "Returns for tax year 2024 and before are filed in DJP Online.",
    "If you had a DJP Online account, set a new password.",
    "File through Coretax, which replaces DJP Online.",
    "Pay the 2023 balance through DJP Online.",
    "Do not file your 2025 return through DJP Online.",
    "You must not file your return through DJP Online.",
    "Visit Coretax to file the return.",
  ])("spares: %s", (text) => {
    expect(filesInOldPortal(text)).toBe(false);
  });

  it.each([
    "The billing code is valid for 30 days.",
    "Kode billing berlaku 7 hari.",
    "The billing code is valid for one month.",
    "The billing code lasts 30 days.",
    "Il codice billing scade dopo 48 ore.",
  ])("catches a wrong life of the billing code: %s", (text) => {
    expect(wrongCodeLife(text)).toBe(true);
  });
  it.each([
    "The billing code is valid for 336 hours (14 days) from issue.",
    "Kode billing berlaku 14 hari.",
    "The billing code is valid for 14 days; pay within 30 days of the SKPKB.",
    "The tax office answers within 30 days.",
  ])("spares: %s", (text) => {
    expect(wrongCodeLife(text)).toBe(false);
  });

  it("no article keeps one of them", () => {
    const offenders = files.flatMap((rel) => {
      const text = fs
        .readFileSync(path.join(articlesDir, rel), "utf8")
        .replace(/[\u00a0\u202f]/g, " ");
      if (!/e-?fin\b|djp ?online|billing/iu.test(text)) return [];
      return paragraphs(text)
        .filter(
          ({ text }) =>
            needsEfin(text) ||
            (filesInOldPortal(text) && !aboutTheOldPortal.test(rel)) ||
            wrongCodeLife(text),
        )
        .map(({ line, text }) => `${rel}:${line}: ${text.slice(0, 160)}`);
    });
    expect(files.length).toBeGreaterThan(1000);
    expect(offenders).toEqual([]);
  });
});
