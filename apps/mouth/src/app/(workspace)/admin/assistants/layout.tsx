import type { ReactNode } from "react";

// Keep the authenticated assistants control board out of public prerendered route payloads.
export const dynamic = "force-dynamic";

export default function AssistantsControlBoardLayout({
  children,
}: {
  children: ReactNode;
}) {
  return children;
}
