"use client";

import { useCallback, useRef, useState } from "react";
import { dismissUndoToasts } from "./useUndoToast";

/** All accounting writes share this guard, including clicks in the same React batch. */
export function useWriteLock() {
  const pending = useRef(false);
  const [locked, setLocked] = useState(false);
  const isFree = useCallback(() => !pending.current, []);
  const runWrite = useCallback(async (write: () => Promise<unknown>) => {
    if (pending.current) return false;
    pending.current = true;
    try {
      setLocked(true);
      dismissUndoToasts();
      await write();
      return true;
    } finally {
      pending.current = false;
      setLocked(false);
    }
  }, []);
  return { locked, isFree, runWrite };
}
