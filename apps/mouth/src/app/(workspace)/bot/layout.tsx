import type { ReactNode } from "react";

// Keep the staff desk out of the public prerender manifest.
export const dynamic = "force-dynamic";

export default function BotLayout({ children }: { children: ReactNode }) {
  return children;
}
