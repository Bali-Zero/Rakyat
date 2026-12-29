import type { ReactNode } from "react";

// Rendered per request: no file of this page is ever served without a session.
export const dynamic = "force-dynamic";

export default function ClientMessagesLayout({
  children,
}: {
  children: ReactNode;
}) {
  return children;
}
