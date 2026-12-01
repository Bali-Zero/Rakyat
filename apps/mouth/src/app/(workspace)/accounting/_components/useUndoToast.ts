import { useCallback } from "react";
import { useToast } from "@/components/ui/toast";

/** How long the way back stays on screen. */
export const UNDO_TOAST_MS = 10_000;

/**
 * A toast that says what happened and carries the button that takes it back ("Payment confirmed
 * — Undo"). The button calls the endpoint the caller gives it, then the toast leaves.
 */
export function useUndoToast() {
  const { toast, dismiss } = useToast();
  return useCallback(
    (
      title: string,
      label: string,
      onUndo: () => void,
      description?: string,
    ) => {
      const id: string = toast({
        title,
        description,
        variant: "slip",
        duration: UNDO_TOAST_MS,
        action: {
          label,
          onClick: () => {
            dismiss(id);
            onUndo();
          },
        },
      });
    },
    [toast, dismiss],
  );
}
