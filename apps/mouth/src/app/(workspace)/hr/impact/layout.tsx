import type { ReactNode } from "react";

// The statement shell must remain per-request. The HR API authorizes every read and write.
export const dynamic = "force-dynamic";

export default function ImpactLayout({ children }: { children: ReactNode }) {
  return children;
}
