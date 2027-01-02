"use client";
import { useEffect, useMemo, useState } from "react";
import { VaultSidebar } from "./VaultSidebar";
import { VaultFileGrid } from "./VaultFileGrid";
import { VaultSearchBar } from "./VaultSearchBar";
import { VaultUploadZone } from "./VaultUploadZone";
import { VaultErrorBoundary } from "./VaultErrorBoundary";
import { VaultPracticePicker } from "./VaultPracticePicker";
import { useVaultFiles } from "@/hooks/useVaultFiles";
import { useVaultDocumentActions } from "@/hooks/useVaultDocumentActions";
import { usePortalMatters } from "@/hooks/usePortal";
import { useQueryClient } from "@tanstack/react-query";
import { usePortalLoadTimeout } from "@/components/portal/PortalLoadTimeout";
import {
  activeMatters,
  resolveUploadPractice,
  uploadNeedsPractice,
  type UploadPracticeChoice,
} from "@/lib/vault/uploadPractice";
import { DOCUMENT_TYPE_OPTIONS } from "@/lib/types/required-documents";
import type { VaultFile } from "@/lib/schemas/vault";

export function VaultLayout() {
  const { data, error, isLoading, mutate } = useVaultFiles();
  const {
    remove,
    restore,
    pendingId,
    error: actionError,
  } = useVaultDocumentActions(() => mutate());
  const [practiceFilter, setPracticeFilter] = useState<string | null>(null);
  const [typeFilter, setTypeFilter] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const matters = usePortalMatters();
  const [uploadChoice, setUploadChoice] =
    useState<UploadPracticeChoice>(undefined);
  const [initialDocumentType, setInitialDocumentType] = useState<
    string | undefined
  >(undefined);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const practiceParam = params.get("practice")?.trim();
    if (practiceParam && /^\d+$/.test(practiceParam)) {
      setUploadChoice(practiceParam);
    }
    const typeParam = params.get("type")?.trim();
    if (
      typeParam &&
      DOCUMENT_TYPE_OPTIONS.some((option) => option.value === typeParam)
    ) {
      setInitialDocumentType(typeParam);
    }
  }, []);

  const active = useMemo(
    () => activeMatters(matters.data?.matters ?? []),
    [matters.data],
  );
  const uploadPracticeId = resolveUploadPractice(active, uploadChoice);

  // The cases list used to show "Loading…" for as long as the request hung,
  // with no way out. After 3s it now admits the failure and offers Retry.
  // Upload stays blocked meanwhile: without the list we can't tell whether
  // the client must pick a case first.
  const queryClient = useQueryClient();
  const mattersTimeout = usePortalLoadTimeout(matters.isLoading);
  const mattersStuck = matters.isLoading && mattersTimeout.timedOut;
  const retryStuckMatters = () => {
    mattersTimeout.retry();
    // A plain refetch() joins the request that hung; reset starts a new one.
    void queryClient.resetQueries({
      queryKey: ["portal", "matters"],
      exact: true,
    });
  };
  const noActiveCases =
    !matters.isLoading && !matters.isError && active.length === 0;

  const uploadBlockedReason = mattersStuck
    ? "We couldn't load your cases yet. Press Retry above."
    : matters.isLoading
      ? "Loading your cases…"
      : uploadNeedsPractice(active, uploadPracticeId)
        ? "Choose a practice above before uploading."
        : undefined;

  const files = data ?? [];
  const filtered = useMemo(() => {
    const ql = q.toLowerCase();
    return files.filter((f) => {
      if (practiceFilter && String(f.practice_id) !== practiceFilter)
        return false;
      if (typeFilter && f.type !== typeFilter) return false;
      if (ql) {
        const hay = [f.name, f.type, f.practice_name ?? ""]
          .join(" ")
          .toLowerCase();
        if (!hay.includes(ql)) return false;
      }
      return true;
    });
  }, [files, practiceFilter, typeFilter, q]);

  const handleDownload = (file: VaultFile) => {
    // Keep the storage provider opaque: the same-origin endpoint proxies the
    // authenticated document and returns a browser download response.
    window.open(
      `/api/portal/documents/${file.id}/download`,
      "_blank",
      "noopener",
    );
  };

  return (
    <VaultErrorBoundary>
      <div className="space-y-4">
        <div className="flex flex-col md:flex-row gap-3 md:items-center">
          <div className="flex-1">
            <VaultSearchBar value={q} onChange={setQ} />
          </div>
        </div>
        {matters.isLoading && !mattersStuck && (
          <p role="status" className="text-xs text-[var(--bz-text-2)]">
            Loading your cases…
          </p>
        )}
        {mattersStuck && (
          <div role="alert" className="text-xs text-[var(--bz-text-2)]">
            We couldn&apos;t load your cases. Check your connection and try
            again.{" "}
            <button
              type="button"
              onClick={retryStuckMatters}
              className="font-medium text-[var(--bz-copper-text)] underline underline-offset-2"
            >
              Retry
            </button>
          </div>
        )}
        {noActiveCases && (
          <p className="text-xs text-[var(--bz-text-2)]">
            You have no active cases yet.
          </p>
        )}
        {matters.isError && !matters.isLoading && (
          <div role="alert" className="text-xs text-[var(--bz-text-2)]">
            We couldn&apos;t load your cases, so this file will be uploaded
            without one.{" "}
            <button
              type="button"
              onClick={() => matters.refetch()}
              className="font-medium text-[var(--bz-copper-text)] underline underline-offset-2"
            >
              Retry
            </button>
          </div>
        )}
        {active.length > 0 && (
          <VaultPracticePicker
            matters={active}
            value={uploadPracticeId}
            onChange={setUploadChoice}
          />
        )}
        <VaultUploadZone
          practiceId={uploadPracticeId}
          initialDocumentType={initialDocumentType}
          disabled={uploadBlockedReason !== undefined}
          disabledReason={uploadBlockedReason}
          onDone={() => mutate()}
        />
        <div className="grid grid-cols-1 md:grid-cols-[220px_1fr] gap-4">
          <VaultSidebar
            files={files}
            practiceFilter={practiceFilter}
            typeFilter={typeFilter}
            onPracticeChange={setPracticeFilter}
            onTypeChange={setTypeFilter}
          />
          <div>
            {isLoading && (
              <p className="text-sm text-[var(--bz-text-2)] py-8 text-center">
                Loading your files…
              </p>
            )}
            {error && !isLoading && (
              <div
                role="alert"
                className="bz-product-panel rounded-lg p-4 text-sm"
              >
                <p className="mb-2 text-[var(--bz-text-1)]">
                  Unable to load vault.
                </p>
                <button
                  onClick={() => mutate()}
                  className="text-xs uppercase tracking-[2px] text-[var(--bz-copper-text)] hover:underline"
                >
                  Retry
                </button>
              </div>
            )}
            {actionError && (
              <p
                role="alert"
                className="text-xs text-[var(--state-danger)] mb-2"
              >
                {actionError}
              </p>
            )}
            {data && (
              <VaultFileGrid
                files={filtered}
                onDownload={handleDownload}
                onDelete={(f) => remove(f.id)}
                onRestore={(f) => restore(f.id)}
                pendingId={pendingId}
              />
            )}
          </div>
        </div>
      </div>
    </VaultErrorBoundary>
  );
}
