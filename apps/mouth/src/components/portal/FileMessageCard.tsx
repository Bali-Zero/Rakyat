"use client";

import Link from "next/link";
import { FileText, FileImage, File as FileIcon } from "lucide-react";
import { fileKind, type FileMessage } from "@/lib/portal/fileMessage";

/**
 * A file sent from chat, drawn like a file tile in Google Drive: a coloured
 * type thumbnail, the file name, and what kind of document it is. Tapping it
 * opens the Vault, where the file itself lives.
 */
const KIND_STYLE = {
  pdf: { Icon: FileText, tag: "PDF", bg: "#d93025" },
  image: { Icon: FileImage, tag: "IMG", bg: "#1a73e8" },
  doc: { Icon: FileText, tag: "DOC", bg: "#4285f4" },
  file: { Icon: FileIcon, tag: "FILE", bg: "#5f6368" },
} as const;

export default function FileMessageCard({
  file,
  onWarm,
}: {
  file: FileMessage;
  /** True inside the client's own (warm) bubble. */
  onWarm: boolean;
}) {
  const { Icon, tag, bg } = KIND_STYLE[fileKind(file.fileName)];
  return (
    <div data-testid="chat-file-card">
      <Link
        href="/portal/vault"
        aria-label={`${file.label}: ${file.fileName}. Open in Vault`}
        className="flex min-w-[220px] max-w-xs items-center gap-3 rounded-lg border p-2 no-underline"
        style={{
          background: "var(--bz-card)",
          borderColor: "var(--bz-border)",
          color: "var(--tx-primary)",
        }}
      >
        <span
          aria-hidden="true"
          data-testid="chat-file-thumb"
          className="flex h-12 w-10 shrink-0 flex-col items-center justify-center rounded text-white"
          style={{ background: bg }}
        >
          <Icon className="h-5 w-5" />
          <span className="text-[11px] font-semibold leading-none">{tag}</span>
        </span>
        <span className="min-w-0">
          <span
            className="block truncate text-sm font-medium"
            data-testid="chat-file-name"
          >
            {file.fileName}
          </span>
          <span
            className="block text-xs"
            style={{ color: "var(--tx-secondary)" }}
            data-testid="chat-file-type"
          >
            {file.label} · Saved in Vault
          </span>
        </span>
      </Link>
      {file.note && (
        <p
          className="mt-1 text-sm whitespace-pre-wrap break-words"
          style={{ color: onWarm ? "var(--bz-on-warm)" : "var(--tx-primary)" }}
        >
          {file.note}
        </p>
      )}
    </div>
  );
}
