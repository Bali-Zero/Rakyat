import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// When a stay can be extended and what an overstay costs.
// Permenkumham 22/2023 arts. 97 and 116 (as amended by 11/2024): the ordinary
// extension. Arts. 151 to 158: the permit for forced circumstances (ITKT), up to
// 30 days. There is no paid "emergency extension". Law 6/2011 art. 78 with
// PP 45/2024 annex VI.A.1: up to 60 days a charge, after that deportation. The permit
// to change to another stay permit (11/2024 arts. 86A, 94A) is not an extension.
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

const emergency =
  /\bemergency (?:visa |stay )?extensions?\b|\bperpanjangan (?:visa |izin tinggal )?darurat\b|\bprorog\p{L}* (?:d['’]emergenza|di emergenza)|\bprolongations? d['’]urgence|экстренн\p{L}+ продлен\p{L}+/iu;
const offered =
  /\b(?:IDR|Rp|USD|\d+\s*[-–]?\s*\d*\s*(?:days?|hari|giorni|jours|дн\p{L}+))|\b(?:possible|request|apply|get|pay|granted|approved|if needed|dimungkinkan|ajukan|jika perlu|bayar|possibile|chiedi|richiedi|se necessario|demandez|possible|si nécessaire)\b|(?:возможн|запрос|подайте|при необходимости)/iu;
const denied =
  /\b(?:no|not|never|cannot|tidak|bukan|jangan|non|nessun\p{L}*|pas|aucun\p{L}*|n['’]existe)\b|(?<!\p{L})(?:нет|не|никак\p{L}*)(?!\p{L})|\?/iu;
const ofAPassport =
  /(?:extensions?|darurat|emergenza|urgence|продлен\p{L}*) (?:of |for |del |du |de )?(?:a |the |your |their |votre )?(?:passport|paspor|passaporto|passeport|паспорт)/iu;
// A denial counts only in its own clause: «…for IDR 500,000; no appointment».
const clauses = (line: string) => line.split(/(?<=[;.])\s+/u);
const offersEmergencyExtension = (line: string) =>
  offered.test(line) &&
  clauses(line).some(
    (part) =>
      emergency.test(part) && !denied.test(part) && !ofAPassport.test(part),
  );

const asks =
  /\b(?:apply|submit|file|renew(?:ed|s)?|ajukan|diperpanjang|rinnova\p{L}*|presenta\p{L}*|chied\p{L}*|demander|soumettre|postuler|déposer)\b|(?:подай\p{L}*|подач\p{L}*)/iu;
const oldWindow =
  /\b30\s?(?:[-–]|to|hingga|sampai|a|à|до)\s?60 (?:days?|hari|giorni|jours|дней)(?!\p{L})[^.|]{0,20}(?:before|sebelum|prima|avant|до)|за 30\s?[-–]\s?60 дней до/iu;
const advisesAgainst =
  /\b(?:do not|don['’]t|never|jangan|non|ne)\b|(?<!\p{L})не(?!\p{L})/iu;
const wrongWindow = (line: string) =>
  asks.test(line) && oldWindow.test(line) && !advisesAgainst.test(line);

const days = "(?:days?|hari|giorni|jours|дн\\p{L}+)";
const payment =
  /\b(?:fine|payment|denda|pembayaran|multa|pagamento|amende|paiement)\b|(?<!\p{L})(?:оплат\p{L}*|штраф\p{L}*)/iu;
const deadline = new RegExp(
  `(?<!\\p{L})(?:leave|exit|depart|meninggalkan|keluar|lasciare|quitter|покинуть)(?!\\p{L})[^.|]{0,40}(?:within|dalam|entro|dans les|в течение) (?:3\\s?[-–]\\s?)?7 ${days}`,
  "iu",
);
const leaveAfterPaying = (line: string) =>
  clauses(line).some(
    (part) =>
      payment.test(part) &&
      deadline.test(part) &&
      !denied.test(part) &&
      !/\bEPO\b/u.test(part),
  );
const notAtTheAirport =
  /\b(?:pay\p{L}*|payment|bayar|pembayaran|pag\p{L}+|paie\p{L}*|paye\p{L}*|оплат\p{L}*)\b[^.|]{0,80}\((?:NOT|BUKAN|NON|PAS|НЕ)(?: at the| di| in| à l['’]| в)? ?(?:airport|bandara|aeroporto|aéroport|аэропорту)/iu;

const published = (raw: string) =>
  raw.match(/^publishedAt: ["']?(\d{4}-\d{2}-\d{2})/m)?.[1] ?? "";

describe("extending a stay and overstaying", () => {
  it.each([
    "- Emergency extension possible (short term, limited)",
    "2. **Request an emergency extension** and explain the reason",
    "Request an emergency extension; bring your passport.",
    "Request an emergency extension for IDR 500,000; no appointment needed.",
    "- **Tourist visa emergency extension:** IDR 500,000 - 1,000,000",
    "- Perpanjangan darurat dimungkinkan (jangka pendek, terbatas)",
    "- Possibile proroga d’emergenza (breve termine, limitata)",
    "- Prolongation d’urgence possible (court terme, limitée)",
    "- Возможно экстренное продление (на короткий срок)",
  ])("catches an emergency extension on offer: %s", (line) => {
    expect(offersEmergencyExtension(line)).toBe(true);
  });
  it.each([
    'There is no general "emergency extension" that anyone can buy for a few days.',
    "Can I get an emergency extension at the airport?",
    "Non esiste una «proroga d'emergenza» generale che chiunque possa comprare.",
    "Some citizens can get an emergency extension of their passport at the embassy.",
    "The permit for forced circumstances lasts up to 30 days.",
  ])("spares: %s", (line) => {
    expect(offersEmergencyExtension(line)).toBe(false);
  });

  it.each([
    "1. Submit extension application 30-60 days before expiry",
    "Il KITAS si rinnova generalmente 30-60 giorni prima della scadenza.",
    "- Ajukan 30-60 hari sebelum kedaluwarsa",
    "1. Presenta la domanda di proroga 30-60 giorni prima della scadenza",
    "1. Soumettre la demande de prolongation 30 à 60 jours avant l’expiration",
    "1. Подайте заявление на продление за 30–60 дней до истечения",
  ])("catches the old window of a KITAS extension: %s", (line) => {
    expect(wrongWindow(line)).toBe(true);
  });
  it.each([
    "Apply from 30 days before expiry (from three months before, if your KITAS lasts more than one year).",
    "Processing takes 30-60 days.",
    "Collect the papers 30-60 days before expiry.",
    "Do not apply 30-60 days before expiry: the window opens 30 days before.",
  ])("spares: %s", (line) => {
    expect(wrongWindow(line)).toBe(false);
  });

  it.each([
    "7. **You must leave Indonesia within 7 days** of fine payment for overstay cases.",
    "7. **Anda harus meninggalkan Indonesia dalam 7 hari** setelah pembayaran denda untuk kasus overstay.",
    "7. **Dovete lasciare Indonesia entro 7 giorni** dal pagamento della multa nei casi di overstay.",
    "7. **Vous devez quitter l'Indonésie dans les 7 jours** suivant le paiement de l'amende dans les cas de dépassement de séjour.",
    "7. **Вы обязаны покинуть Индонезию в течение 7 дней** после оплаты штрафа в случаях превышения срока пребывания.",
  ])("catches an invented deadline to leave: %s", (line) => {
    expect(leaveAfterPaying(line)).toBe(true);
  });
  it("spares a sentence that denies the deadline", () => {
    expect(
      leaveAfterPaying(
        "There is no obligation to leave Indonesia within 7 days of fine payment.",
      ),
    ).toBe(false);
  });
  it("spares the seven days of an exit permit", () => {
    expect(
      leaveAfterPaying(
        "4. You must leave Indonesia within 7 days of the date of issue.",
      ),
    ).toBe(false);
  });
  it("catches a fine that cannot be paid at the airport", () => {
    expect(
      notAtTheAirport.test(
        "- Payment must be made before departure at immigration office (NOT airport)",
      ),
    ).toBe(true);
    expect(
      notAtTheAirport.test("You pay at the airport, when you leave."),
    ).toBe(false);
  });

  it("no article keeps one of them", () => {
    expect(files.length).toBeGreaterThan(1000);
    const offenders = files.flatMap((rel) => {
      const raw = fs
        .readFileSync(path.join(articlesDir, rel), "utf8")
        .replace(/[\u00a0\u202f]/g, " ");
      if (published(raw) > CUTOFF) return [];
      return raw.split("\n").flatMap((line, i) => {
        const overstay = /overstay|immigration-fines|simpangan/iu.test(raw);
        return offersEmergencyExtension(line) ||
          (/KITAS/u.test(raw) && wrongWindow(line)) ||
          (overstay && leaveAfterPaying(line)) ||
          notAtTheAirport.test(line)
          ? [`${rel}:${i + 1}: ${line.slice(0, 160)}`]
          : [];
      });
    });
    expect(offenders).toEqual([]);
  });
});
