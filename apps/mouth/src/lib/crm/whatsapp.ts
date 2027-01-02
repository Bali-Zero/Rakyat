import { api } from "@/lib/api";
import {
  acceptResponse,
  isSameIdentity,
  readSessionIdentity,
  type SessionIdentity,
} from "@/lib/auth/session-identity";

import { z } from "@/lib/zod";

const count = z.number().int().nonnegative();
const instant = z.iso.datetime({ offset: true });
const item = z.object({
  thread_id: count.positive(),
  client_id: count.positive().nullable(),
  assignee: z.string().min(1),
  questions: count.positive(),
  latest_at: instant,
  since: instant,
  staff_pending: z.boolean(),
  window_open: z.boolean(),
  draft: z.string().min(1),
  language: z.string(),
  delivery: z.string().nullable(),
  reason: z.enum([
    "human",
    "manual",
    "uncertain",
    "failed",
    "delayed",
    "unconfirmed",
  ]),
  topic: z.enum([
    "price",
    "timing",
    "quote_time",
    "visa",
    "status",
    "documents",
    "media",
    "human",
    "other",
  ]),
});
const desk = z.object({
  scope: z.enum(["mine", "all"]),
  latest_confirmed_send_at: instant.nullable(),
  delivery: z.object({
    confirmed: count,
    sent: count,
    waiting: count,
    failed: count,
  }),
  followups: z
    .array(item)
    .refine(
      (rows) => new Set(rows.map((row) => row.thread_id)).size === rows.length,
    ),
});
export type Ticket = z.infer<typeof item>;
export type Desk = z.infer<typeof desk>;

const summary = z
  .object({ pending: count, latest_at: instant.nullable() })
  .refine(({ pending, latest_at }) => (pending === 0) === (latest_at === null));

// After logout a cookie may still be valid while the server clears it.
// Accept only a reply bound to the bearer of the displayed session.
async function readBound(
  identity: SessionIdentity | null,
  suffix: "" | "?summary=true",
): Promise<unknown> {
  if (!isSameIdentity(identity, readSessionIdentity()))
    throw new Error("Staff session changed");
  const response = await api.requestWithCredential<unknown>(
    "/api/crm/notifications/whatsapp" + suffix,
    { cache: "no-store", redirectOnUnauthorized: false },
    10000,
  );
  if (!acceptResponse(response, identity))
    throw new Error("Staff session changed");
  return response.data;
}

export async function readWhatsAppDesk(
  identity: SessionIdentity,
): Promise<Desk> {
  return desk.parse(await readBound(identity, ""));
}

export async function readWhatsAppCount(
  identity: SessionIdentity | null,
): Promise<number> {
  return summary.parse(await readBound(identity, "?summary=true")).pending;
}
