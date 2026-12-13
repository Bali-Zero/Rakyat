import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record:
//  - apps/backend-rag/backend/data/bali_zero_official_prices_2026.json, item
//    "Cancel RPTKA": price "1.000.000 IDR" (the RPTKA cancellation service).
//  - the owner ruling of 2026-10-17 pinned in licence-prices-1017.test.ts: the
//    re-entry permit (MERP) is not a priced item for Bali Zero; a cost table
//    shows "on request" and never a USD amount.
const root = path.join(process.cwd(), "src/content/articles/immigration");
const locales = ["", ".id", ".it", ".fr", ".ru"];

const cells = (line: string) =>
  line
    .split("|")
    .slice(1, -1)
    .map((c) => c.trim());

// A table row whose FIRST cell names the RPTKA cancellation service.
const CANCEL_LABEL =
  /RPTKA\s+Cancellation|Pembatalan\s+RPTKA|cancellazione\s+RPTKA|Annulation\s+RPTKA|аннулирование\s+RPTKA/iu;
const isCancelRow = (line: string) =>
  line.trimStart().startsWith("|") && CANCEL_LABEL.test(cells(line)[0] ?? "");
const wrongCancelPrice = (line: string) =>
  isCancelRow(line) && /(?<![\d.,])500[.,]000(?![\d])/.test(line);
const rightCancelPrice = (line: string) =>
  isCancelRow(line) && /(?<![\d.,])1[.,]000[.,]000(?![\d])/.test(line);

// A table row whose FIRST cell names the MERP (exit-reentry permit) and that
// carries a USD amount in any other cell.
const isMerpRow = (line: string) =>
  line.trimStart().startsWith("|") && /\bMERP\b/.test(cells(line)[0] ?? "");
const merpUsdAmount = (line: string) =>
  isMerpRow(line) &&
  cells(line)
    .slice(1)
    .some((c) => /(?:USD|\$|долл)|\d+\s*(?:USD|долларов)/iu.test(c));
const merpOnRequest = (line: string) =>
  isMerpRow(line) &&
  /On request|Atas permintaan|Su richiesta|Sur demande|По запросу/u.test(line);

describe("RPTKA cancellation row follows the official price list", () => {
  it.each([
    "| **RPTKA Cancellation Only** | Cancel work permit | 500,000 | 3-5 days |",
    "| **Solo cancellazione RPTKA** | Cancellazione | 500.000 | 3-5 giorni |",
    "| **Только аннулирование RPTKA** | Аннулирование | 500,000 | 3–5 дней |",
  ])("rejects the 500,000 price: %s", (s) =>
    expect(wrongCancelPrice(s)).toBe(true),
  );
  it.each([
    "| **RPTKA Cancellation Only** | Cancel work permit | 1,000,000 | 3-5 days |",
    "| **Annulation RPTKA uniquement** | Annulation | 1,000,000 | 3-5 jours |",
    "| **Full KITAS Cancellation** | RPTKA + IMTA + Wajib Lapor + EPO | On request | 7-14 days |",
    "| **Pembatalan KITAS Lengkap** | RPTKA + IMTA | 500,000 | 7-14 hari |",
  ])("spares: %s", (s) => expect(wrongCancelPrice(s)).toBe(false));
  it.each(locales)("%s prices the RPTKA cancellation at 1,000,000", (l) => {
    const lines = fs
      .readFileSync(
        path.join(root, `kitas-cancellation-company-closure${l}.mdx`),
        "utf8",
      )
      .split("\n");
    expect(lines.filter(wrongCancelPrice)).toEqual([]);
    expect(lines.filter(rightCancelPrice)).toHaveLength(1);
  });
});

describe("RPTKA guide: MERP carries no USD price", () => {
  it.each([
    "| **MERP** (Exit-Reentry Permit) | USD 100 (single) / USD 350 (multiple) | Immigration | Optional |",
    "| **MERP** (Permis de Sortie-Réentrée) | 100 USD (simple) / 350 USD (multiple) | Immigration | Facultatif |",
    "| **MERP** (разрешение на выезд) | 100 долларов США (однократный) | Иммиграция | Необязательно |",
  ])("rejects: %s", (s) => expect(merpUsdAmount(s)).toBe(true));
  it.each([
    "| **MERP** (Exit-Reentry Permit) | On request | Immigration | Optional, after KITAS |",
    "| **VITAS** (Single Entry) | USD 100 - 200 | Immigration | Before entering |",
    "| **KITAS Registration** | USD 350 - 450 | Immigration | On arrival |",
  ])("spares: %s", (s) => expect(merpUsdAmount(s)).toBe(false));
  it.each(locales)("%s shows the MERP row as on request", (l) => {
    const lines = fs
      .readFileSync(
        path.join(root, `rptka-foreign-worker-plan-guide${l}.mdx`),
        "utf8",
      )
      .split("\n");
    expect(lines.filter(merpUsdAmount)).toEqual([]);
    expect(lines.filter(merpOnRequest)).toHaveLength(1);
  });
});
