"use client";

/**
 * FileSendFlow — WhatsApp-style attach + Typeform-style required fields
 * for the portal chat (app/portal/(authenticated)/chat/page.tsx, re-exported
 * by /portal/messages).
 *
 * Contract measured from Bali-Zero/Rakyat @ 9edab8e4 (2026-12-11):
 *   - Upload: useVaultUpload().upload(file, { documentType, practiceId, purpose })
 *       -> POST /api/portal/documents/upload
 *          form fields: file, document_type, practice_id, document_purpose
 *       Limits: MAX_SIZE_BYTES / UPLOAD_ACCEPT from lib/vault/uploadLimits
 *       (.pdf .jpg .jpeg .png .docx, max 10 MB). Hook handles retry + image shrink.
 *   - Message: SendMessageRequest = { content, subject?, practiceId? }
 *       NO document_id field. So the chat bubble is a text message that names
 *       the file; the file itself lives in the Vault, linked to the practice.
 *       A real attachment bubble needs a backend change (Antonello).
 *
 * Wiring in chat/page.tsx (next to the send button):
 *   <FileSendFlow
 *     practiceId={activeThread ?? undefined}
 *     onSubmitMessage={(content, practiceId) => sendAsMessage(content, practiceId)}
 *   />
 * where sendAsMessage reuses the page's existing optimistic `deliver` path.
 */

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { PortalMatter } from "@/lib/api/portal/portal.types";
import { useVaultUpload, type UploadState } from "@/hooks/useVaultUpload";
import { buildFileMessage } from "@/lib/portal/fileMessage";
import {
  MAX_SIZE_BYTES,
  MAX_SIZE_MB_LABEL,
  UPLOAD_ACCEPT,
} from "@/lib/vault/uploadLimits";

const PRIMARY_TYPES = [
  { value: "passport", label: "Passport", icon: "🛂" },
  { value: "photo", label: "Photo", icon: "📷" },
  { value: "bank_statement", label: "Bank Statement", icon: "🏦" },
  { value: "flight_ticket", label: "Flight Ticket", icon: "✈️" },
  { value: "business_license", label: "Business License", icon: "📄" },
  { value: "other", label: "Other", icon: "📎" },
] as const;

const MORE_TYPES = [
  { value: "cv", label: "CV / Resume" },
  { value: "diploma", label: "Diploma / Degree" },
  { value: "employment_letter", label: "Employment Letter" },
  { value: "police_clearance", label: "Police Clearance" },
  { value: "medical_certificate", label: "Medical Certificate" },
  { value: "insurance", label: "Insurance" },
  { value: "hotel_booking", label: "Hotel Booking" },
  { value: "invitation_letter", label: "Invitation Letter" },
  { value: "deed_of_establishment", label: "Deed of Establishment" },
  { value: "nib", label: "NIB" },
  { value: "npwp", label: "NPWP" },
  { value: "sk_kemenkumham", label: "SK Kemenkumham" },
];

const ALL_TYPES: { value: string; label: string }[] = [
  ...PRIMARY_TYPES,
  ...MORE_TYPES,
];

type Step = "type" | "matter" | "note" | "sending";

interface Props {
  /** Active chat thread. When set, the "which service" step is skipped. */
  practiceId?: number;
  /** Sends the confirmation bubble through the page's existing message path. */
  onSubmitMessage: (
    content: string,
    practiceId?: number,
  ) => void | Promise<void>;
}

export default function FileSendFlow({ practiceId, onSubmitMessage }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const {
    state,
    upload,
    reset: resetUpload,
    retry,
    canRetry,
  } = useVaultUpload();

  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [step, setStep] = useState<Step>("type");
  const [docType, setDocType] = useState("");
  const [showMore, setShowMore] = useState(false);
  const [matters, setMatters] = useState<PortalMatter[]>([]);
  const [matterId, setMatterId] = useState<number | undefined>(practiceId);
  const [note, setNote] = useState("");
  const sentRef = useRef(false);
  const sendStartedRef = useRef(0);
  const [elapsed, setElapsed] = useState(0);

  const open = file !== null;

  // Load matters only when needed (no active thread).
  useEffect(() => {
    if (!open || practiceId !== undefined) return;
    let alive = true;
    api.portal
      .listMatters()
      .then(({ matters: list }) => {
        if (!alive) return;
        setMatters(list);
        if (list.length === 1) setMatterId(list[0].id);
      })
      .catch(() => alive && setMatters([]));
    return () => {
      alive = false;
    };
  }, [open, practiceId]);

  // Image preview URL lifecycle.
  useEffect(() => {
    if (!file || !file.type.startsWith("image/")) return setPreview(null);
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  // Seconds since Send, so a slow line never looks frozen.
  const working =
    step === "sending" && state.status !== "done" && state.status !== "error";
  useEffect(() => {
    if (!working) return;
    setElapsed(0);
    const started = Date.now();
    const id = setInterval(
      () => setElapsed(Math.floor((Date.now() - started) / 1000)),
      1000,
    );
    return () => clearInterval(id);
  }, [working]);

  // Post the chat bubble once, then close.
  function postBubble(savedName: string) {
    if (sentRef.current) return;
    sentRef.current = true;
    const label =
      ALL_TYPES.find((t) => t.value === docType)?.label ?? "Document";
    const content = buildFileMessage({ label, fileName: savedName, note });
    void Promise.resolve(onSubmitMessage(content, matterId)).finally(close);
  }

  useEffect(() => {
    if (state.status !== "done" || !file) return;
    postBubble(state.file.name || file.name);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.status]);

  // The server can save the file and still lose the answer (a timeout, a
  // gateway error, a body the client cannot read). The file is then in the
  // Vault while the chat says nothing. On such an error, look in the Vault
  // once: a document of this type saved since Send counts as sent.
  useEffect(() => {
    if (state.status !== "error" || !file || sentRef.current) return;
    if (!isAmbiguousFailure(state)) return;
    const since = sendStartedRef.current - 60_000;
    let alive = true;
    api.portal
      .getDocuments(docType)
      .then((docs) => {
        if (!alive) return;
        const saved = docs.find(
          (d) => Date.parse(d.uploadDate) >= since && d.type === docType,
        );
        if (saved) postBubble(saved.name || file.name);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.status]);

  function close() {
    resetUpload();
    sentRef.current = false;
    setFile(null);
    setFileError(null);
    setStep("type");
    setDocType("");
    setShowMore(false);
    setMatterId(practiceId);
    setNote("");
  }

  function pick(list: FileList | null) {
    const f = list?.[0];
    if (!f) return;
    // Images over the limit are shrunk by the hook; only block other types.
    setFileError(
      f.size > MAX_SIZE_BYTES && !f.type.startsWith("image/")
        ? `File too large (max ${MAX_SIZE_MB_LABEL}).`
        : null,
    );
    setFile(f);
  }

  const needsMatter = practiceId === undefined && matters.length > 1;
  const steps: Step[] = needsMatter
    ? ["type", "matter", "note"]
    : ["type", "note"];
  const idx = steps.indexOf(step);
  const isLast = idx === steps.length - 1;
  const canNext =
    !fileError &&
    ((step === "type" && !!docType) ||
      (step === "matter" && matterId !== undefined) ||
      step === "note");

  function next() {
    if (!canNext) return;
    if (!isLast) return setStep(steps[idx + 1]);
    setStep("sending");
    sendStartedRef.current = Date.now();
    upload(file!, {
      documentType: docType,
      practiceId: matterId ?? null,
      purpose: note.trim() || null,
    });
  }

  function back() {
    if (idx > 0) setStep(steps[idx - 1]);
  }

  function onKey(e: React.KeyboardEvent) {
    if (e.key === "Escape" && step !== "sending") close();
    if (e.key === "Enter" && !e.shiftKey && step !== "sending") {
      e.preventDefault();
      next();
    }
  }

  const cardCls = (active: boolean) =>
    `rounded-xl border p-4 text-left transition ${
      active
        ? "border-blue-600 bg-blue-50 dark:bg-blue-950"
        : "border-neutral-200 hover:border-neutral-400 dark:border-neutral-700"
    }`;

  return (
    <>
      <button
        type="button"
        aria-label="Attach file"
        data-testid="chat-attach"
        onClick={() => inputRef.current?.click()}
        className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-xl text-neutral-500 hover:bg-neutral-100 dark:hover:bg-neutral-800"
      >
        📎
      </button>
      <input
        ref={inputRef}
        type="file"
        accept={UPLOAD_ACCEPT}
        hidden
        data-testid="chat-attach-input"
        onChange={(e) => {
          pick(e.target.files);
          e.target.value = "";
        }}
      />

      {open && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Send file"
          data-testid="file-send-flow"
          onKeyDown={onKey}
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 sm:items-center"
        >
          <div className="w-full max-w-lg rounded-t-2xl bg-white p-6 shadow-xl sm:rounded-2xl dark:bg-neutral-900">
            {/* Preview, WhatsApp-style */}
            <div
              className="mb-5 flex items-center gap-3"
              data-testid="file-preview"
            >
              {preview ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={preview}
                  alt=""
                  className="h-16 w-16 rounded-lg object-cover"
                />
              ) : (
                <div className="flex h-16 w-16 items-center justify-center rounded-lg bg-neutral-100 text-2xl dark:bg-neutral-800">
                  📄
                </div>
              )}
              <div className="min-w-0">
                <p className="truncate text-sm font-medium">{file!.name}</p>
                <p className="text-xs text-neutral-500">
                  {(file!.size / 1024 / 1024).toFixed(1)} MB
                </p>
                {fileError && (
                  <p className="text-xs text-red-600">{fileError}</p>
                )}
              </div>
            </div>

            {step !== "sending" && (
              <p
                className="mb-2 text-xs text-neutral-500"
                data-testid="step-indicator"
              >
                {idx + 1} / {steps.length}
              </p>
            )}

            {step === "type" && (
              <section data-testid="step-type">
                <h2 className="mb-4 text-xl font-semibold">
                  What document is this?
                </h2>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                  {PRIMARY_TYPES.map((t) => (
                    <button
                      key={t.value}
                      type="button"
                      aria-pressed={docType === t.value}
                      onClick={() => {
                        setDocType(t.value);
                        if (t.value !== "other" && !fileError)
                          setStep(steps[1]);
                      }}
                      className={cardCls(docType === t.value)}
                    >
                      <span className="block text-2xl">{t.icon}</span>
                      <span className="text-sm font-medium">{t.label}</span>
                    </button>
                  ))}
                </div>
                <button
                  type="button"
                  className="mt-3 text-sm text-blue-600 underline"
                  onClick={() => setShowMore((v) => !v)}
                >
                  {showMore ? "Hide other types" : "More document types"}
                </button>
                {showMore && (
                  <select
                    aria-label="More document types"
                    className="mt-2 w-full rounded-lg border p-2 dark:bg-neutral-800"
                    value={
                      MORE_TYPES.some((m) => m.value === docType) ? docType : ""
                    }
                    onChange={(e) => setDocType(e.target.value)}
                  >
                    <option value="" disabled>
                      Choose type…
                    </option>
                    {MORE_TYPES.map((m) => (
                      <option key={m.value} value={m.value}>
                        {m.label}
                      </option>
                    ))}
                  </select>
                )}
              </section>
            )}

            {step === "matter" && (
              <section data-testid="step-matter">
                <h2 className="mb-4 text-xl font-semibold">
                  Which service is it for?
                </h2>
                <div className="flex flex-col gap-2">
                  {matters.map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      aria-pressed={matterId === m.id}
                      onClick={() => {
                        setMatterId(m.id);
                        setStep("note");
                      }}
                      className={cardCls(matterId === m.id)}
                    >
                      {m.title}
                    </button>
                  ))}
                </div>
              </section>
            )}

            {step === "note" && (
              <section data-testid="step-note">
                <h2 className="mb-1 text-xl font-semibold">
                  Any note for the team?
                </h2>
                <p className="mb-3 text-sm text-neutral-500">
                  Optional. Press Enter to send.
                </p>
                <input
                  autoFocus
                  type="text"
                  maxLength={500}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="e.g. Passport for KITAS renewal"
                  className="w-full rounded-lg border p-3 dark:bg-neutral-800"
                />
              </section>
            )}

            {step === "sending" && (
              <section data-testid="step-sending">
                <UploadProgress
                  status={state.status}
                  progress={state.status === "uploading" ? state.progress : 0}
                  fileSize={file!.size}
                  elapsed={elapsed}
                />
                {state.status === "error" && (
                  <p
                    className="mt-2 text-sm text-red-600"
                    data-testid="upload-error"
                  >
                    {state.message}
                  </p>
                )}
              </section>
            )}

            <div className="mt-6 flex items-center justify-between">
              <button
                type="button"
                onClick={step === "type" || step === "sending" ? close : back}
                disabled={step === "sending" && state.status === "uploading"}
                className="text-sm text-neutral-500 hover:underline disabled:opacity-40"
              >
                {step === "type" || step === "sending" ? "Close" : "← Back"}
              </button>
              {step !== "sending" && (
                <button
                  type="button"
                  data-testid="flow-next"
                  disabled={!canNext}
                  onClick={next}
                  className="rounded-full bg-blue-600 px-5 py-2 text-sm font-medium text-white disabled:opacity-40"
                >
                  {isLast ? "Send ➤" : "Next →"}
                </button>
              )}
              {step === "sending" && state.status === "error" && canRetry && (
                <button
                  type="button"
                  data-testid="flow-retry"
                  onClick={retry}
                  className="rounded-full bg-blue-600 px-5 py-2 text-sm font-medium text-white"
                >
                  Retry
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}

type Phase = "preparing" | "uploading" | "saving" | "done" | "error";

/**
 * Where the upload is. XHR progress only covers the bytes leaving the
 * browser: at 100% the server is still checking the file and saving it to
 * the Vault, which can take longer than the transfer. That wait used to show
 * a full bar with "Sending… 100%" and nothing moving.
 */
export function uploadPhase(
  status: UploadState["status"],
  progress: number,
): Phase {
  if (status === "done") return "done";
  if (status === "error") return "error";
  if (status === "uploading") return progress >= 100 ? "saving" : "uploading";
  return "preparing";
}

const PHASES: { key: Exclude<Phase, "done" | "error">; label: string }[] = [
  { key: "preparing", label: "Preparing file" },
  { key: "uploading", label: "Uploading" },
  { key: "saving", label: "Saving to your Vault" },
];

function mb(bytes: number) {
  return (bytes / 1024 / 1024).toFixed(1);
}

function UploadProgress({
  status,
  progress,
  fileSize,
  elapsed,
}: {
  status: UploadState["status"];
  progress: number;
  fileSize: number;
  elapsed: number;
}) {
  const phase = uploadPhase(status, progress);
  const pct = Math.min(100, Math.max(0, Math.round(progress)));
  const determinate = phase === "uploading";
  const current = PHASES.findIndex((p) => p.key === phase);
  const reached = (i: number) =>
    phase === "done" || (current >= 0 && i < current);

  return (
    <div data-testid="upload-progress" data-phase={phase}>
      <div
        role="progressbar"
        aria-label="Upload progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={determinate ? pct : phase === "done" ? 100 : undefined}
        className="mb-3 h-3 w-full overflow-hidden rounded-full bg-neutral-200 dark:bg-neutral-700"
      >
        <div
          className={`h-full rounded-full transition-all ${
            phase === "error"
              ? "bg-red-500"
              : phase === "done"
                ? "bg-green-600"
                : "bg-blue-600"
          } ${phase === "preparing" || phase === "saving" ? "animate-pulse" : ""}`}
          style={{ width: determinate ? `${Math.max(pct, 3)}%` : "100%" }}
        />
      </div>

      {phase === "uploading" && (
        <p className="text-sm font-medium" data-testid="upload-bytes">
          {pct}% · {mb((fileSize * pct) / 100)} of {mb(fileSize)} MB
        </p>
      )}
      {phase === "done" && (
        <p className="text-sm font-medium text-green-700">Sent ✓</p>
      )}

      {phase !== "error" && (
        <ol className="mt-3 space-y-1 text-sm" data-testid="upload-steps">
          {PHASES.map((p, i) => {
            const isNow = p.key === phase;
            return (
              <li
                key={p.key}
                data-state={reached(i) ? "done" : isNow ? "active" : "todo"}
                className={
                  isNow
                    ? "font-medium"
                    : reached(i)
                      ? "text-green-700"
                      : "text-neutral-400"
                }
              >
                <span aria-hidden="true">
                  {reached(i) ? "✓" : isNow ? "●" : "○"}
                </span>{" "}
                {p.label}
                {isNow && "…"}
              </li>
            );
          })}
        </ol>
      )}

      {phase !== "done" && phase !== "error" && elapsed >= 3 && (
        <p
          className="mt-3 text-xs text-neutral-500"
          data-testid="upload-elapsed"
        >
          {elapsed}s · Please keep this window open.
        </p>
      )}
    </div>
  );
}

/**
 * An error that does not say the file was refused: no HTTP answer, a 5xx, or
 * a 2xx the client could not read. Other 4xx are real refusals.
 */
export function isAmbiguousFailure(state: UploadState): boolean {
  if (state.status !== "error") return false;
  const code = state.httpStatus;
  if (code === undefined || code === 0) return true;
  // 409 = "a file with this name was uploaded less than an hour ago": an
  // earlier try of this very file may be the one that got saved.
  return code >= 500 || code === 409 || (code >= 200 && code < 300);
}
