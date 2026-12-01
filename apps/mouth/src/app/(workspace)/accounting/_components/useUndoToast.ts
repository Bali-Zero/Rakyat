import { useCallback } from "react";
import { useToast } from "@/components/ui/toast";

/** How long the way back stays on screen. */
export const UNDO_TOAST_MS = 10_000;

export const FINISH_FIRST_NOTE =
  "Finish the open dialog first, then press the button again.";

/**
 * A toast that says what happened and carries the button that takes it back ("Payment confirmed
 * — Undo"). The button runs the caller's undo once: a second press while it is running does
 * nothing. When the screen cannot take it now (the undo answers `false`, e.g. another dialog
 * holds the write lock) nothing is consumed: the toast stays, a short note says why, and the
 * button works again as soon as the screen is free.
 */
export function useUndoToast() {
  const { toast, dismiss, warning } = useToast();
  return useCallback(
    (
      title: string,
      label: string,
      onUndo: () => unknown,
      description?: string,
    ) => {
      let running = false;
      const id: string = toast({
        title,
        description,
        variant: "slip",
        duration: UNDO_TOAST_MS,
        action: {
          label,
          onClick: () => {
            if (running) return;
            running = true;
            void (async () => {
              try {
                const result = await onUndo();
                if (result === false) {
                  running = false;
                  warning(FINISH_FIRST_NOTE);
                  return;
                }
                dismiss(id);
              } catch {
                running = false;
              }
            })();
          },
        },
      });
    },
    [toast, dismiss, warning],
  );
}
