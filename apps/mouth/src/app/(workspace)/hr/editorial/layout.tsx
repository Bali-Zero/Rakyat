import type { ReactNode } from "react";

// A prerendered workspace payload is a file served without a session: keep it per-request.
export const dynamic = "force-dynamic";

export default function EditorialLayout({ children }: { children: ReactNode }) {
  return children;
}
