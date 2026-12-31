import type { ReactNode } from "react";

// Keep the page out of the prerendered workspace payloads: a new static workspace
// route is refused by scripts/assert-roster-not-in-public-chunks.mjs.
export const dynamic = "force-dynamic";

export default function SplitsLayout({ children }: { children: ReactNode }) {
  return children;
}
