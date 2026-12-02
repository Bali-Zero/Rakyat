import { useCallback } from "react";
import { useToast } from "@/components/ui/toast";

/** How long the way back stays on screen. */
export const UNDO_TOAST_MS = 10_000;

type Live = { valid: boolean; dismiss: () => void };
const live = new Set<Live>();

/**
 * Every undo toast goes away, and its button stops working, as soon as a new accounting write
 * starts or a transfer is opened for classification: a way back that is offered must be the one for the last thing done.
 * The persistent way back stays on Done today and on Justified.
 */
export function dismissUndoToasts(): void {
  for (const entry of live) {
    entry.valid = false;
    entry.dismiss();
  }
  live.clear();
}

/**
 * A toast that says what happened and carries the button that takes it back ("Payment confirmed
 * — Undo"). The button works at most once; while a write is pending the caller's undo answers
 * `false` and nothing happens (the button can be pressed again).
 */
export function useUndoToast() {
  const { toast, dismiss } = useToast();
  return useCallback(
    (
      title: string,
      label: string,
      onUndo: () => unknown,
      description?: string,
    ) => {
      let running = false;
      let id = "";
      const entry: Live = { valid: true, dismiss: () => dismiss(id) };
      id = toast({
        title,
        description,
        variant: "slip",
        duration: UNDO_TOAST_MS,
        action: {
          label,
          onClick: () => {
            if (running || !entry.valid) return;
            running = true;
            void (async () => {
              try {
                const result = await onUndo();
                if (result === false) {
                  running = false;
                  return;
                }
                live.delete(entry);
                dismiss(id);
              } catch {
                running = false;
              }
            })();
          },
        },
      });
      live.add(entry);
    },
    [toast, dismiss],
  );
}
