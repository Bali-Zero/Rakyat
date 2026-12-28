"use client";

import React, { useState, useRef, useCallback, useEffect } from "react";
import { FileText, Loader2, Upload, Download, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { toast } from "sonner";
import { logger } from "@/lib/logger";
import { api } from "@/lib/api";
import { fileToBase64 } from "@/lib/utils";
import {
  BASE64_UPLOAD_MAX_BYTES,
  BASE64_UPLOAD_MAX_LABEL,
} from "@/lib/upload/base64UploadLimit";
import { useOcrPolling } from "@/hooks/useOcrPolling";
import type {
  ClientProfile,
  ClientDocument,
  PassportOcrResult,
} from "@/lib/api/crm/crm.types";
import {
  getDriveProxyUrl,
  getPassportValidityColor,
  pickCurrentPassport,
  countVoidPassports,
  downloadHrefFor,
  getDocumentOpenUrl,
} from "./utils";
import { dateValidity } from "./documentValidity";
import { resolveCardDay } from "./witaClock";
import { RemovedSignpost } from "./RemovedSignpost";
import { CardFrame, ExpiryText, Fact, Facts, NOT_RECORDED } from "./cardKit";

export function PassportCard({
  client,
  documents,
  formatDate,
  onRefresh,
  clientId,
  onOpenRemoved,
  day: dayProp,
}: {
  client: ClientProfile["client"];
  documents: ClientDocument[];
  formatDate: (d: string) => string;
  onRefresh: () => Promise<void>;
  clientId: number;
  /** Opens the Documents "Removed or rejected" group. */
  onOpenRemoved?: () => void;
  /** The card's day (`YYYY-MM-DD`, the payload's `as_of`). */
  day?: string;
}) {
  const day = resolveCardDay(dayProp);
  const [isExtracting, setIsExtracting] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [ocrError, setOcrError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Poll OCR status after upload/extract
  const { ocrPolling, pollOcrStatus } = useOcrPolling({
    clientId,
    onDone: onRefresh,
  });

  // Passports whose reading stopped because the reader was unavailable. The
  // queue worker wakes every 30 s and tries again after a minute, so this
  // waits longer than the poll after an upload.
  const rereadable = documents.some((doc) => doc.passport_reread);
  const [isRequeuing, setIsRequeuing] = useState(false);
  const { ocrPolling: isRereading, pollOcrStatus: pollReread } = useOcrPolling({
    clientId,
    onDone: onRefresh,
    intervalMs: 5000,
    maxAttempts: 36,
  });
  const handleReread = async () => {
    setIsRequeuing(true);
    try {
      const { queued } = await api.crm.rereadPassports(clientId);
      if (queued > 0) {
        toast.success("Passport is back in the reading queue");
        pollReread();
      } else {
        toast.warning("The passport was not queued", {
          description:
            "Only an active client's passport can be read. Check the client's status, then try again.",
        });
        await onRefresh();
      }
    } catch (err) {
      toast.error("Could not queue the passport", {
        description: (err as Error).message,
      });
    } finally {
      setIsRequeuing(false);
    }
  };

  // The client's own current passport — see pickCurrentPassport.
  const passportDoc = pickCurrentPassport(documents);

  // Get passport validity color and alert level
  const passportValidity = getPassportValidityColor(
    client.passport_expiry,
    day,
  );
  const expiry = dateValidity(client.passport_expiry, day, "passport");
  const voidPassports = countVoidPassports(documents);
  // The scan is only ever FETCHED on demand (Download, Extract) — the card
  // never renders it, so opening the Overview loads no document bytes.
  const passportImageUrl =
    passportDoc?.google_drive_file_url ?? passportDoc?.file_url;
  const passportIsPdf =
    passportDoc?.file_name?.toLowerCase().endsWith(".pdf") ||
    passportImageUrl?.toLowerCase().includes(".pdf") ||
    passportDoc?.file_name?.toLowerCase().includes(".pdf");

  const expiryDays = expiry.daysLeft;

  // Where Download goes. Portal uploads carry `file_id` + `file_url` and never
  // `google_drive_file_url`, so the Documents tab's rule comes first; the
  // card's own URL rule (proxy for Drive, https as itself) is the fallback.
  const passportDownloadUrl = passportDoc
    ? (getDocumentOpenUrl(passportDoc) ??
      downloadHrefFor(passportDoc.google_drive_file_url))
    : null;

  // What Extract fetches: the same proxy URL (`file_id` first, so portal
  // uploads work), or the Drive proxy of `google_drive_file_url`. A bare
  // external URL is not fetched cross-origin. Extract and Delete show only
  // when the row has a file behind it.
  const passportScanUrl = passportDoc
    ? (getDocumentOpenUrl(passportDoc) ??
      (passportDoc.google_drive_file_url
        ? getDriveProxyUrl(passportDoc.google_drive_file_url, "full")
        : null))
    : null;

  const handleDownload = (e: React.MouseEvent) => {
    e.preventDefault();
    const downloadUrl = passportDownloadUrl;
    if (downloadUrl) {
      const link = document.createElement("a");
      link.href = downloadUrl;
      link.download = `passport_${client.full_name?.replace(/\s+/g, "_") || "document"}.pdf`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    }
  };

  const isExtractingRef = useRef(false);

  // The MRZ scan answers at once; the birthplace is a slower, read-only second
  // call whose value is only a proposal until a human saves it.
  const [isReadingBirthplace, setIsReadingBirthplace] = useState(false);
  const [birthplaceProposal, setBirthplaceProposal] = useState<string | null>(
    null,
  );
  const [isSavingBirthplace, setIsSavingBirthplace] = useState(false);
  const mountedRef = useRef(true);
  const birthplaceRunRef = useRef(0);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const readBirthplace = useCallback(
    async (run: number, imageBase64: string, mimeType: string) => {
      setIsReadingBirthplace(true);
      try {
        const res = await api.crm.extractPassportBirthplace(
          imageBase64,
          mimeType,
        );
        if (
          mountedRef.current &&
          run === birthplaceRunRef.current &&
          res.success &&
          res.birthplace
        ) {
          setBirthplaceProposal(res.birthplace);
        }
      } catch (err) {
        logger.warn("Passport birthplace read failed", {
          metadata: { error: String(err) },
        });
      } finally {
        if (mountedRef.current && run === birthplaceRunRef.current) {
          setIsReadingBirthplace(false);
        }
      }
    },
    [],
  );

  const dropBirthplace = () => {
    birthplaceRunRef.current += 1;
    setBirthplaceProposal(null);
    setIsReadingBirthplace(false);
  };

  const handleSaveBirthplace = async () => {
    if (!birthplaceProposal || isSavingBirthplace) return;
    setIsSavingBirthplace(true);
    try {
      const user = await api.getProfile();
      await api.crm.updateClient(
        client.id,
        { birthplace: birthplaceProposal },
        user.email,
      );
      toast.success("Birthplace saved");
      if (mountedRef.current) setBirthplaceProposal(null);
      await onRefresh();
    } catch {
      toast.error("Could not save the birthplace");
    } finally {
      if (mountedRef.current) setIsSavingBirthplace(false);
    }
  };

  const blobToBase64 = async (blob: Blob): Promise<string> =>
    new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = reader.result as string;
        resolve(result.split(",")[1] ?? result);
      };
      reader.onerror = reject;
      reader.readAsDataURL(blob);
    });

  // A passport name far from the record's: nothing was saved, the user decides.
  // Held in memory only for the life of the dialog; never persisted, never logged.
  const [nameConflict, setNameConflict] = useState<{
    imageBase64: string;
    mimeType: string;
    recordName: string;
    passportName: string;
    passportNumber: string | null;
    dateOfBirth: string | null;
    passportExpiry: string | null;
    birthplaceRun: number;
  } | null>(null);
  const [isConfirmingName, setIsConfirmingName] = useState(false);
  const clearNameConflict = () => {
    setNameConflict(null);
    setIsConfirmingName(false);
  };

  // What follows a saved reading: birthplace proposal, details toast, refresh.
  const finishSavedExtraction = useCallback(
    async (
      response: PassportOcrResult,
      birthplaceRun: number,
      imageBase64: string,
      mimeType: string,
    ) => {
      if (response.birthplace_pending && !client.birthplace) {
        if (mountedRef.current) {
          void readBirthplace(birthplaceRun, imageBase64, mimeType);
        }
      }
      const details = [];
      if (response.passport_number)
        details.push(`Passport: ${response.passport_number}`);
      if (response.passport_expiry)
        details.push(`Expiry: ${response.passport_expiry}`);
      if (response.gender) details.push(`Gender: ${response.gender}`);
      if (response.birthplace)
        details.push(`Birthplace: ${response.birthplace}`);
      if (response.name_match === false) {
        toast.warning("Name mismatch", {
          description: "Passport name differs from client record",
        });
      }
      toast.success("Passport data extracted!", {
        description: details.join(" | "),
      });
      await onRefresh();
    },
    [client.birthplace, onRefresh, readBirthplace],
  );

  const handleConfirmName = async () => {
    if (!nameConflict || isExtractingRef.current) return;
    const { imageBase64, mimeType, birthplaceRun } = nameConflict;
    isExtractingRef.current = true;
    setIsConfirmingName(true);
    try {
      const response = await api.crm.extractPassportForClient(
        imageBase64,
        mimeType,
        client.id,
        { confirmNameMismatch: true },
      );
      if (response.success) {
        if (mountedRef.current) clearNameConflict();
        await finishSavedExtraction(
          response,
          birthplaceRun,
          imageBase64,
          mimeType,
        );
      } else {
        if (mountedRef.current) clearNameConflict();
        toast.warning("OCR failed", {
          description: response.message || "Could not extract passport data",
        });
      }
    } catch (err) {
      logger.error("Passport OCR failed", { metadata: { error: String(err) } });
      if (mountedRef.current) {
        clearNameConflict();
        setOcrError("OCR failed. Click to retry.");
      }
      toast.error("Extraction failed", { description: (err as Error).message });
    } finally {
      isExtractingRef.current = false;
      if (mountedRef.current) setIsConfirmingName(false);
    }
  };

  // Enhanced OCR extraction with Gemini Vision
  const handleExtractData = useCallback(async () => {
    if (!passportScanUrl || isExtractingRef.current) return;
    setIsExtracting(true);
    isExtractingRef.current = true;
    setOcrError(null);
    const birthplaceRun = ++birthplaceRunRef.current;
    setBirthplaceProposal(null);
    setIsReadingBirthplace(false);
    try {
      const fileResponse = await fetch(passportScanUrl);
      if (!fileResponse.ok) {
        throw new Error(`Passport download failed (${fileResponse.status})`);
      }

      const blob = await fileResponse.blob();
      const imageBase64 = await blobToBase64(blob);
      const mimeType =
        blob.type || (passportIsPdf ? "application/pdf" : "image/jpeg");
      const response = await api.crm.extractPassportForClient(
        imageBase64,
        mimeType,
        client.id,
      );

      if (response.name_confirmation_required) {
        // Nothing was saved: ask before the record is overwritten.
        if (mountedRef.current) {
          setNameConflict({
            imageBase64,
            mimeType,
            recordName: response.existing_full_name ?? client.full_name ?? "",
            passportName: response.full_name ?? "",
            passportNumber: response.passport_number,
            dateOfBirth: response.date_of_birth,
            passportExpiry: response.passport_expiry,
            birthplaceRun,
          });
        }
      } else if (response.success) {
        await finishSavedExtraction(
          response,
          birthplaceRun,
          imageBase64,
          mimeType,
        );
      } else {
        toast.warning("OCR failed", {
          description: response.message || "Could not extract passport data",
        });
      }
    } catch (err) {
      logger.error("Passport OCR failed", { metadata: { error: String(err) } });
      setOcrError("OCR failed. Click to retry.");
      toast.error("Extraction failed", { description: (err as Error).message });
    } finally {
      setIsExtracting(false);
      isExtractingRef.current = false;
    }
  }, [
    passportScanUrl,
    passportIsPdf,
    client.id,
    client.full_name,
    finishSavedExtraction,
  ]);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    // Validate file type
    const allowedTypes = [
      "image/jpeg",
      "image/jpg",
      "image/png",
      "application/pdf",
    ];
    if (!allowedTypes.includes(file.type)) {
      toast.error("Invalid file type", {
        description: "Please upload JPG, PNG, or PDF",
      });
      return;
    }

    // Base64 through the proxy: see lib/upload/base64UploadLimit
    if (file.size > BASE64_UPLOAD_MAX_BYTES) {
      toast.error("File too large", {
        description: `Maximum file size is ${BASE64_UPLOAD_MAX_LABEL}`,
      });
      return;
    }

    setIsUploading(true);
    dropBirthplace();
    try {
      // Convert file to base64 using utility function
      const base64 = await fileToBase64(file);

      const response = (await api.post(
        `/api/crm/clients/${client.id}/documents/upload`,
        {
          file: base64,
          file_name: file.name,
          document_type: "passport",
          mime_type: file.type,
        },
      )) as {
        success: boolean;
        message?: string;
      };

      if (response.success) {
        toast.success("Passport uploaded — OCR in corso...");
        pollOcrStatus();
      } else {
        toast.error("Upload failed", { description: response.message });
      }
    } catch (err) {
      toast.error("Upload failed", { description: (err as Error).message });
    } finally {
      setIsUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  };

  const doDelete = async () => {
    if (!passportDoc) return;
    setIsDeleting(true);
    dropBirthplace();
    try {
      await api.request(`/api/crm/documents/${passportDoc.id}`, {
        method: "DELETE",
      });
      toast.success("Passport deleted");
      await onRefresh();
    } catch (err) {
      toast.error("Delete failed", { description: (err as Error).message });
    } finally {
      setIsDeleting(false);
    }
  };

  const handleDelete = () => {
    if (!passportDoc) return;
    toast("Delete passport document? This will mark it as deleted.", {
      action: { label: "Delete", onClick: () => void doDelete() },
      cancel: { label: "Cancel", onClick: () => toast.dismiss() },
    });
  };

  const hasData = Boolean(
    client.passport_number ||
    client.passport_expiry ||
    client.date_of_birth ||
    client.nationality,
  );
  const ocrBusy = ocrPolling || isExtracting || isRereading;

  return (
    <CardFrame
      tone="slate"
      kicker="Identity document"
      title="Passport"
      art="passport"
      testId="passport-card"
      headerExtra={
        ocrBusy ? (
          <span
            role="status"
            className="inline-flex items-center gap-1.5 text-[12px] text-[var(--state-info)]"
          >
            <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
            Reading the scan…
          </span>
        ) : undefined
      }
      actions={
        <>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/jpeg,image/jpg,image/png,application/pdf"
            aria-label="Upload passport"
            onChange={handleFileUpload}
            className="hidden"
          />
          <Button
            variant="outline"
            size="sm"
            className="gap-1.5 border-[var(--line-control)]"
            onClick={handleDownload}
            disabled={!passportDownloadUrl}
            aria-label="Download passport"
          >
            <Download className="h-4 w-4" aria-hidden="true" />
            Download
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="gap-1.5 border-[var(--line-control)]"
            onClick={() => fileInputRef.current?.click()}
            disabled={isUploading}
          >
            {isUploading ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Upload className="h-4 w-4" aria-hidden="true" />
            )}
            {isUploading ? "Uploading…" : "Upload"}
          </Button>
          {passportScanUrl ? (
            <span className="ml-auto flex items-center gap-1">
              <Button
                variant="ghost"
                size="sm"
                className="gap-1.5 text-[var(--tx-secondary)]"
                onClick={handleExtractData}
                disabled={isExtracting}
              >
                {isExtracting ? (
                  <Loader2
                    className="h-4 w-4 animate-spin"
                    aria-hidden="true"
                  />
                ) : (
                  <FileText className="h-4 w-4" aria-hidden="true" />
                )}
                {isExtracting ? "Extracting…" : "Extract"}
              </Button>
              <Button
                variant="ghost"
                size="sm"
                className="h-8 w-8 p-0 text-[var(--tx-secondary)]"
                onClick={handleDelete}
                disabled={isDeleting}
                aria-label="Delete passport"
                title="Delete passport"
              >
                {isDeleting ? (
                  <Loader2
                    className="h-4 w-4 animate-spin"
                    aria-hidden="true"
                  />
                ) : (
                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                )}
              </Button>
            </span>
          ) : null}
        </>
      }
    >
      {hasData ? (
        <Facts>
          <Fact label="Passport number">
            {client.passport_number ? (
              <span
                className="font-mono text-[13px]"
                style={{ fontVariantNumeric: "tabular-nums" }}
              >
                {client.passport_number}
              </span>
            ) : (
              NOT_RECORDED
            )}
          </Fact>
          <Fact label="Nationality">{client.nationality || NOT_RECORDED}</Fact>
          <Fact label="Date of birth">
            {client.date_of_birth
              ? formatDate(client.date_of_birth)
              : NOT_RECORDED}
          </Fact>
          <Fact label="Place of birth">
            {client.birthplace ||
              (isReadingBirthplace ? (
                <span
                  role="status"
                  className="inline-flex items-center gap-1.5 text-[var(--tx-secondary)]"
                >
                  <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
                  Reading birthplace…
                </span>
              ) : birthplaceProposal ? (
                <span className="inline-flex flex-wrap items-center gap-2">
                  Passport reads: {birthplaceProposal}
                  <Button
                    size="sm"
                    variant="outline"
                    aria-label="Save birthplace"
                    disabled={isSavingBirthplace}
                    onClick={handleSaveBirthplace}
                  >
                    Save
                  </Button>
                </span>
              ) : (
                NOT_RECORDED
              ))}
          </Fact>
          {passportDoc?.issue_date ? (
            <Fact label="Issued">{formatDate(passportDoc.issue_date)}</Fact>
          ) : null}
          <Fact label="Expires" wide={!passportDoc?.issue_date}>
            {expiry.expiry ? (
              <span className="flex flex-wrap items-baseline gap-x-2">
                <span>{formatDate(expiry.expiry)}</span>
                <ExpiryText days={expiryDays} state={expiry.state} />
              </span>
            ) : (
              NOT_RECORDED
            )}
          </Fact>
        </Facts>
      ) : (
        <p className="text-[13px] leading-[1.5] text-[var(--tx-secondary)]">
          No passport on file. Upload a scan (JPG, PNG or PDF, up to{" "}
          {BASE64_UPLOAD_MAX_LABEL}) and the details are read from it.
        </p>
      )}
      {client.passport_expiry && passportValidity.alertLevel !== "ok" ? (
        <p
          className="mt-3 text-[12px] font-semibold text-[var(--state-warning)]"
          data-testid="passport-alert"
        >
          {passportValidity.alertLevel === "warning"
            ? "Inside the 13-month window: contact the embassy soon."
            : passportValidity.alertLevel === "expired"
              ? "This passport has expired: renewal comes first."
              : "Expires very soon: contact the embassy now."}
        </p>
      ) : null}
      <RemovedSignpost
        count={voidPassports}
        onOpen={onOpenRemoved}
        className="mt-3"
      />
      <Dialog
        open={nameConflict !== null}
        onOpenChange={(open) => {
          if (!open && !isConfirmingName) clearNameConflict();
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>The passport name does not match</DialogTitle>
            <DialogDescription>
              The name on the passport is very different from the client&apos;s
              name. Nothing was saved. Save the passport data anyway only if
              this is the right passport for this client.
            </DialogDescription>
          </DialogHeader>
          <dl
            className="space-y-2 text-sm"
            data-testid="passport-name-conflict"
          >
            <div>
              <dt className="text-[var(--tx-secondary)]">
                Name on the client record
              </dt>
              <dd className="font-medium">{nameConflict?.recordName}</dd>
            </div>
            <div>
              <dt className="text-[var(--tx-secondary)]">
                Name read from the passport
              </dt>
              <dd className="font-medium">{nameConflict?.passportName}</dd>
            </div>
            <div>
              <dt className="text-[var(--tx-secondary)]">Passport number</dt>
              <dd className="font-medium">
                {nameConflict?.passportNumber || "Not read"}
              </dd>
            </div>
            <div>
              <dt className="text-[var(--tx-secondary)]">Date of birth</dt>
              <dd className="font-medium">
                {nameConflict?.dateOfBirth
                  ? formatDate(nameConflict.dateOfBirth)
                  : "Not read"}
              </dd>
            </div>
            <div>
              <dt className="text-[var(--tx-secondary)]">Expiry date</dt>
              <dd className="font-medium">
                {nameConflict?.passportExpiry
                  ? formatDate(nameConflict.passportExpiry)
                  : "Not read"}
              </dd>
            </div>
          </dl>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={clearNameConflict}
              disabled={isConfirmingName}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="secondary"
              onClick={handleConfirmName}
              disabled={isConfirmingName}
            >
              {isConfirmingName ? "Saving…" : "Save passport data anyway"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      {ocrError ? (
        <p className="mt-2 text-[12px] text-[var(--state-warning)]">
          {ocrError}
        </p>
      ) : null}
      {rereadable && !isRereading ? (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-[12px] text-[var(--state-warning)]">
          <span>The scan was not read: the passport reader was offline.</span>
          <Button
            variant="outline"
            size="sm"
            className="border-[var(--line-control)]"
            onClick={handleReread}
            disabled={isRequeuing}
          >
            Baca ulang
          </Button>
        </div>
      ) : null}
      {passportDoc?.file_name ? (
        <p
          className="mt-3 truncate text-[12px] text-[var(--tx-secondary)]"
          data-testid="passport-file"
          title={passportDoc.file_name}
        >
          Scan on file: {passportDoc.file_name}
        </p>
      ) : null}
    </CardFrame>
  );
}
