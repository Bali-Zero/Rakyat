"use client";

import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { GoogleAnalytics } from "@next/third-parties/google";

import { isPrivateArea } from "@/lib/analytics-consent";

/**
 * Google's tag, everywhere but the client portal and Kita. Decided in the
 * browser: the root layout is prerendered and does not know the host.
 */
export function GoogleTag({ gaId }: { gaId: string }) {
  const pathname = usePathname();
  const [load, setLoad] = useState(false);

  useEffect(() => {
    const silent = isPrivateArea(window.location.hostname, pathname);
    // A tag already on the page cannot be unloaded: Google's opt-out flag
    // silences it if client-side navigation reaches one of them.
    (window as unknown as Record<string, boolean>)[`ga-disable-${gaId}`] =
      silent;
    if (!silent) setLoad(true);
  }, [gaId, pathname]);

  return load ? <GoogleAnalytics gaId={gaId} /> : null;
}
