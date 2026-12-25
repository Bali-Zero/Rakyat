"use client";
import { useEffect, useState, type ReactNode } from "react";
import {
  FileText,
  Image as ImgIcon,
  File as FileIcon,
  Download,
  Trash2,
  Undo2,
  Info,
  X,
} from "lucide-react";
import type { VaultFile } from "@/lib/schemas/vault";
import { documentTypeLabel } from "@/components/portal/DocumentTypePicker";
import { wholeDayZone } from "@/lib/format/date";
import { fileKind, type FileKind } from "@/lib/portal/fileMessage";

/**
 * Google Drive is the reference (Subhi, 14 Dec): every document is a tile
 * with a thumbnail, and the details live in an info panel that opens beside
 * the grid (below it on a phone) instead of crowding each tile.
 */
const KIND_COLOR: Record<FileKind, string> = {
  pdf: "#d93025",
  image: "#1a73e8",
  doc: "#4285f4",
  file: "#5f6368",
};

/** Real picture thumbnails only for small images: each one is a full download. */
const PREVIEW_MAX_KB = 1536;

function previewUrl(f: VaultFile): string | null {
  if (!f.downloadable || fileKind(f.name) !== "image") return null;
  if (f.size_kb != null && f.size_kb > PREVIEW_MAX_KB) return null;
  return `/api/portal/documents/${f.id}/download`;
}

/** The stored type in plain words; unknown types keep their own name. */
function typeLabel(type: string): string {
  const label = documentTypeLabel(type);
  return label === "Document" ? type.replace(/_/g, " ") : label;
}

function Thumb({ file, className }: { file: VaultFile; className: string }) {
  const [broken, setBroken] = useState(false);
  const src = previewUrl(file);
  const kind = fileKind(file.name);
  const Icon = kind === "image" ? ImgIcon : iconFor(file.type);
  if (src && !broken) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={src}
        alt=""
        loading="lazy"
        onError={() => setBroken(true)}
        data-testid="vault-thumb-image"
        className={`${className} object-cover`}
      />
    );
  }
  return (
    <span
      aria-hidden
      data-testid="vault-thumb-icon"
      className={`${className} flex flex-col items-center justify-center gap-1 text-white`}
      style={{ background: KIND_COLOR[kind] }}
    >
      <Icon className="h-8 w-8" />
      <span className="text-[11px] font-semibold uppercase tracking-wide">
        {kind === "file" ? (file.name.split(".").pop() ?? "file") : kind}
      </span>
    </span>
  );
}

function iconFor(type: string) {
  const t = type.toLowerCase();
  if (t.includes("pdf") || t.includes("document")) return FileText;
  if (
    t.includes("image") ||
    t.includes("photo") ||
    t.includes("jpg") ||
    t.includes("png")
  )
    return ImgIcon;
  return FileIcon;
}

function formatDate(
  iso: string,
  zone: Intl.DateTimeFormatOptions = {},
): string {
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "—";
    return d.toLocaleDateString(undefined, {
      day: "numeric",
      month: "short",
      year: "numeric",
      ...zone,
    });
  } catch {
    return "—";
  }
}

interface Props {
  files: VaultFile[];
  onDownload?: (file: VaultFile) => void;
  /** FASE 5 — soft-delete a document (recoverable). */
  onDelete?: (file: VaultFile) => void | Promise<unknown>;
  /** FASE 5 — restore a just-removed document (undo). */
  onRestore?: (file: VaultFile) => void | Promise<unknown>;
  /** id currently mid-action (for disabling the row's buttons). */
  pendingId?: number | null;
}

export function VaultFileGrid({
  files,
  onDownload,
  onDelete,
  onRestore,
  pendingId,
}: Props) {
  // Track ids removed in THIS session so we can offer a transient "Undo".
  // The SWR list drops the row on revalidation; we keep a local undo card.
  const [undoable, setUndoable] = useState<Record<number, VaultFile>>({});
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const selected = files.find((f) => f.id === selectedId) ?? null;

  // A filter or a removal can take the open file out of view: close its panel.
  useEffect(() => {
    if (selectedId !== null && !files.some((f) => f.id === selectedId)) {
      setSelectedId(null);
    }
  }, [files, selectedId]);

  if (files.length === 0 && Object.keys(undoable).length === 0) {
    return (
      <p className="text-sm text-[var(--bz-text-2)] py-8 text-center">
        No files in this view.
      </p>
    );
  }

  const handleDelete = async (f: VaultFile) => {
    if (!onDelete || f.can_remove === false) return;
    if ((await onDelete(f)) === false) return;
    setUndoable((prev) => ({ ...prev, [f.id]: f }));
    if (selectedId === f.id) setSelectedId(null);
  };

  const handleRestore = async (f: VaultFile) => {
    if (onRestore && (await onRestore(f)) === false) return;
    setUndoable((prev) => {
      const next = { ...prev };
      delete next[f.id];
      return next;
    });
  };

  return (
    <div className="space-y-3">
      {Object.values(undoable).length > 0 && (
        <ul aria-label="Recently removed" className="space-y-2">
          {Object.values(undoable).map((f) => (
            <li
              key={`undo-${f.id}`}
              className="flex items-center justify-between gap-3 p-3 rounded-lg border border-[color-mix(in_srgb,var(--bz-copper-text)_30%,transparent)] bg-[var(--surface-raised)] text-xs text-[var(--bz-text-1)]"
            >
              <span className="truncate">
                Removed <strong>{f.name}</strong>. Recoverable for 30 days.
              </span>
              {onRestore && (
                <button
                  onClick={() => handleRestore(f)}
                  disabled={pendingId === f.id}
                  className="shrink-0 text-[11px] uppercase tracking-[2px] text-[var(--bz-copper-text)] hover:underline inline-flex items-center gap-1 disabled:opacity-50"
                >
                  <Undo2 aria-hidden className="w-3 h-3" /> Undo
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start">
        <ul
          aria-label="Vault files"
          className="grid flex-1 grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4"
        >
          {files.map((f) => {
            const isOpen = f.id === selectedId;
            return (
              <li
                key={f.id}
                data-testid="vault-tile"
                data-selected={isOpen || undefined}
                className={`bz-product-panel bz-product-panel--interactive flex flex-col overflow-hidden ${
                  isOpen ? "ring-2 ring-[var(--bz-accent-warm)]" : ""
                }`}
              >
                <button
                  type="button"
                  onClick={() => setSelectedId(isOpen ? null : f.id)}
                  aria-label={`Details of ${f.name}`}
                  aria-expanded={isOpen}
                  className="block w-full text-left"
                >
                  <Thumb file={f} className="h-28 w-full" />
                  <span className="block px-3 pt-2">
                    <span
                      className="block truncate text-xs font-medium text-[var(--bz-text-1)]"
                      title={f.name}
                    >
                      {f.name}
                    </span>
                    <span className="mt-0.5 block truncate text-[11px] text-[var(--bz-text-3)]">
                      {typeLabel(f.type)} · {formatDate(f.created_at)}
                    </span>
                  </span>
                </button>
                {f.purpose && (
                  <p
                    className="px-3 pt-1 text-[11px] italic text-[var(--bz-text-2)] line-clamp-1"
                    title={f.purpose}
                  >
                    “{f.purpose}”
                  </p>
                )}
                <div className="mt-auto flex items-center justify-between gap-2 px-3 pb-2 pt-2">
                  {f.downloadable && onDownload ? (
                    <button
                      onClick={() => onDownload(f)}
                      className="inline-flex items-center gap-1 text-[11px] uppercase tracking-[2px] text-[var(--bz-copper-text)] hover:underline"
                    >
                      <Download aria-hidden className="h-3 w-3" /> Download
                    </button>
                  ) : (
                    <span />
                  )}
                  {onDelete && f.can_remove !== false && (
                    <button
                      onClick={() => handleDelete(f)}
                      disabled={pendingId === f.id}
                      aria-label={`Remove ${f.name}`}
                      title="Remove"
                      className="inline-flex items-center gap-1 text-[11px] uppercase tracking-[2px] text-[var(--bz-text-2)] hover:text-[var(--state-danger)] disabled:opacity-50"
                    >
                      <Trash2 aria-hidden className="h-3 w-3" />
                    </button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
        {selected && (
          <VaultInfoPanel file={selected} onClose={() => setSelectedId(null)} />
        )}
      </div>
    </div>
  );
}

function Row({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex justify-between gap-3 py-1.5 text-xs">
      <dt className="text-[var(--bz-text-3)]">{label}</dt>
      <dd className="text-right text-[var(--bz-text-1)]">{value}</dd>
    </div>
  );
}

/** Drive's details pane: everything about one file, out of the tile. */
function VaultInfoPanel({
  file,
  onClose,
}: {
  file: VaultFile;
  onClose: () => void;
}) {
  return (
    <aside
      role="region"
      aria-label={`Details: ${file.name}`}
      data-testid="vault-info-panel"
      className="bz-product-panel w-full shrink-0 overflow-hidden lg:sticky lg:top-4 lg:w-80"
    >
      <div className="flex items-center justify-between gap-2 px-4 pt-3">
        <p className="inline-flex min-w-0 items-center gap-1.5 text-sm font-medium text-[var(--bz-text-1)]">
          <Info aria-hidden className="h-4 w-4 shrink-0" />
          <span className="truncate" title={file.name}>
            {file.name}
          </span>
        </p>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close details"
          className="shrink-0 rounded-full p-1 hover:bg-[var(--surface-raised)]"
        >
          <X aria-hidden className="h-4 w-4" />
        </button>
      </div>
      <Thumb file={file} className="mt-3 h-40 w-full" />
      <dl className="divide-y divide-[var(--bz-border)] px-4 py-2">
        <Row label="Type" value={typeLabel(file.type)} />
        {file.practice_name && (
          <Row label="Service" value={file.practice_name} />
        )}
        <Row label="Uploaded" value={formatDate(file.created_at)} />
        {file.size_kb != null && (
          <Row label="Size" value={`${file.size_kb} KB`} />
        )}
        {file.status && <Row label="Status" value={file.status} />}
        {file.expiry_date && (
          <Row
            label="Expires"
            value={formatDate(file.expiry_date, wholeDayZone(file.expiry_date))}
          />
        )}
      </dl>
      {file.purpose && (
        <div className="px-4 pb-3">
          <p className="text-[11px] uppercase tracking-[2px] text-[var(--bz-text-3)]">
            Note
          </p>
          <p className="mt-1 text-xs text-[var(--bz-text-1)]">{file.purpose}</p>
        </div>
      )}
    </aside>
  );
}
