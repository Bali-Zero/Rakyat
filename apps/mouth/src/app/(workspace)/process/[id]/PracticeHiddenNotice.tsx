"use client";

import { useEffect, useRef, useState } from "react";
import { EyeOff, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Practice } from "@/lib/api/crm/crm.types";

const CONFIRM_TEXT =
  "Show this practice in the client's portal? The client will see it and its next status changes.";

interface Props {
  practice: Pick<Practice, "id" | "client_visible" | "internal_notes">;
  /** Whoever may edit the rest of the practice may also show it. */
  canEdit: boolean;
  /** The saved practice, so the page merges it the way it does after any update. */
  onShown: (updated: Practice) => void;
}

/**
 * A practice born hidden from the client portal (client_visible === false)
 * says so, shows the team's note and offers the one way to open it. Anything
 * else (true, null, absent) draws nothing.
 */
export function PracticeHiddenNotice({ practice, canEdit, onShown }: Props) {
  const hidden = practice.client_visible === false;
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const running = useRef(false);
  const shownByUs = useRef(false);

  // The notice disappears under the focus: hand it to the practice title. The
  // workspace layout has an h1 of its own, before it and invisible.
  useEffect(() => {
    if (hidden || !shownByUs.current) return;
    shownByUs.current = false;
    const title = document.querySelector<HTMLElement>("h1:not(#bz-page-title)");
    if (!title) return;
    if (!title.hasAttribute("tabindex")) title.tabIndex = -1;
    title.focus();
  }, [hidden]);

  if (!hidden) return null;

  const show = async () => {
    if (running.current) return;
    if (!window.confirm(CONFIRM_TEXT)) return;
    running.current = true;
    setBusy(true);
    setFailed(false);
    try {
      const updated = await api.crm.updatePractice(practice.id, {
        client_visible: true,
      });
      shownByUs.current = true;
      onShown(updated);
    } catch {
      setFailed(true);
    } finally {
      running.current = false;
      setBusy(false);
    }
  };

  const note = practice.internal_notes?.trim();

  return (
    <section
      aria-labelledby="practice-hidden-title"
      data-testid="practice-hidden-notice"
      className="mb-6 rounded-xl p-4"
      style={{
        border: "1px solid var(--bz-border)",
        background: "var(--bz-card)",
      }}
    >
      <div className="flex flex-col items-start gap-3 sm:flex-row">
        <div className="flex min-w-0 flex-1 items-start gap-3">
          <EyeOff
            aria-hidden="true"
            className="mt-0.5 h-4 w-4 shrink-0 text-[var(--bz-text-2)]"
          />
          <div className="min-w-0 flex-1">
            <h2
              id="practice-hidden-title"
              className="text-sm font-semibold"
              style={{ color: "var(--bz-text-1)" }}
            >
              Hidden from the client portal
            </h2>
            {note ? (
              <p className="mt-1 whitespace-pre-line text-sm text-[var(--bz-text-2)]">
                {note}
              </p>
            ) : null}
            {failed ? (
              <p
                role="alert"
                className="mt-2 text-xs text-[var(--state-danger)]"
              >
                Could not show it to the client. Try again.
              </p>
            ) : null}
          </div>
        </div>
        {canEdit ? (
          <Button onClick={show} disabled={busy}>
            {busy && (
              <Loader2
                aria-hidden="true"
                className="mr-2 h-4 w-4 animate-spin"
              />
            )}
            Show it to the client
          </Button>
        ) : null}
      </div>
    </section>
  );
}
