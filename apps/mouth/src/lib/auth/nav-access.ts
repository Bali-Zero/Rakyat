/**
 * Who is OFFERED which workspace rail item (UI only).
 *
 * This decides what the sidebar shows, never what a member may do: every
 * gated route is still authorised server-side, and a hidden page stays
 * reachable by its URL for whoever the backend lets in.
 */

import { isGlobalAdmin, isOwner } from "@/lib/auth/owner";
import { isWorkspaceAdminRole } from "@/lib/auth/workspace-admin";

export type NavAccess = "admin" | "accounting" | "intelligence" | "lkpm";

export interface NavViewer {
  email?: string | null;
  role?: string | null;
  /** The server's answer (GET /api/hr/me/capabilities); false while pending. */
  accountingAdmin: boolean;
}

// Intelligence Center beyond the admins (owner decision 2026-11-30).
const INTELLIGENCE_EXTRA_EMAILS: ReadonlySet<string> = new Set([
  "damar@balizero.com",
]);

// MUST stay in sync with backend `LKPM_ASSIGNEES` and `LKPM_STAFF_VIEWERS`
// (apps/backend-rag/backend/app/routers/lkpm.py), the two sets
// `_is_lkpm_staff` admits besides the CRM admins.
const LKPM_STAFF_EMAILS: ReadonlySet<string> = new Set([
  "kadek.tax@balizero.com",
  "dewaayu.tax@balizero.com",
  "angel.tax@balizero.com",
  "krisna@balizero.com",
  "dea@balizero.com",
  "candra@balizero.com",
  "ari.firda@balizero.com",
]);

function normalise(email: string | null | undefined): string {
  return email?.trim().toLowerCase() ?? "";
}

export function isWorkspaceAdmin(viewer: NavViewer): boolean {
  return isGlobalAdmin(viewer.email) || isWorkspaceAdminRole(viewer.role);
}

/** An item with no `access` is offered to every team member. */
export function canSeeNavItem(
  access: NavAccess | undefined,
  viewer: NavViewer,
): boolean {
  switch (access) {
    case undefined:
      return true;
    case "admin":
      return isWorkspaceAdmin(viewer);
    case "accounting":
      // The owner does not wait on the server's answer.
      return viewer.accountingAdmin || isOwner(viewer.email);
    case "intelligence":
      return (
        isWorkspaceAdmin(viewer) ||
        INTELLIGENCE_EXTRA_EMAILS.has(normalise(viewer.email))
      );
    case "lkpm":
      return (
        isWorkspaceAdmin(viewer) ||
        LKPM_STAFF_EMAILS.has(normalise(viewer.email))
      );
  }
}
