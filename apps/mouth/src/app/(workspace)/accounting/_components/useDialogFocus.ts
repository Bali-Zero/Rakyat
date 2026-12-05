import { useEffect, useRef } from "react";

const MODAL = '[aria-modal="true"]';
const STOPS =
  'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])';

/**
 * While a confirmation is open the keyboard is in it and stays in it. Give the returned ref to
 * the dialog, with tabIndex -1.
 *
 * - Tab and Shift+Tab go round the dialog's own controls; with none to stop on, they stay on it.
 * - The focus that lands on the page the dialog covers (the `main` that holds it) comes back.
 * - The focus that lands anywhere else is not this guard's: the shell around the page (top bar,
 *   sidebar) and a surface opened above the dialog (the assistant, the command palette, a
 *   guide). Taking it back would send that surface's keys to this dialog's buttons. A modal
 *   that holds this dialog is not above it: what it holds is the page behind.
 * - The focus on nothing comes back at the next key or click, when the control that held it is
 *   gone: switched off or taken away under the focus, it leaves the focus on the document's
 *   body and the browser says nothing to the page (a surface above that closes does that).
 *   Not when she left a control that is still there, as with Tab past the last control of a
 *   surface above: that focus is hers, and taking it would bring that surface's keys here.
 * - When the dialog closes, the focus goes back to the control that opened it.
 *
 * Before switching the dialog's own controls off, put the focus on the dialog (the ref's node).
 *
 * One guard at a time: a second focus trap over the same page (another `focusin` listener that
 * pulls the focus to itself) and this one would hand the focus to each other without end.
 */
export function useDialogFocus(open: boolean) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const node = box.current;
    if (!open || !node) return;
    const opener =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const page: Element = node.closest("main") ?? document.body;
    node.focus();
    let last: Element = node;
    const keep = (e: FocusEvent) => {
      const to = e.target;
      if (!(to instanceof Element)) return;
      last = to;
      if (node.contains(to)) return;
      const above = to.closest(MODAL);
      if (!page.contains(to) || (above && !above.contains(node))) return;
      node.focus();
    };
    const round = (e: KeyboardEvent) => {
      if (e.key !== "Tab") return;
      const stops = Array.from(node.querySelectorAll<HTMLElement>(STOPS));
      const first = stops[0];
      const last = stops[stops.length - 1];
      const at = document.activeElement;
      if (first && at !== node && at !== (e.shiftKey ? first : last)) return;
      e.preventDefault();
      ((e.shiftKey ? last : first) ?? node).focus();
    };
    const home = (e: Event) => {
      const at = document.activeElement;
      if (at && at !== document.body) return;
      if (last.isConnected && !last.matches(":disabled") && !node.contains(last)) return;
      node.focus();
      if (e.type === "keydown") round(e as KeyboardEvent);
    };
    const NOWHERE = ["keydown", "keyup", "click"];
    document.addEventListener("focusin", keep);
    node.addEventListener("keydown", round);
    for (const type of NOWHERE) document.addEventListener(type, home);
    return () => {
      document.removeEventListener("focusin", keep);
      node.removeEventListener("keydown", round);
      for (const type of NOWHERE) document.removeEventListener(type, home);
      if (opener?.isConnected) opener.focus();
    };
  }, [open]);
  return box;
}
