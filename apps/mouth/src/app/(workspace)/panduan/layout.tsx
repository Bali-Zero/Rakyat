import type { ReactNode } from "react";

// Rendered per request: no file of this page is ever served without a session.
// The build guard (scripts/lib/prerendered-workspace-baseline.mjs) fails on any
// NEW prerendered (workspace) route; the guide is static content but must stay
// behind the session gate like every workspace page.
export const dynamic = "force-dynamic";

export default function PanduanLayout({ children }: { children: ReactNode }) {
  return children;
}
