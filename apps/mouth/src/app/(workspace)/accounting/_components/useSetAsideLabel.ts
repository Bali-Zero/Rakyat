import { useEffect, useState } from "react";
import { accountingApi } from "@/lib/api/workspace/accounting.api";

/** The reason a set-aside form opens with, and the one-tap move from Ignored uses: editable in the form. */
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
