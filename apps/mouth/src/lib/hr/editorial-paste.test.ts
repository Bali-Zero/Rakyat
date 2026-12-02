import { describe, expect, it } from "vitest";

import { calendarDate, clipboardRows, parseRows } from "./editorial-paste";

const URL_A = "https://example.com/a";
const URL_B = "https://example.com/b";
const line = (...cells: string[]) => cells.join("\t");
const parse = (text: string, order: "" | "DMY" | "MDY" = "", day = "") =>
  parseRows(text, "article", day, order);

describe("clipboardRows", () => {
  it("splits on tabs and any newline, trimming cells", () => {
    expect(clipboardRows(" a \tb\r\nc\td\re")).toEqual([
      ["a", "b"],
      ["c", "d"],
      ["e"],
    ]);
  });

  it("keeps a quoted cell holding a tab, a newline and a doubled quote", () => {
    expect(clipboardRows('"one\ttwo\n""three"""\tz')).toEqual([
      ['one\ttwo\n"three"', "z"],
    ]);
  });

  it("keeps a stray quote as text", () => {
    expect(clipboardRows('5" rule\tz')).toEqual([['5" rule', "z"]]);
  });
});

describe("calendarDate", () => {
  it("reads ISO and unambiguous numeric dates", () => {
    expect(calendarDate("2026-11-25", "")).toBe("2026-11-25");
    expect(calendarDate("25/11/2026", "")).toBe("2026-11-25");
    expect(calendarDate("11-25-2026", "")).toBe("2026-11-25");
    expect(calendarDate("05/05/2026", "")).toBe("2026-05-05");
  });

  it("asks for the order when both readings are possible", () => {
    expect(calendarDate("05/11/2026", "")).toBeNull();
    expect(calendarDate("05/11/2026", "DMY")).toBe("2026-11-05");
    expect(calendarDate("05/11/2026", "MDY")).toBe("2026-05-11");
  });

  it("lets an unambiguous date override the chosen order", () => {
    expect(calendarDate("25/11/2026", "MDY")).toBe("2026-11-25");
    expect(calendarDate("11/25/2026", "DMY")).toBe("2026-11-25");
  });

  it.each(["31/11/2026", "2026-02-30", "13/13/2026"])("rejects %s", (value) => {
    expect(() => calendarDate(value, "DMY")).toThrow("Invalid date.");
  });

  it.each(["25 Nov 2026", "25/11-2026", "25/11/26"])(
    "rejects the format %s",
    (value) => {
      expect(() => calendarDate(value, "DMY")).toThrow("Use a date like");
    },
  );
});

describe("parseRows", () => {
  it("reads four columns and maps both spellings of each type", () => {
    const result = parse(
      [
        line("25/11/2026", "Artikel", "First", URL_A),
        line("26/11/2026", "CAROUSEL", "Second", URL_B),
        line("27/11/2026", "Article", "Third", "https://example.com/c"),
      ].join("\n"),
    );
    expect(result.error).toBe("");
    expect(result.rows.map((r) => [r.published_on, r.kind])).toEqual([
      ["2026-11-25", "article"],
      ["2026-11-26", "carousel"],
      ["2026-11-27", "article"],
    ]);
    expect(result.useDefaultDay).toBe(false);
    expect(result.useDefaultKind).toBe(false);
  });

  it.each([
    ["Tanggal publish", "Jenis", "Judul", "Link bukti"],
    ["Tanggal", "Jenis konten", "Judul / Topik", "Link"],
    ["Date", "Type", "Title", "Proof URL"],
  ])("skips the header row %s | %s", (...header) => {
    const result = parse(
      `\n${line(...header)}\n${line("2026-11-25", "Artikel", "First", URL_A)}`,
    );
    expect(result.error).toBe("");
    expect(result.rows).toHaveLength(1);
  });

  it("flags an ambiguous date and parses once the order is chosen", () => {
    const text = line("05/11/2026", "Artikel", "First", URL_A);
    const blocked = parse(text);
    expect(blocked.ambiguous).toBe(true);
    expect(blocked.ambiguousSample).toBe("05/11/2026");
    expect(blocked.error).toBe(
      "Row 1. Choose the date order to read 05/11/2026.",
    );
    expect(parse(text, "DMY").rows[0].published_on).toBe("2026-11-05");
    expect(parse(text, "MDY").rows[0].published_on).toBe("2026-05-11");
  });

  it("uses the default date and type for short rows", () => {
    const result = parseRows(
      `${line("First", URL_A)}\nSecond ${URL_B}`,
      "carousel",
      "2026-11-20",
      "",
    );
    expect(result.error).toBe("");
    expect(result.rows).toEqual([
      {
        title: "First",
        proof_url: URL_A,
        kind: "carousel",
        published_on: "2026-11-20",
      },
      {
        title: "Second",
        proof_url: URL_B,
        kind: "carousel",
        published_on: "2026-11-20",
      },
    ]);
    expect(result.useDefaultDay).toBe(true);
    expect(result.useDefaultKind).toBe(true);
  });

  it("reads three columns as type, title and link", () => {
    const result = parse(line("Carousel", "First", URL_A), "", "2026-11-20");
    expect(result.rows[0].kind).toBe("carousel");
    expect(result.useDefaultKind).toBe(false);
  });

  it.each([
    [line("First", URL_A), "Fill in the publication date."],
    [line("2026-11-20", "Video", "First", URL_A), "Set the type to"],
    [line("2026-11-20", "Artikel", "", URL_A), "one title and one proof link"],
    [
      line("2026-11-20", "Artikel", "x".repeat(2001), URL_A),
      "one title and one proof link",
    ],
    [line("2026-11-20", "Artikel", "T", "ftp://example.com/a"), "proof link"],
    [
      line("2026-11-20", "Artikel", "T", "https://u:p@example.com/a"),
      "Check the proof link",
    ],
    [line("2026-11-20", "Artikel", "T", "https://a b.com"), "proof link"],
  ])("rejects %j", (text, message) => {
    expect(parse(text).error).toContain(message);
  });

  it("rejects a repeated row and more than 200 rows", () => {
    const row = line("2026-11-20", "Artikel", "First", URL_A);
    expect(parse(`${row}\n${row}`).error).toBe(
      "Row 2. This row appears twice in the list.",
    );
    const many = (n: number) =>
      Array.from({ length: n }, (_, i) =>
        line("2026-11-20", "Artikel", `T${i}`, `${URL_A}/${i}`),
      ).join("\n");
    expect(parse(many(200)).error).toBe("");
    expect(parse(many(201)).error).toContain("At most 200 rows");
  });
});

describe("type cell", () => {
  it.each([
    "constructor",
    "__proto__",
    "toString",
    "hasOwnProperty",
    "valueOf",
  ])("rejects %s as a type", (type) => {
    const result = parse(line("2026-11-20", type, "T", URL_A));
    expect(result.error).toContain("Set the type to Article or Carousel");
  });
});
