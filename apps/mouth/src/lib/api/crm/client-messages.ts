import type { ClientMessage, ClientMessages } from "./crm.types";

type Check = (value: unknown) => boolean;
type Shape<T> = { [K in keyof Required<T>]: Check };

const text: Check = (value) => typeof value === "string";
const yesOrNo: Check = (value) => typeof value === "boolean";
const number: Check = (value) => Number.isInteger(value);
const orNull =
  (check: Check): Check =>
  (value) =>
    value === null || check(value);
const oneOf =
  (...allowed: string[]): Check =>
  (value) =>
    allowed.some((one) => one === value);

const has = <T>(shape: Shape<T>, value: unknown): value is T =>
  typeof value === "object" &&
  value !== null &&
  (Object.entries(shape) as [string, Check][]).every(([field, check]) =>
    check((value as Record<string, unknown>)[field]),
  );

const MESSAGE: Shape<ClientMessage> = {
  draft_id: number,
  client_id: number,
  practice_id: orNull(number),
  client_name: text,
  to: orNull(text),
  cc: text,
  // A reason this page has no words for yet is still a reason.
  kind: orNull(text),
  facts: text,
  service: orNull(text),
  subject: text,
  body: text,
  language: text,
  lead: text,
  lead_name: text,
  mine: yesOrNo,
  state: oneOf("ready", "sending", "check"),
};

const LIST: Shape<ClientMessages> = {
  sender: text,
  mailbox: oneOf("ready", "missing", "other"),
  can_connect: yesOrNo,
  messages: (value) =>
    Array.isArray(value) && value.every((one) => has(MESSAGE, one)),
};

/** The whole answer as the server promises it. Any other is a failed reading, never half a page. */
export const isClientMessages = (value: unknown): value is ClientMessages =>
  has(LIST, value);

export const isMailboxLink = (value: unknown): value is { auth_url: string } =>
  has<{ auth_url: string }>(
    { auth_url: (url) => text(url) && (url as string).startsWith("https://") },
    value,
  );
