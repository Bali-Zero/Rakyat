import { api } from "@/lib/api";
import {
  acceptResponse,
  isSameIdentity,
  readSessionIdentity,
  type SessionIdentity,
} from "@/lib/auth/session-identity";

// After logout a cookie may still be valid while the server clears it.
// Accept only a reply bound to the bearer of the displayed session.
export async function readWhatsApp<T>(
  identity: SessionIdentity | null,
  summary = false,
): Promise<T> {
  if (!isSameIdentity(identity, readSessionIdentity()))
    throw new Error("Staff session changed");
  const response = await api.requestWithCredential<T>(
    "/api/crm/notifications/whatsapp" + (summary ? "?summary=true" : ""),
    { cache: "no-store", redirectOnUnauthorized: false },
    10000,
  );
  if (!acceptResponse(response, identity))
    throw new Error("Staff session changed");
  return response.data;
}
