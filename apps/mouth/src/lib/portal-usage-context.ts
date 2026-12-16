import { api } from "@/lib/api";
import type { PortalUsageContext } from "@/lib/portal-analytics";

/** Who is looking at the portal right now, for the portal usage events. */
export function readPortalUsageContext(): PortalUsageContext {
  return {
    role: api.getUserProfile?.()?.role,
    impersonating: api.getPortalImpersonation?.() !== null,
  };
}
