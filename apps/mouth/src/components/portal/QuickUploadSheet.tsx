"use client";

import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { Camera, CheckCircle2, FolderOpen, Loader2, X } from "lucide-react";
import { useVaultUpload } from "@/hooks/useVaultUpload";
import {
  needsClientImageConversion,
  shrinkImage,
} from "@/lib/vault/shrinkImage";
import {
  MAX_SIZE_BYTES,
  MAX_SIZE_MB_LABEL,
  UPLOAD_ACCEPT,
} from "@/lib/vault/uploadLimits";
import { cn } from "@/lib/utils";
import { formatTemplate, usePortalCopy } from "@/lib/portal/i18n";

const FOCUS =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]";

export interface QuickUploadSheetProps {
  open: boolean;
  practiceId: number | string;
  documentType: string;
  documentLabel: string;
  onClose: () => void;
  onUploaded?: () => void;
}

export function QuickUploadSheet({
  open,
  practiceId,
  documentType,
  documentLabel,
  onClose,
  onUploaded,
}: QuickUploadSheetProps) {
  const titleId = useId();
  const copy = usePortalCopy();
  const queryClient = useQueryClient();
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const cameraInputRef = useRef<HTMLInputElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const optimizeRunRef = useRef(0);
  const handledDoneFileRef = useRef<string | null>(null);
  const [isOptimizing, setIsOptimizing] = useState(false);
  const { state, upload, reset, retry, canRetry } = useVaultUpload();

  const isBusy =
    isOptimizing || state.status === "validating" || state.status === "uploading";

  const handleClose = useCallback(() => {
    if (isBusy) return;
    optimizeRunRef.current += 1;
    setIsOptimizing(false);
    handledDoneFileRef.current = null;
    reset();
    onClose();
  }, [isBusy, onClose, reset]);

  useEffect(() => {
    return () => {
      optimizeRunRef.current += 1;
    };
  }, []);

  useEffect(() => {
    if (!open) {
      optimizeRunRef.current += 1;
      setIsOptimizing(false);
      handledDoneFileRef.current = null;
      reset();
    }
  }, [open, reset]);

  const handleCloseRef = useRef(handleClose);
  handleCloseRef.current = handleClose;
  const wasBusyRef = useRef(false);

  useEffect(() => {
    if (!open) {
      wasBusyRef.current = false;
      return;
    }
    previousFocusRef.current = document.activeElement as HTMLElement | null;
    closeBtnRef.current?.focus();
    return () => {
      previousFocusRef.current?.focus?.();
      previousFocusRef.current = null;
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    if (isBusy) {
      wasBusyRef.current = true;
      dialogRef.current?.focus();
      return;
    }
    if (wasBusyRef.current) {
      wasBusyRef.current = false;
      const root = dialogRef.current;
      const firstFocusable = root?.querySelector<HTMLElement>(
        'a[href]:not([aria-disabled="true"]), button:not([disabled]), input:not([disabled]):not(.sr-only), [tabindex]:not([tabindex="-1"])',
      );
      (firstFocusable ?? closeBtnRef.current)?.focus();
    }
  }, [open, isBusy]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        handleCloseRef.current();
        return;
      }
      if (e.key !== "Tab") return;
      const root = dialogRef.current;
      if (!root) return;
      const focusables = Array.from(
        root.querySelectorAll<HTMLElement>(
          'a[href]:not([aria-disabled="true"]), button:not([disabled]), input:not([disabled]):not(.sr-only), [tabindex]:not([tabindex="-1"])',
        ),
      );
      if (focusables.length === 0) {
        e.preventDefault();
        root.focus();
        return;
      }
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      const active = document.activeElement as HTMLElement | null;
      if (
        e.shiftKey &&
        (active === first || active === root || !root.contains(active))
      ) {
        e.preventDefault();
        last.focus();
      } else if (
        !e.shiftKey &&
        (active === last || active === root || !root.contains(active))
      ) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  useEffect(() => {
    if (state.status !== "done") {
      handledDoneFileRef.current = null;
      return;
    }
    const doneKey = `${state.file.id ?? ""}:${state.file.name}`;
    if (handledDoneFileRef.current === doneKey) return;
    handledDoneFileRef.current = doneKey;
    void queryClient.invalidateQueries({ queryKey: ["portal", "dashboard"] });
    void queryClient.invalidateQueries({ queryKey: ["portal", "matters"] });
    void queryClient.invalidateQueries({ queryKey: ["portal", "documents"] });
    void queryClient.invalidateQueries({ queryKey: ["portal", "timeline"] });
    onUploaded?.();
  }, [state, queryClient, onUploaded]);

  const handleFiles = (files: FileList | null) => {
    if (!files || files.length === 0 || isBusy) return;
    const file = files[0];
    const options = { practiceId, documentType };
    if (needsClientImageConversion(file, MAX_SIZE_BYTES)) {
      const run = optimizeRunRef.current + 1;
      optimizeRunRef.current = run;
      setIsOptimizing(true);
      void shrinkImage(file, MAX_SIZE_BYTES)
        .catch(() => null)
        .then((smaller) => {
          if (optimizeRunRef.current !== run) return;
          setIsOptimizing(false);
          upload(smaller ?? file, options);
        });
      return;
    }
    upload(file, options);
  };

  if (!open || typeof document === "undefined") return null;

  const vaultHref = `/portal/vault?practice=${encodeURIComponent(String(practiceId))}&type=${encodeURIComponent(documentType)}`;

  return createPortal(
    <div
      className="bz-product-my fixed inset-0 z-[75] flex items-end justify-center sm:items-center sm:p-4"
      role="presentation"
    >
      <div
        className="absolute inset-0 bg-black/50 backdrop-blur-[2px]"
        aria-hidden="true"
        onClick={handleClose}
      />
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="relative z-10 max-h-[90dvh] w-full max-w-md overflow-y-auto rounded-t-2xl border border-[var(--bz-border)] bg-[var(--bz-card)] p-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] shadow-2xl outline-none sm:rounded-2xl sm:p-6"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[var(--tx-secondary)]">
              {copy.upload.dialogEyebrow}
            </p>
            <h2
              id={titleId}
              className="mt-1 text-lg font-semibold leading-snug text-[var(--tx-pure)]"
            >
              {documentLabel}
            </h2>
            <p className="mt-1 text-xs text-[var(--tx-secondary)]">
              {formatTemplate(copy.upload.formatLabel, {
                limit: MAX_SIZE_MB_LABEL,
              })}
            </p>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            onClick={handleClose}
            disabled={isBusy}
            aria-label={copy.upload.closeAria}
            className={cn(
              "inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-lg border border-[var(--bz-border)] text-[var(--tx-secondary)] transition-colors hover:bg-[var(--bz-base)] hover:text-[var(--tx-pure)] disabled:opacity-50",
              FOCUS,
            )}
          >
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        <div className="mt-5 space-y-3">
          {state.status !== "done" && (
            <>
              <button
                type="button"
                disabled={isBusy}
                onClick={() => cameraInputRef.current?.click()}
                className={cn(
                  "flex min-h-12 w-full items-center justify-center gap-2 rounded-lg bg-[var(--state-success)] px-4 text-sm font-semibold text-white transition-colors hover:bg-[var(--state-success)]/90 disabled:opacity-60",
                  FOCUS,
                )}
              >
                <Camera className="h-5 w-5" aria-hidden="true" />
                {copy.upload.takePhoto}
              </button>
              <button
                type="button"
                disabled={isBusy}
                onClick={() => fileInputRef.current?.click()}
                className={cn(
                  "flex min-h-12 w-full items-center justify-center gap-2 rounded-lg border border-[var(--bz-border-hover)] bg-[var(--bz-surface)] px-4 text-sm font-semibold text-[var(--tx-primary)] transition-colors hover:bg-[var(--bz-base)] disabled:opacity-60",
                  FOCUS,
                )}
              >
                <FolderOpen className="h-5 w-5" aria-hidden="true" />
                {copy.upload.chooseFileOrPdf}
              </button>
            </>
          )}

          <input
            ref={cameraInputRef}
            type="file"
            accept="image/*"
            capture="environment"
            tabIndex={-1}
            className="sr-only"
            aria-label={copy.upload.takePhoto}
            disabled={isBusy}
            onChange={(e) => {
              handleFiles(e.target.files);
              e.target.value = "";
            }}
          />
          <input
            ref={fileInputRef}
            type="file"
            accept={UPLOAD_ACCEPT}
            tabIndex={-1}
            className="sr-only"
            aria-label={copy.upload.chooseFileOrPdf}
            disabled={isBusy}
            onChange={(e) => {
              handleFiles(e.target.files);
              e.target.value = "";
            }}
          />

          {isOptimizing && (
            <p
              role="status"
              className="flex items-center justify-center gap-2 rounded-lg border border-[var(--bz-border)] bg-[var(--bz-base)] px-3 py-2.5 text-sm text-[var(--tx-primary)]"
            >
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              {copy.upload.optimizingPhoto}
            </p>
          )}

          {!isOptimizing && state.status === "validating" && (
            <p
              role="status"
              className="flex items-center justify-center gap-2 rounded-lg border border-[var(--bz-border)] bg-[var(--bz-base)] px-3 py-2.5 text-sm text-[var(--tx-primary)]"
            >
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              {copy.upload.preparingFile}
            </p>
          )}

          {state.status === "uploading" && (
            <div
              role="status"
              className="space-y-1.5 rounded-lg border border-[var(--bz-border)] bg-[var(--bz-base)] px-3 py-2.5"
            >
              <p className="text-sm font-medium text-[var(--tx-primary)]">
                {formatTemplate(copy.upload.uploading, {
                  n: Math.round(state.progress),
                })}
              </p>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--bz-border)]">
                <div
                  className="h-full rounded-full bg-[var(--state-info)] transition-all"
                  style={{ width: `${Math.min(100, Math.max(0, state.progress))}%` }}
                />
              </div>
            </div>
          )}

          {!isOptimizing && state.status === "error" && (
            <div
              role="alert"
              className="space-y-2 rounded-lg border border-[var(--bz-border)] bg-[var(--bz-base)] px-3 py-2.5 text-sm text-[var(--state-danger)]"
            >
              <p>{state.message}</p>
              {canRetry && (
                <button
                  type="button"
                  onClick={retry}
                  className={cn(
                    "min-h-11 font-semibold text-[var(--bz-copper-text)] underline underline-offset-2",
                    FOCUS,
                  )}
                >
                  {copy.upload.retryUpload}
                </button>
              )}
            </div>
          )}

          {state.status === "done" && (
            <div className="space-y-3">
              <p
                role="status"
                className="flex items-center gap-2 rounded-lg border border-[var(--state-success)] bg-[var(--bz-base)] px-3 py-3 text-sm font-semibold text-[var(--state-success)]"
              >
                <CheckCircle2 className="h-5 w-5 shrink-0" aria-hidden="true" />
                <span>
                  {formatTemplate(copy.upload.receivedPrefix, {
                    name: state.file.name,
                  })}
                </span>
              </p>
              <button
                type="button"
                onClick={handleClose}
                className={cn(
                  "flex min-h-12 w-full items-center justify-center rounded-lg bg-[var(--state-success)] px-4 text-sm font-semibold text-white",
                  FOCUS,
                )}
              >
                {copy.upload.done}
              </button>
            </div>
          )}
        </div>

        <div className="mt-5 border-t border-[var(--bz-border)] pt-3 text-center">
          <Link
            href={vaultHref}
            prefetch={false}
            aria-disabled={isBusy || undefined}
            tabIndex={isBusy ? -1 : undefined}
            onClick={(e) => {
              if (isBusy) {
                e.preventDefault();
                return;
              }
              handleClose();
            }}
            className={cn(
              "inline-flex min-h-11 items-center text-xs font-semibold text-[var(--bz-copper-text)] hover:underline",
              isBusy && "pointer-events-none opacity-50",
              FOCUS,
            )}
          >
            {copy.upload.openFullVault}
          </Link>
        </div>
      </div>
    </div>,
    document.body,
  );
}
