"use client";

import { useEffect, useRef } from "react";
import { usePathname } from "next/navigation";
import { trackPortalPage } from "@/lib/portal-analytics";
import { readPortalUsageContext } from "@/lib/portal-usage-context";

/** Mounted only after the portal layout has resolved authentication. */
export function PortalUsageTracker() {
  const pathname = usePathname();
  const previous = useRef<string | null>(null);
  useEffect(() => {
    if (previous.current === pathname) return;
    previous.current = pathname;
    trackPortalPage(pathname, readPortalUsageContext);
  }, [pathname]);
  return null;
}
