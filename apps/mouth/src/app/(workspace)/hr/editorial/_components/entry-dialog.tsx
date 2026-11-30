"use client";

import React, { useRef, useState } from "react";
import { toast } from "sonner";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  createEditorialEntry,
  editorialErrorInfo,
  editorialErrorMessage,
  updateEditorialEntry,
  type EditorialEntry,
  type EditorialKind,
} from "@/lib/api/hr/editorial";
import { EDITORIAL_FIRST_DAY, KIND_LABEL } from "@/lib/hr/editorial-format";
import { isProofUrl } from "@/lib/hr/editorial-paste";
import { BTN_PRIMARY, BTN_SECONDARY, FIELD } from "./entry-ui";

interface Props {
  /** The pending entry being edited; null adds a new one. */
  entry: EditorialEntry | null;
  today: string;
  onClose: () => void;
  onSaved: (publishedOn: string) => void;
  /** The server holds a newer state than the one this dialog was opened on. */
  onStale: () => void;
}

const INPUT = "w-full rounded-xl border px-3 py-2 text-sm";

export function EntryDialog({
  entry,
  today,
  onClose,
  onSaved,
  onStale,
}: Props) {
  const [publishedOn, setPublishedOn] = useState(entry?.published_on ?? today);
  const [kind, setKind] = useState<EditorialKind>(entry?.kind ?? "article");
  const [title, setTitle] = useState(entry?.title ?? "");
  const [proofUrl, setProofUrl] = useState(entry?.proof_url ?? "");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const sending = useRef(false);
  // The same payload keeps its id, so retrying an unconfirmed save cannot add it twice.
  const attempt = useRef<{ key: string; id: string } | null>(null);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (sending.current) return;
    const payload = {
      published_on: publishedOn,
      kind,
      title: title.trim(),
      proof_url: proofUrl.trim(),
    };
    if (
      !payload.published_on ||
      payload.published_on < EDITORIAL_FIRST_DAY ||
      payload.published_on > today
    ) {
      setError("Choose a publication date from 1 November 2026 up to today.");
      return;
    }
    if (!payload.title) {
      setError("Fill in the title.");
      return;
    }
    if (!isProofUrl(payload.proof_url)) {
      setError(
        "Check the proof link. Use a full URL starting with https:// or http://.",
      );
      return;
    }
    sending.current = true;
    setSaving(true);
    setError("");
    try {
      if (entry) {
        await updateEditorialEntry(entry.id, {
          ...payload,
          version: entry.version,
        });
        toast.success("Entry updated");
      } else {
        const key = JSON.stringify(payload);
        if (attempt.current?.key !== key) {
          attempt.current = { key, id: crypto.randomUUID() };
        }
        await createEditorialEntry({
          id: attempt.current.id,
          ...payload,
          origin: "manual",
        });
        toast.success("Entry added — waiting for review");
      }
      onSaved(payload.published_on);
    } catch (err) {
      const message = editorialErrorMessage(
        err,
        "The save was not confirmed. Try again.",
      );
      const { code } = editorialErrorInfo(err);
      if (code === "version_conflict" || code === "already_reviewed") {
        toast.error(message);
        onStale();
        return;
      }
      setError(message);
    } finally {
      sending.current = false;
      setSaving(false);
    }
  };

  return (
    <Dialog open onOpenChange={(open) => !open && !saving && onClose()}>
      <DialogContent
        className="max-h-[90vh] max-w-md overflow-y-auto rounded-3xl"
        style={{
          background: "var(--bz-card)",
          borderColor: "var(--bz-border)",
          color: "var(--bz-text-1)",
        }}
      >
        <DialogHeader>
          <DialogTitle>{entry ? "Edit entry" : "Add entry"}</DialogTitle>
          <DialogDescription style={{ color: "var(--bz-text-2)" }}>
            One published article or carousel. It stays pending until an HR
            admin reviews it.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-3.5" noValidate>
          <div className="grid grid-cols-2 gap-3">
            <label className="grid gap-1 text-xs font-medium">
              Publication date
              <input
                type="date"
                min={EDITORIAL_FIRST_DAY}
                max={today}
                value={publishedOn}
                onChange={(e) => setPublishedOn(e.target.value)}
                className={INPUT}
                style={FIELD}
              />
            </label>
            <label className="grid gap-1 text-xs font-medium">
              Type
              <select
                value={kind}
                onChange={(e) => setKind(e.target.value as EditorialKind)}
                className={INPUT}
                style={FIELD}
              >
                <option value="article">{KIND_LABEL.article}</option>
                <option value="carousel">{KIND_LABEL.carousel}</option>
              </select>
            </label>
          </div>
          <label className="grid gap-1 text-xs font-medium">
            Title
            <input
              type="text"
              maxLength={2000}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className={INPUT}
              style={FIELD}
            />
          </label>
          <label className="grid gap-1 text-xs font-medium">
            Proof URL
            <input
              type="url"
              inputMode="url"
              placeholder="https://"
              value={proofUrl}
              onChange={(e) => setProofUrl(e.target.value)}
              className={INPUT}
              style={FIELD}
            />
          </label>
          {error && (
            <p role="alert" className="text-sm text-[var(--state-danger)]">
              {error}
            </p>
          )}
          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              disabled={saving}
              onClick={onClose}
              className={BTN_SECONDARY}
            >
              Cancel
            </button>
            <button type="submit" disabled={saving} className={BTN_PRIMARY}>
              {saving ? "Saving…" : entry ? "Save changes" : "Add entry"}
            </button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
