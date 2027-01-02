import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import {
  acceptResponse,
  readSessionIdentity,
} from "@/lib/auth/session-identity";

/** Every query about these requests starts like this, then says whose they are. */
export const PRIVACY_REQUESTS = ["crm", "privacy-requests"] as const;

/**
 * Ask the server as `sub`, and take nothing that came back for somebody else who signed in
 * meanwhile on the same browser (lib/auth/SESSION.md, S4).
 */
export async function askPrivacyRequests<T>(
  sub: string,
  path: string,
  options?: { method: "PATCH"; body: string },
): Promise<T> {
  // Nothing was sent yet: a 403 says so.
  if (readSessionIdentity()?.sub !== sub)
    throw new ApiError("Your session changed. Reload the page.", 403);
  const response = await api.requestWithCredential<T>(
    `/api/crm/privacy-requests${path}`,
    options,
  );
  if (
    response.sentSub !== sub ||
    !acceptResponse(response, readSessionIdentity())
  )
    throw new Error("The session changed while the server was answering.");
  return response.data;
}
