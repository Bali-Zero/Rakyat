"use client";
import { useRef, useState, useEffect } from "react";
import { Camera, Loader2, Upload } from "lucide-react";
import { useVaultUpload } from "@/hooks/useVaultUpload";
import {
  MAX_SIZE_BYTES,
  MAX_SIZE_MB_LABEL,
  UPLOAD_ACCEPT,
} from "@/lib/vault/uploadLimits";
import {
  needsClientImageConversion,
  shrinkImage,
} from "@/lib/vault/shrinkImage";
import { DOCUMENT_TYPE_OPTIONS } from "@/lib/types/required-documents";
import { formatTemplate, usePortalCopy } from "@/lib/portal/i18n";

interface Props {
  practiceId?: number | string | null;
  initialDocumentType?: string;
  onDone?: () => void;
  /** Blocks choosing/dropping a file; `disabledReason` tells the client why. */
  disabled?: boolean;
  disabledReason?: string;
}

export function VaultUploadZone({
  practiceId,
  initialDocumentType,
  onDone,
  disabled = false,
  disabledReason,
}: Props) {
  const copy = usePortalCopy();
  const inputRef = useRef<HTMLInputElement>(null);
  const cameraInputRef = useRef<HTMLInputElement>(null);
  const optimizeRunRef = useRef(0);
  const latestDisabledRef = useRef(disabled);
  latestDisabledRef.current = disabled;
  const [dragOver, setDragOver] = useState(false);
  const [isOptimizing, setIsOptimizing] = useState(false);
  const [purpose, setPurpose] = useState("");
  // Same values staff use for Required Documents slots, so a typed upload can
  // fill its slot. "other" is the old behaviour and fills nothing.
  const [documentType, setDocumentType] = useState(
    initialDocumentType &&
      DOCUMENT_TYPE_OPTIONS.some((opt) => opt.value === initialDocumentType)
      ? initialDocumentType
      : "other",
  );
  const { state, upload, reset, retry, canRetry } = useVaultUpload();

  useEffect(() => {
    if (
      initialDocumentType &&
      DOCUMENT_TYPE_OPTIONS.some((opt) => opt.value === initialDocumentType)
    ) {
      setDocumentType(initialDocumentType);
    }
  }, [initialDocumentType]);

  useEffect(() => {
    optimizeRunRef.current += 1;
    setIsOptimizing(false);
  }, [practiceId, disabled]);

  useEffect(() => {
    return () => {
      optimizeRunRef.current += 1;
    };
  }, []);

  useEffect(() => {
    if (state.status === "done") {
      onDone?.();
      const t = setTimeout(() => {
        reset();
        setPurpose("");
        setDocumentType("other");
      }, 3000);
      return () => clearTimeout(t);
    }
  }, [state, onDone, reset]);

  const handleFiles = (files: FileList | null) => {
    if (disabled || isOptimizing || !files || files.length === 0) return;
    const file = files[0];
    const options = { practiceId, purpose, documentType };
    if (needsClientImageConversion(file, MAX_SIZE_BYTES)) {
      // A phone photo is often above the upload proxy's limit (or WebP/HEIC):
      // re-encode it in the browser first. If that fails, upload() refuses it
      // cleanly instead of the platform dropping the request.
      const run = optimizeRunRef.current + 1;
      optimizeRunRef.current = run;
      setIsOptimizing(true);
      void shrinkImage(file, MAX_SIZE_BYTES)
        .catch(() => null)
        .then((smaller) => {
          if (optimizeRunRef.current !== run || latestDisabledRef.current) return;
          setIsOptimizing(false);
          upload(smaller ?? file, options);
        });
      return;
    }
    upload(file, options);
  };

  return (
    <div className="space-y-2">
      <div>
        <label
          htmlFor="vault-upload-document-type"
          className="block text-[10px] uppercase tracking-[2px] text-[var(--bz-text-3)] mb-1"
        >
          {copy.upload.docTypeLabel}
        </label>
        <select
          id="vault-upload-document-type"
          value={documentType}
          disabled={disabled || isOptimizing}
          onChange={(e) => setDocumentType(e.target.value)}
          className="w-full rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] px-3 py-2 text-sm text-[var(--bz-text-1)] focus:border-[var(--bz-focus-ring)] focus:outline-none disabled:opacity-60"
        >
          {DOCUMENT_TYPE_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {copy.docTypes[option.value]?.label ?? option.label}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label
          htmlFor="vault-upload-purpose"
          className="block text-[10px] uppercase tracking-[2px] text-[var(--bz-text-3)] mb-1"
        >
          {copy.upload.purposeLabel}
        </label>
        <input
          id="vault-upload-purpose"
          type="text"
          value={purpose}
          maxLength={500}
          disabled={disabled || isOptimizing}
          onChange={(e) => setPurpose(e.target.value)}
          placeholder={copy.upload.purposePlaceholder}
          className="w-full rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] px-3 py-2 text-sm text-[var(--bz-text-1)] placeholder:text-[var(--bz-text-3)] focus:border-[var(--bz-focus-ring)] focus:outline-none disabled:opacity-60"
        />
      </div>
      <div
        data-testid="vault-upload-zone"
        data-drag-over={dragOver ? "true" : "false"}
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          handleFiles(e.dataTransfer.files);
        }}
        aria-disabled={disabled || undefined}
        className={`rounded-lg border-2 border-dashed p-6 text-center transition ${
          disabled ? "opacity-60" : ""
        } ${
          dragOver
            ? "border-[var(--bz-copper-text)] bg-[var(--surface-raised)]"
            : "border-[var(--bz-border-hover)]"
        }`}
      >
        <Upload
          aria-hidden
          className="w-6 h-6 mx-auto text-[var(--bz-accent-warm)] mb-2"
        />
        <p className="text-sm text-[var(--bz-text-2)] mb-3">
          {copy.upload.dragAndDrop}
        </p>
        <p
          id="vault-upload-formats"
          className="text-xs text-[var(--bz-text-3)] mb-3"
        >
          {formatTemplate(copy.upload.formatLabel, {
            limit: MAX_SIZE_MB_LABEL,
          })}
        </p>
        <div className="flex flex-col justify-center gap-2.5 sm:flex-row">
          <button
            type="button"
            disabled={disabled || isOptimizing}
            onClick={() => cameraInputRef.current?.click()}
            className="inline-flex min-h-12 items-center justify-center gap-2 rounded-lg bg-[var(--state-success)] px-4 text-sm font-semibold text-white transition-colors hover:bg-[var(--state-success)]/90 disabled:opacity-60"
          >
            <Camera className="h-4 w-4" aria-hidden="true" />
            {copy.upload.takePhoto}
          </button>
          <button
            type="button"
            disabled={disabled || isOptimizing}
            onClick={() => inputRef.current?.click()}
            className="inline-flex min-h-12 items-center justify-center rounded-lg border border-[var(--bz-copper)] px-4 text-xs font-semibold uppercase tracking-[2px] text-[var(--bz-copper-text)] transition-colors hover:bg-[var(--bz-base)] disabled:opacity-60"
          >
            {copy.upload.chooseFile}
          </button>
        </div>
        <input
          ref={cameraInputRef}
          type="file"
          accept="image/*"
          capture="environment"
          className="sr-only"
          onChange={(e) => {
            handleFiles(e.target.files);
            e.target.value = "";
          }}
          disabled={disabled || isOptimizing}
          aria-label={copy.upload.takePhotoAria}
          aria-describedby="vault-upload-formats"
        />
        <input
          ref={inputRef}
          type="file"
          accept={UPLOAD_ACCEPT}
          className="sr-only"
          onChange={(e) => {
            handleFiles(e.target.files);
            e.target.value = "";
          }}
          disabled={disabled || isOptimizing}
          aria-label={copy.upload.chooseFileAria}
          aria-describedby="vault-upload-formats"
        />
        {disabled && disabledReason && (
          <p role="status" className="text-xs text-[var(--bz-text-2)] mt-3">
            {disabledReason}
          </p>
        )}
        {isOptimizing && (
          <p
            role="status"
            className="mt-3 flex items-center justify-center gap-2 text-xs text-[var(--bz-text-2)]"
          >
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            {copy.upload.optimizingPhoto}
          </p>
        )}
        {state.status === "uploading" && (
          <p role="status" className="text-xs text-[var(--bz-text-2)] mt-3">
            {formatTemplate(copy.upload.uploading, {
              n: Math.round(state.progress),
            })}
          </p>
        )}
        {!isOptimizing && state.status === "error" && (
          <div role="alert" className="mt-3 space-y-2">
            <p className="text-xs text-[var(--state-danger)]">
              {state.message}
            </p>
            {canRetry && (
              <button
                type="button"
                onClick={retry}
                className="text-xs font-medium text-[var(--bz-copper-text)] underline underline-offset-2"
              >
                {copy.upload.retryUpload}
              </button>
            )}
          </div>
        )}
        {state.status === "done" && (
          <p role="status" className="text-xs text-[var(--state-success)] mt-3">
            {formatTemplate(copy.upload.uploadedPrefix, {
              name: state.file.name,
            })}
          </p>
        )}
      </div>
    </div>
  );
}
