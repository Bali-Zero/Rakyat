import { useEffect, useRef } from "react";

/**
 * While a confirmation is open the keyboard is in it and stays in it: the page behind is covered
 * for a pointer, and this covers it for the Tab key too. When it closes, the focus goes back to
 * the control that opened it. Give the returned ref to the dialog, with tabIndex -1.
 */
export function useDialogFocus(open: boolean) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const node = box.current;
    if (!open || !node) return;
    const opener =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    node.focus();
    const keep = (e: FocusEvent) => {
      if (e.target instanceof Node && !node.contains(e.target)) node.focus();
    };
    document.addEventListener("focusin", keep);
    return () => {
      document.removeEventListener("focusin", keep);
      if (opener?.isConnected) opener.focus();
    };
  }, [open]);
  return box;
}
