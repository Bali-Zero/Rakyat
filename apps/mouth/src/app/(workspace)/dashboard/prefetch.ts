import type { QueryClient } from "@tanstack/react-query";
import { dashboardQueryOptions } from "@/hooks/useDashboardData";
import { intelFeedQueryOptions } from "./_lib/useIntelFeed";

/**
 * Early start for the dashboard's first-screen data.
 *
 * The workspace layout renders `children` only after the viewer's profile and
 * the INTAKE gate probe have answered, so the page's own queries used to wait
 * for auth + gate + mount (measured 2026-12-03: /api/dashboard/summary began
 * ~3.1 s into a reload, ~600 ms after the gate probe). The layout calls this as
 * soon as auth is confirmed, in PARALLEL with the gate probe; the page's
 * useQuery hooks then find the entries in flight or fresh in the cache.
 *
 * Scope is deliberately two reads: the summary and the latest-articles feed.
 * Both depend only on who is signed in. Nothing that follows the desk picker
 * (MemberDeskPicker) or needs the HR session credential is started here — those
 * stay with the components that own them.
 *
 * Nothing here widens access: the same authenticated client calls the same
 * endpoints the page would, the backend still decides what this viewer may
 * read, and nothing renders until the layout's gate has cleared.
 */

const DASHBOARD_PATH = /^\/dashboard\/?$/;

/** True only for the dashboard page itself, not anything below it. */
export function isDashboardPath(pathname: string | null | undefined): boolean {
  return pathname ? DASHBOARD_PATH.test(pathname) : false;
}

/** The identity the dashboard's query keys are scoped to (its page reads it too). */
export function dashboardIdentity(
  profile: { email?: string | null } | null | undefined,
): string {
  return profile?.email?.trim().toLowerCase() ?? "";
}

/**
 * Start the summary and intel-feed queries. Idempotent — prefetchQuery dedupes
 * against an in-flight or fresh entry, so the page's own mounts reuse these
 * requests instead of firing a second set.
 */
export function prefetchDashboard(
  queryClient: QueryClient,
  identity: string,
): void {
  if (!identity) return;
  void queryClient.prefetchQuery(dashboardQueryOptions(identity));
  void queryClient.prefetchQuery(intelFeedQueryOptions(identity));
}
