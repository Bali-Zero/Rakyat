import { useEffect, useState } from "react";
import { accountingApi } from "@/lib/api/workspace/accounting.api";

/** The reason used when classifying a transfer or moving it from Ignored to the agent. */
export const setAsideReason = (label: string): string => `Client of ${label}`;

/** The label of the set-aside place, loaded once; null while loading, when none is set or on failure. */
export function useSetAsideLabel(): string | null {
  const [label, setLabel] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    void (async () => {
      let value: unknown = null;
      try {
        value = await accountingApi.getSetAsideLabel();
      } catch {
        value = null;
      }
      if (live)
        setLabel(typeof value === "string" && value !== "" ? value : null);
    })();
    return () => {
      live = false;
    };
  }, []);
  return label;
}
