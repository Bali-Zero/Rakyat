import { routeTitles } from "@/types/navigation";

/**
 * "Ask the team" from the portal header: Messages opens with the page the
 * client was on, as a draft they can edit or delete. Nothing is sent on its
 * own. `about` is a closed section key read back through routeTitles, so a
 * hand-typed query string can never put arbitrary text in the composer.
 */

const NO_CONTEXT = new Set(["messages", "chat"]);

function titleFor(section: string): string | null {
  if (section === "overview") return routeTitles["/portal"] ?? null;
  if (NO_CONTEXT.has(section)) return null;
  return routeTitles[`/portal/${section}`] ?? null;
}

function sectionFor(pathname: string | null): string | null {
  if (!pathname) return null;
  if (pathname === "/portal" || pathname === "/portal/") return "overview";
  const parts = pathname.split("/");
  return parts[1] === "portal" && parts[2] ? parts[2] : null;
}

/** Where the header help icon leads; null on Messages itself. */
export function askTeamHref(pathname: string | null): string | null {
  const section = sectionFor(pathname);
  if (section && NO_CONTEXT.has(section)) return null;
  if (!section || !titleFor(section)) return "/portal/messages";
  return `/portal/messages?about=${section}`;
}

/** The composer draft for `?about=<section>`; empty when unknown. */
export function askTeamDraft(about: string | null): string {
  if (!about) return "";
  const title = titleFor(about);
  return title ? `About the ${title} page: ` : "";
}
