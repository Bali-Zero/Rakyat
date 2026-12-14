import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: the verified rules pph21_payment and pph23_26_payment of
// apps/backend-rag/backend/data/obligations_catalog.yaml (PMK 81/2024): PPh 21/26
// and PPh 23/26 are paid by the 15th of the following month, the SPT Masa is
// filed by the 20th. The pre-PMK 81/2024 "10th" must not come back.
const slug = "monthly-bookkeeping-indonesia";
const root = path.join(process.cwd(), "src/content/articles/business");
const locales = ["", ".id", ".it"];
// A checklist bullet or a table row for PPh 21 or PPh 23/26 whose payment day is 10.
const wrongBullet =
  /^- PPh (?:21|23\/26):[^\n]*?(?:by 10th|tanggal 10\b|entro il 10\b)/im;
const wrongRow = /^\|\s*PPh (?:21|23\/26)\s*\|\s*(?:10th|Tanggal 10|10)\s*\|/im;
const rightBullet =
  /^- PPh (?:21|23\/26):[^\n]*?(?:by 15th|tanggal 15\b|entro il 15\b)/gim;
const rightRow =
  /^\|\s*PPh (?:21|23\/26)\s*\|\s*(?:15th|Tanggal 15|15)\s*\|/gim;

describe("PPh 21 and PPh 23/26 payment deadline is the 15th", () => {
  it.each([
    "- PPh 21: Pay employee income tax by 10th, file by 20th",
    "- PPh 23/26: Versa la ritenuta entro il 10, dichiara entro il 20",
    "- PPh 21: Bayar pajak karyawan paling lambat tanggal 10, lapor paling lambat tanggal 20",
  ])("rejects the 10th bullet: %s", (s) =>
    expect(wrongBullet.test(s)).toBe(true),
  );
  it.each([
    "- PPh 21: Pay employee income tax by 15th, file by 20th",
    "- PPh 25: Pay corporate installment by 10th, file by 20th",
    "- BPJS: Pay by 10th",
    "- PPh 23/26: Versa la ritenuta entro il 15, dichiara entro il 20",
  ])("spares: %s", (s) => expect(wrongBullet.test(s)).toBe(false));
  it.each([
    "| PPh 21         | 10th                   | 20th |",
    "| PPh 23/26      | Tanggal 10             | Tanggal 20 |",
  ])("rejects the 10th row: %s", (s) => expect(wrongRow.test(s)).toBe(true));
  it.each([
    "| PPh 21         | 15th                   | 20th |",
    "| PPh 25         | 10                     | 20 |",
  ])("spares row: %s", (s) => expect(wrongRow.test(s)).toBe(false));

  it.each(locales)("%s names the 15th and never the 10th", (locale) => {
    const raw = fs.readFileSync(
      path.join(root, `${slug}${locale}.mdx`),
      "utf8",
    );
    expect(raw).not.toMatch(wrongBullet);
    expect(raw).not.toMatch(wrongRow);
    expect(raw.match(rightBullet)?.length ?? 0).toBe(2);
    expect(raw.match(rightRow)?.length ?? 0).toBe(2);
  });
});
