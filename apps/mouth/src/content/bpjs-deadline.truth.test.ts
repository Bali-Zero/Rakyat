import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: the verified rules of
// apps/backend-rag/backend/data/obligations_catalog.yaml.
// bpjs_kesehatan_monthly: Perpres 82/2018 art. 39(1), paid by the 10th.
// bpjs_ketenagakerjaan_monthly: PP 44/2015 art. 21(2) and PP 46/2015 art. 19(2),
// due "paling lambat tanggal 15 bulan berikutnya". The two programmes have two
// dates, so the monthly calendar must never put both on the 10th.
const root = path.join(process.cwd(), "src/content/articles/business");
const slug = "monthly-bookkeeping-indonesia";
const locales = ["", ".id", ".it", ".fr", ".ru"];

const deductionWord =
  /potongan|deduct|trattenute|retenues|\u0443\u0434\u0435\u0440\u0436\u0430\u043d/i;
const isKetenaga = (l: string) =>
  /^- .*BPJS Ketenagakerjaan/.test(l) && !deductionWord.test(l);
const isKesehatan = (l: string) =>
  /^- .*BPJS Kesehatan/.test(l) && !deductionWord.test(l);
const isDeadline = (l: string) =>
  /^- (?:Deadline|Batas waktu|Scadenza|Date limite|\u041a\u0440\u0430\u0439\u043d\u0438\u0439 \u0441\u0440\u043e\u043a)/i.test(
    l,
  );
const dayOf = (l: string) => l.match(/(?<![\d.])(10|15)(?![\d.])/)?.[1];

/** The deadline line that closes the list a payment bullet sits in. */
const deadlineAfter = (lines: string[], i: number) => {
  for (let j = i + 1; j < lines.length && lines[j].startsWith("- "); j++) {
    if (isDeadline(lines[j])) return lines[j];
  }
  return undefined;
};

describe("BPJS payment calendar keeps two dates", () => {
  it.each([
    ["- Pay BPJS Ketenagakerjaan contributions (all programs)", true],
    ["- Bayar iuran BPJS Ketenagakerjaan (semua program)", true],
    ["- Calculate BPJS Ketenagakerjaan deductions (2% JHT + 1% JP)", false],
    ["- Hitung potongan BPJS Ketenagakerjaan (2% JHT + 1% JP)", false],
    ["- Pay BPJS Kesehatan contributions", false],
  ])("isKetenaga %s", (line, want) => expect(isKetenaga(line)).toBe(want));
  it.each([
    ["- Deadline: 10th of each month", "10"],
    ["- Batas waktu: tanggal 15 bulan berikutnya", "15"],
    ["- \u041a\u0440\u0430\u0439\u043d\u0438\u0439 \u0441\u0440\u043e\u043a: 15-\u0435 \u0447\u0438\u0441\u043b\u043e", "15"],
  ])("reads the day of %s", (line, d) => {
    expect(isDeadline(line)).toBe(true);
    expect(dayOf(line)).toBe(d);
  });
  it("does not read 2026 or 10.000 as a day", () => {
    expect(dayOf("- Deadline: 2026")).toBeUndefined();
    expect(dayOf("- Deadline: 10.000")).toBeUndefined();
  });

  it.each(locales)("%s: Kesehatan by the 10th, Ketenagakerjaan by the 15th", (l) => {
    const lines = fs
      .readFileSync(path.join(root, `${slug}${l}.mdx`), "utf8")
      .split("\n");
    const kes = lines.findIndex(isKesehatan);
    const ket = lines.findIndex(isKetenaga);
    expect(kes).toBeGreaterThan(-1);
    expect(ket).toBeGreaterThan(-1);
    expect(dayOf(deadlineAfter(lines, kes) ?? "")).toBe("10");
    expect(dayOf(deadlineAfter(lines, ket) ?? "")).toBe("15");
  });
});
