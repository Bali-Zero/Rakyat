import type { Renewal, Renewals } from "./crm.types";

type Check = (value: unknown) => boolean;
type Shape<T> = { [K in keyof Required<T>]: Check };

const text: Check = (value) => typeof value === "string";
const number: Check = (value) => Number.isInteger(value);
const day: Check = (value) => {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return false;
  }
  const [year, month, date] = value.split("-").map(Number);
  const parsed = new Date(Date.UTC(year, month - 1, date));
  return (
    parsed.getUTCFullYear() === year &&
    parsed.getUTCMonth() === month - 1 &&
    parsed.getUTCDate() === date
  );
};
const orNull =
  (check: Check): Check =>
  (value) =>
    value === null || check(value);
const orMissing =
  (check: Check): Check =>
  (value) =>
    value === undefined || check(value);

const has = <T>(shape: Shape<T>, value: unknown): value is T =>
  typeof value === "object" &&
  value !== null &&
  (Object.entries(shape) as [string, Check][]).every(([field, check]) =>
    check((value as Record<string, unknown>)[field]),
  );

const ACTIONS: readonly unknown[] = [
  "contact",
  "follow_case",
  "confirm",
  "file_stamp",
  "check_document",
  "find_date",
] satisfies Renewal["action"][];

const ROW: Shape<Renewal> = {
  client_id: number,
  client_name: text,
  relative_id: orNull(number),
  relative_name: orNull(text),
  owner: orNull(text),
  owner_name: orNull(text),
  action: (value) => ACTIONS.includes(value),
  date: orNull(day),
  days_left: orNull(number),
  old_date: orNull(day),
  permit: orNull(text),
  document_id: orNull(number),
  case: orNull((value) =>
    has<NonNullable<Renewal["case"]>>(
      { id: number, status: text, name: text },
      value,
    ),
  ),
  suggested_date: orNull(day),
  document_name: orMissing(orNull(text)),
  document_url: orMissing(orNull(text)),
  message: orNull((value) =>
    has<NonNullable<Renewal["message"]>>({ subject: text, body: text }, value),
  ),
};

/** A row also carries what its action is drawn from. */
const isRow = (value: unknown): value is Renewal => {
  if (!has(ROW, value)) return false;
  const dated = value.date !== null && value.days_left !== null;
  if (value.action === "contact") return dated && value.message !== null;
  if (value.action === "follow_case") return dated && value.case !== null;
  if (value.action === "file_stamp")
    return value.date === null && value.days_left === null && value.message === null;
  return value.action !== "confirm" || dated;
};

const LIST: Shape<Renewals> = {
  today: day,
  window_days: number,
  rows: (value) => Array.isArray(value) && value.every(isRow),
};

/** The whole answer as the server promises it. Any other is a failed reading, never half a list. */
export const isRenewals = (value: unknown): value is Renewals =>
  has(LIST, value);
