"use client";
import { useEffect } from "react";
import { attachToServerSession } from "@balizero/core/auth";

type FunnelSlug = "visa" | "kbli" | "tax" | "property" | "home";

export function SessionInit({ funnel }: { funnel: FunnelSlug }) {
  useEffect(() => {
    // The bridge must read the landing source before it mints the cookie.
    void attachToServerSession({ funnel }).catch(() => undefined);
  }, [funnel]);
  return null;
}
