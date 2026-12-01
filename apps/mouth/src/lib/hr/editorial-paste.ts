/** Reads rows copied from the editorial workbook: Date, Type, Title, Proof URL. */

import type { EditorialKind } from "@/lib/api/hr/editorial";

export interface PasteRow {
  title: string;
  proof_url: string;
  kind: EditorialKind;
  published_on: string;
}

export type DateOrder = "" | "DMY" | "MDY";

export const PASTE_MAX_ROWS = 200;

// A Map, not an object: a type cell of `constructor` or `__proto__` must not find a key.
const KIND_BY_CELL = new Map<string, EditorialKind>([
  ["artikel", "article"],
  ["article", "article"],
  ["carousel", "carousel"],
]);

const HEADER_CELLS = [
  /^(tanggal|tanggal publish|tanggal publikasi|date|publish date|published on)$/i,
  /^(jenis|jenis konten|type|content type)$/i,
  /^(judul|judul ?\/ ?topik|title|title ?\/ ?topic)$/i,
  /^(link|link bukti|proof|proof url|proof link)$/i,
];

/** Returns null when the day/month order cannot be told and none was chosen. */
export function calendarDate(value: string, order: DateOrder): string | null {
  const iso = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  let year, month, day;
  if (iso) {
    [, year, month, day] = iso.map(Number);
  } else {
    const numeric = /^(\d{1,2})([/-])(\d{1,2})\2(\d{4})$/.exec(value);
    if (!numeric) throw new Error("Use a date like 25/11/2026 or 2026-11-25.");
    const first = Number(numeric[1]),
      second = Number(numeric[3]);
    year = Number(numeric[4]);
    if (
      first !== second &&
      first >= 1 &&
      second >= 1 &&
      first <= 12 &&
      second <= 12 &&
      !order
    )
      return null;
    const monthFirst = second > 12 || (first <= 12 && order === "MDY");
    month = monthFirst ? first : second;
    day = monthFirst ? second : first;
  }
  const result = [
    String(year).padStart(4, "0"),
    String(month).padStart(2, "0"),
    String(day).padStart(2, "0"),
  ].join("-");
  const check = new Date(result + "T00:00:00Z");
  if (
    (year as number) < 1 ||
    Number.isNaN(+check) ||
    check.toISOString().slice(0, 10) !== result
  )
    throw new Error("Invalid date.");
  return result;
}

/** Excel quotes cells containing a tab, line break, or double quote. */
export function clipboardRows(text: string): string[][] {
  const records: string[][] = [];
  const input = text.replace(/\r\n?/g, "\n");
  const field = /(?:"((?:[^"]|"")*)"(?=\t|\n|$)|([^\t\n]*))/y;
  let row: string[] = [];
  let offset = 0;
  while (offset <= input.length) {
    field.lastIndex = offset;
    const match = field.exec(input)!;
    row.push(
      (match[1] !== undefined ? match[1].replace(/""/g, '"') : match[2]).trim(),
    );
    offset = field.lastIndex;
    if (input[offset] !== "\t") {
      records.push(row);
      row = [];
    }
    offset += 1;
  }
  return records;
}

export function parseRows(
  text: string,
  defaultKind: EditorialKind,
  defaultDay: string,
  order: DateOrder,
) {
  const rows: PasteRow[] = [];
  const seen = new Set<string>();
  const lines = clipboardRows(text);
  const first = lines.findIndex((cells) => cells.some(Boolean));
  if (
    first >= 0 &&
    lines[first].length === 4 &&
    HEADER_CELLS.every((header, i) => header.test(lines[first][i]))
  )
    lines[first] = [];
  const content = lines.filter((cells) => cells.some(Boolean));
  const hasDates = content.some((cells) => cells.length === 4);
  const useDefaultDay = !hasDates || content.some((cells) => cells.length < 4);
  const useDefaultKind =
    !content.length || content.some((cells) => cells.length < 3);
  let ambiguousSample = "";
  for (const cells of content) {
    if (cells.length !== 4) continue;
    try {
      if (calendarDate(cells[0], "") === null) {
        ambiguousSample = cells[0];
        break;
      }
    } catch {
      // An unreadable date is reported by the row loop below.
    }
  }
  const state = {
    rows,
    hasDates,
    useDefaultDay,
    useDefaultKind,
    ambiguous: ambiguousSample !== "",
    ambiguousSample,
  };
  for (const [i, original] of lines.entries()) {
    if (!original.some(Boolean)) continue;
    const cells = [...original];
    const problem = (detail: string) => ({
      ...state,
      error: "Row " + (i + 1) + ". " + detail,
    });
    let published_on = defaultDay;
    if (cells.length === 4) {
      const rawDay = cells.shift()!;
      try {
        const date = calendarDate(rawDay, order);
        if (!date)
          return problem("Choose the date order to read " + rawDay + ".");
        published_on = date;
      } catch (e) {
        return problem((e as Error).message);
      }
    }
    if (!published_on) return problem("Fill in the publication date.");
    let kind = defaultKind;
    if (cells.length === 3) {
      const type = KIND_BY_CELL.get(cells.shift()!.toLowerCase());
      if (!type) return problem("Set the type to Article or Carousel.");
      kind = type;
    }
    const pair =
      cells.length === 1
        ? cells[0].match(/^(.+?)\s+(https?:\/\/\S+)$/i)?.slice(1)
        : cells;
    if (pair?.length !== 2 || !pair[0].trim() || pair[0].length > 2000) {
      return problem("Fill in one title and one proof link.");
    }
    const [title, proof_url] = pair;
    if (!isProofUrl(proof_url)) {
      return problem(
        "Check the proof link. Use a full URL starting with https:// or http://.",
      );
    }
    const key = JSON.stringify([published_on, kind, title, proof_url]);
    if (seen.has(key)) return problem("This row appears twice in the list.");
    seen.add(key);
    rows.push({ title, proof_url, kind, published_on });
    if (rows.length > PASTE_MAX_ROWS)
      return problem(`At most ${PASTE_MAX_ROWS} rows per save.`);
  }
  return { ...state, error: "" };
}

export function isProofUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return (
      /^https?:\/\//i.test(value) &&
      !/[\s\\]/.test(value) &&
      !url.username &&
      !url.password &&
      value.length <= 8192
    );
  } catch {
    return false;
  }
}
