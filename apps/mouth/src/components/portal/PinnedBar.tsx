"use client";

/**
 * PinnedBar — WhatsApp-style "📌 Pinned" strip at the top of the chat.
 * Tap cycles through pins and jumps to each; × unpins the one shown.
 */

import { useState } from "react";
import { Pin, X } from "lucide-react";
import type { PinnedRef } from "@/lib/portal/pinnedMessages";

interface Props {
  pins: PinnedRef[];
  onJump: (id: string) => void;
  onUnpin: (id: string) => void;
}

export default function PinnedBar({ pins, onJump, onUnpin }: Props) {
  const [i, setI] = useState(0);
  if (!pins.length) return null;
  const idx = i % pins.length;
  const pin = pins[idx];

  return (
    <div
      data-testid="chat-pinned-bar"
      className="mt-3 flex items-center gap-2 rounded-lg border px-3 py-2 text-sm"
      style={{ borderColor: "var(--bz-border)", background: "var(--bz-card)" }}
    >
      <Pin className="w-4 h-4 shrink-0" style={{ color: "var(--bz-copper)" }} />
      <button
        type="button"
        data-testid="chat-pinned-jump"
        className="min-w-0 flex-1 text-left"
        onClick={() => {
          onJump(pin.id);
          setI(idx + 1);
        }}
      >
        <span className="block text-xs" style={{ color: "var(--tx-secondary)" }}>
          Pinned message{pins.length > 1 ? ` ${idx + 1}/${pins.length}` : ""}
        </span>
        <span className="block truncate">{pin.preview}</span>
      </button>
      <button
        type="button"
        aria-label="Unpin message"
        data-testid="chat-pinned-unpin"
        onClick={() => onUnpin(pin.id)}
      >
        <X className="w-4 h-4" />
      </button>
    </div>
  );
}
