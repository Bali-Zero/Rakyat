"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Info } from "lucide-react";
import { toast } from "sonner";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  createEditorialEntriesBulk,
  editorialErrorInfo,
  editorialErrorMessage,
  listEditorialCandidates,
  type EditorialCandidate,
  type EditorialEntryCreate,
  type EditorialKind,
  type EditorialOrigin,
} from "@/lib/api/hr/editorial";
import {
  editorialDate,
  EDITORIAL_FIRST_DAY,
  KIND_LABEL,
  ORIGIN_LABEL,
} from "@/lib/hr/editorial-format";
import {
  parseRows,
  PASTE_MAX_ROWS,
  type DateOrder,
} from "@/lib/hr/editorial-paste";
import { bonusDayLabel } from "@/lib/hr/bonus-run-format";
import { BTN_PRIMARY, BTN_SECONDARY, FIELD, ProofLink } from "./entry-ui";

export type DrawerTab = "paste" | "import";

interface Props {
  initialTab: DrawerTab;
  today: string;
  onClose: () => void;
  onSaved: (publishedOn: string) => void;
}

const INPUT = "rounded-xl border px-3 py-2 text-sm";

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function summary(rows: { kind: EditorialKind; published_on: string }[]) {
  const articles = rows.filter((r) => r.kind === "article").length;
  const months = new Set(rows.map((r) => r.published_on.slice(0, 7))).size;
  return `${plural(articles, "Article")} · ${plural(rows.length - articles, "Carousel")} across ${plural(months, "month")} ready`;
}

export function BulkPasteDrawer({
  initialTab,
  today,
  onClose,
  onSaved,
}: Props) {
  const [tab, setTab] = useState<DrawerTab>(initialTab);
  const [day, setDay] = useState(today);
  const [kind, setKind] = useState<EditorialKind>("article");
  const [order, setOrder] = useState<DateOrder>("");
  const [text, setText] = useState("");
  const [candidates, setCandidates] = useState<EditorialCandidate[] | null>(
    null,
  );
  const [candidatesError, setCandidatesError] = useState("");
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [saving, setSaving] = useState(false);
  const [failure, setFailure] = useState<{
    message: string;
    rows: number[];
  } | null>(null);
  const sending = useRef(false);
  // An unchanged row keeps its id across retries: the server treats a repeat as a no-op.
  const ids = useRef(new Map<string, string>());

  const parsed = parseRows(text, kind, day, order);
  const outOfRange = parsed.rows.find(
    (r) => r.published_on < EDITORIAL_FIRST_DAY || r.published_on > today,
  );
  const pasteError =
    parsed.error ||
    (outOfRange
      ? `${bonusDayLabel(outOfRange.published_on)} is outside the accepted dates: 1 Nov 2026 up to today.`
      : "");
  const picked = (candidates ?? []).filter((c) =>
    selected.has(c.canonical_proof_url),
  );
  const ready = tab === "paste" ? (pasteError ? [] : parsed.rows) : picked;
  const tooMany = ready.length > PASTE_MAX_ROWS;

  const loadCandidates = useCallback(async () => {
    setCandidatesError("");
    try {
      const data = await listEditorialCandidates();
      setCandidates(data.items);
    } catch (err) {
      setCandidatesError(
        editorialErrorMessage(err, "Could not load published pieces."),
      );
    }
  }, []);

  useEffect(() => {
    void loadCandidates();
  }, [loadCandidates]);

  const idFor = (key: string) => {
    let id = ids.current.get(key);
    if (!id) {
      id = crypto.randomUUID();
      ids.current.set(key, id);
    }
    return id;
  };

  const save = async () => {
    if (sending.current || !ready.length || tooMany) return;
    const entries: EditorialEntryCreate[] = ready.map((row) => {
      const origin: EditorialOrigin =
        "origin" in row ? (row as EditorialCandidate).origin : "excel_bulk";
      const fields = {
        published_on: row.published_on,
        kind: row.kind,
        title: row.title,
        proof_url: row.proof_url,
        origin,
      };
      return { id: idFor(JSON.stringify(fields)), ...fields };
    });
    sending.current = true;
    setSaving(true);
    setFailure(null);
    try {
      await createEditorialEntriesBulk(entries);
      const months = new Set(entries.map((e) => e.published_on.slice(0, 7)));
      toast.success(
        `Saved ${entries.length === 1 ? "1 entry" : `${entries.length} entries`} across ${plural(months.size, "month")}`,
      );
      onSaved(entries[0].published_on);
    } catch (err) {
      const { code, rows } = editorialErrorInfo(err);
      const message = editorialErrorMessage(err, "The save was not confirmed.");
      const named = rows.length
        ? ` Affected: ${rows.map((i) => `row ${i + 1}`).join(", ")} of the list being saved.`
        : "";
      setFailure({
        message: code
          ? `${message}${named} Nothing was saved.`
          : `${message} Press save again to retry, or close and check the list.`,
        rows,
      });
      if (tab === "import" && code === "duplicate_url") void loadCandidates();
    } finally {
      sending.current = false;
      setSaving(false);
    }
  };

  const switchTab = (next: DrawerTab) => {
    setTab(next);
    setFailure(null);
  };

  const tabButton = (value: DrawerTab, label: string) => (
    <button
      type="button"
      role="tab"
      aria-selected={tab === value}
      disabled={saving}
      onClick={() => switchTab(value)}
      className={`border-b-2 pb-2 text-left text-sm font-semibold ${
        tab === value
          ? "border-[var(--bz-accent)] text-[var(--bz-text-1)]"
          : "border-transparent text-[var(--bz-text-2)]"
      }`}
    >
      {label}
    </button>
  );

  const rowStyle = (index: number): React.CSSProperties => ({
    borderColor: "var(--bz-border)",
    background: failure?.rows.includes(index)
      ? "color-mix(in srgb, var(--state-danger) 12%, transparent)"
      : undefined,
  });

  return (
    <Dialog open onOpenChange={(open) => !open && !saving && onClose()}>
      <DialogContent
        className="max-h-[90vh] max-w-3xl overflow-y-auto rounded-3xl"
        style={{
          background: "var(--bz-card)",
          borderColor: "var(--bz-border)",
          color: "var(--bz-text-1)",
        }}
      >
        <DialogHeader>
          <DialogTitle>
            {tab === "paste" ? "Paste from Excel" : "Import News Room / WR2"}
          </DialogTitle>
          <DialogDescription style={{ color: "var(--bz-text-2)" }}>
            {tab === "paste"
              ? "Copy columns B–E (Date, Type, Title, Proof URL). Headers allowed."
              : "Recently published pieces nobody has claimed yet. Select only the ones you made."}
          </DialogDescription>
        </DialogHeader>

        <div
          role="tablist"
          className="flex gap-6 border-b border-[var(--bz-border)]"
        >
          {tabButton("paste", "Paste from Excel")}
          {tabButton(
            "import",
            `Auto-Import News Room / WR2${candidates ? ` (${candidates.length} ready)` : ""}`,
          )}
        </div>

        {tab === "paste" ? (
          <div className="min-w-0 space-y-3">
            <textarea
              aria-label="Rows copied from Excel"
              rows={5}
              wrap="off"
              disabled={saving}
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                setFailure(null);
              }}
              placeholder={"Date\tType\tTitle\tProof URL"}
              className={`${INPUT} w-full font-mono`}
              style={FIELD}
            />
            {parsed.ambiguous && (
              <div
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border px-3 py-2 text-sm"
                style={{
                  borderColor: "var(--state-warning)",
                  background:
                    "color-mix(in srgb, var(--state-warning) 12%, transparent)",
                }}
              >
                <span className="flex items-center gap-2">
                  <Info size={16} aria-hidden="true" />
                  Ambiguous date detected ({parsed.ambiguousSample}) — select
                  the Excel date order:
                </span>
                <select
                  aria-label="Excel date order"
                  value={order}
                  disabled={saving}
                  onChange={(e) => setOrder(e.target.value as DateOrder)}
                  className={INPUT}
                  style={FIELD}
                >
                  <option value="">Choose as shown in Excel</option>
                  <option value="DMY">Day / Month / Year (DMY)</option>
                  <option value="MDY">Month / Day / Year (MDY)</option>
                </select>
              </div>
            )}
            {text.trim() && (parsed.useDefaultDay || parsed.useDefaultKind) && (
              <div className="flex flex-wrap gap-3">
                {parsed.useDefaultDay && (
                  <label className="grid gap-1 text-xs font-medium">
                    Date for rows without a date column
                    <input
                      type="date"
                      min={EDITORIAL_FIRST_DAY}
                      max={today}
                      value={day}
                      disabled={saving}
                      onChange={(e) => setDay(e.target.value)}
                      className={INPUT}
                      style={FIELD}
                    />
                  </label>
                )}
                {parsed.useDefaultKind && (
                  <label className="grid gap-1 text-xs font-medium">
                    Type for rows without a type column
                    <select
                      value={kind}
                      disabled={saving}
                      onChange={(e) => setKind(e.target.value as EditorialKind)}
                      className={INPUT}
                      style={FIELD}
                    >
                      <option value="article">{KIND_LABEL.article}</option>
                      <option value="carousel">{KIND_LABEL.carousel}</option>
                    </select>
                  </label>
                )}
              </div>
            )}
            {text.trim() && pasteError && (
              <p role="status" className="text-sm text-[var(--state-danger)]">
                {pasteError}
              </p>
            )}
            {parsed.rows.length > 0 && !parsed.error && (
              <div className="max-h-56 overflow-auto">
                <table aria-label="Preview" className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs uppercase text-[var(--bz-text-2)]">
                      {["Date", "Type", "Title", "Proof"].map((h) => (
                        <th key={h} scope="col" className="p-2">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {parsed.rows.map((row, index) => (
                      <tr
                        key={index}
                        className="border-t"
                        style={rowStyle(index)}
                      >
                        <td className="whitespace-nowrap p-2">
                          {bonusDayLabel(row.published_on)}
                        </td>
                        <td className="p-2">{KIND_LABEL[row.kind]}</td>
                        <td className="break-words p-2">{row.title}</td>
                        <td className="p-2">
                          <ProofLink href={row.proof_url} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : (
          <div className="min-w-0">
            {candidatesError ? (
              <div role="alert" className="space-y-2 text-sm">
                <p className="text-[var(--state-danger)]">{candidatesError}</p>
                <button
                  type="button"
                  className={BTN_SECONDARY}
                  onClick={() => void loadCandidates()}
                >
                  Try again
                </button>
              </div>
            ) : !candidates ? (
              <p className="text-sm text-[var(--bz-text-2)]">Loading…</p>
            ) : candidates.length === 0 ? (
              <p className="text-sm text-[var(--bz-text-2)]">
                Nothing new to import.
              </p>
            ) : (
              <ul className="max-h-72 overflow-auto">
                {candidates.map((c) => (
                  <li
                    key={c.canonical_proof_url}
                    className="flex items-start gap-3 border-t border-[var(--bz-border)] p-2 text-sm"
                  >
                    <label className="flex min-w-0 flex-1 items-start gap-3">
                      <input
                        type="checkbox"
                        className="mt-1"
                        disabled={saving}
                        checked={selected.has(c.canonical_proof_url)}
                        onChange={(e) => {
                          const next = new Set(selected);
                          if (e.target.checked) next.add(c.canonical_proof_url);
                          else next.delete(c.canonical_proof_url);
                          setSelected(next);
                          setFailure(null);
                        }}
                      />
                      <span className="min-w-0">
                        <span className="block break-words font-medium">
                          {c.title}
                        </span>
                        <span className="text-xs text-[var(--bz-text-2)]">
                          {KIND_LABEL[c.kind]} · {ORIGIN_LABEL[c.origin]} ·{" "}
                          {editorialDate(c.published_on)}
                        </span>
                      </span>
                    </label>
                    <ProofLink href={c.proof_url} />
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {failure && (
          <p role="alert" className="text-sm text-[var(--state-danger)]">
            {failure.message}
          </p>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--bz-border)] pt-3">
          <p className="text-sm text-[var(--state-success)]">
            {tooMany
              ? `At most ${PASTE_MAX_ROWS} rows per save.`
              : ready.length
                ? summary(ready)
                : ""}
          </p>
          <div className="ml-auto flex gap-2">
            <button
              type="button"
              disabled={saving}
              onClick={onClose}
              className={BTN_SECONDARY}
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={saving || !ready.length || tooMany}
              onClick={() => void save()}
              className={BTN_PRIMARY}
            >
              {saving ? "Saving…" : `Save All (${ready.length})`}
            </button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
