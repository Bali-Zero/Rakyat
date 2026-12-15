"use client";

import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Check, ScanLine } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { clearCheckoutHandoff, writeCheckoutHandoff } from "../checkoutHandoff";
import { useDocumentUpload } from "./useDocumentUpload";
import {
  CHECKLIST_ITEMS,
  COPY_LOW_CONFIDENCE_INSTRUCTION,
  COPY_UNREADABLE_INSTRUCTION,
  FIELD_LABELS,
} from "./messages";
import type { ReviewField, UncertainReviewField } from "./types";

// A store outage needs a different next step from a bad photo.
const DOCUMENT_STORE_DOWN_CODES = new Set([
  "PERSISTENCE_POLICY_UNAVAILABLE",
  "DOCUMENT_PROCESSING_UNAVAILABLE",
  "SERVICE_UNAVAILABLE",
]);

/** Non-retryable error codes that no other photo can cure: the customer's check or
 * session is gone, so the way forward is back to where a VOA check starts. */
const RESTART_CHECK_CODES = new Set(["SESSION_REQUIRED", "RESULT_NOT_FOUND"]);

/**
 * GARUDA VOA DELIBERA (b): error tone is neither copper (ownership) nor red text
 * (M1 — text-red-600 measured 4.40:1 on paper, an AA fail). The cure is the ink
 * tone (`--tx-pure`, already 12.9:1 on `--bz-base` here) plus an existing
 * hairline (`--bz-border`) marking the region, with the problem still carried
 * by the copy itself (every string in `messages.ts` already states the
 * failure in words) and by `role="alert"`/`aria-live="polite"` for assistive
 * tech — never by colour alone.
 */
const ALERT_TONE_STYLE: CSSProperties = {
  borderLeft: "3px solid var(--bz-border)",
  paddingLeft: "0.75rem",
};

export interface UploadFlowProps {
  resultId: string;
  assisted?: boolean;
  /** Fires when the customer confirms a resolved set of fields (from either the
   * high-confidence or the corrected low-confidence path), carrying the final
   * customer-edited values keyed by field name. This lane stops here — moving to
   * checkout is `POST /api/visa/voa/orders`, owned by L3 (checkout+orders); a parent
   * component wires that call so this one never has to know about order/payment state.
   */
  onConfirmed?: (values: Record<string, string>) => void;
}

/**
 * This screen paints from `--bz-base` / `--tx-*`, which is to say from
 * whatever ground `visa/voa/layout.tsx` mounts — daylight #f7f4ee today, the
 * ink #121016 below between 2026-08 and 2026-09-21. The history is kept
 * because the defect it records is the reason the constants below are tokens
 * at all: on the ink ground this was the only one of the six purchase screens
 * still painting itself with light-theme Tailwind grays. Measured on the
 * PROMOTED build at 390px, by
 * sampling the painted pixels rather than parsing the CSS (Tailwind v4 emits
 * `oklch()`, which a naive rgb regex reads as a different colour entirely):
 *
 *   <h1> "Upload your passport"        rgb(16,24,40) on rgb(18,16,22)  1.06:1
 *   "Can't upload a photo now? ..."    rgb(54,65,83) on rgb(18,16,22)  1.83:1
 *
 * The title of the screen was invisible, and so was the escape hatch for a
 * customer who cannot produce a photo. `bg-gray-900` buttons were near-black
 * fills on a near-black ground for the same reason.
 *
 * Why the existing guards did not catch it: `voa-contrast.computed.guard`
 * resolved against `operative-light` until #6869, and it still only judges the
 * ERROR-TONE element of each screen — which on this one is inline-styled and
 * was already correct. The failing nodes were the ordinary ones.
 */
const PRIMARY: React.CSSProperties = {
  background: "var(--bz-green)",
  color: "var(--bz-base)",
};

/**
 * `--bz-border-hover` is under SC 1.4.11's 3:1 against `--bz-elevated` on
 * BOTH grounds — 1.83:1 on the ink one where this was found, 2.25:1 on the
 * daylight one, where it is the opaque R19 line-strong rather than a
 * translucent paper. `FIELD` is a real input in the manual-correction form,
 * so its boundary is load-bearing, and `--tx-tertiary` clears the floor
 * either way (4.19:1 then, 6.08:1 now, arriving as an alias of
 * `--tx-secondary` on daylight). `SECONDARY` ("Retake photo instead")
 * carries a `--tx-pure` label that signals a control on its own — paper on
 * ink then, ink on paper now — so it takes the same value for CONSISTENCY
 * rather than as a clear-cut failure: a secondary button with a fainter edge
 * than the field above it reads as disabled.
 */
const SECONDARY: React.CSSProperties = {
  borderColor: "var(--tx-tertiary)",
  color: "var(--tx-pure)",
};

const FIELD: React.CSSProperties = {
  borderColor: "var(--tx-tertiary)",
  background: "var(--bz-elevated)",
  color: "var(--tx-pure)",
};

export function PassportStep({
  resultId,
  assisted,
}: {
  resultId: string;
  assisted: boolean;
}) {
  const router = useRouter();
  return (
    <UploadFlow
      resultId={resultId}
      assisted={assisted}
      onConfirmed={(values) => {
        if (assisted) clearCheckoutHandoff(resultId);
        else writeCheckoutHandoff(resultId, values);
        router.push("/visa/voa/checkout/" + encodeURIComponent(resultId));
      }}
    />
  );
}

export function UploadFlow({
  resultId,
  onConfirmed,
  assisted = false,
}: UploadFlowProps) {
  const { state, selectFile, retryUpload, reset } = useDocumentUpload(resultId);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  // Refuter finding, 2026-08-25: the passport photo's object URL is only revoked on
  // FileChange/retake — on unmount (successful confirm, navigation away) it never was,
  // holding the raw image in memory for the tab's lifetime.
  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const [dragging, setDragging] = useState(false);
  function readPhoto(file?: File) {
    if (fileInputRef.current) fileInputRef.current.value = "";
    if (!file) return;
    setPreviewUrl(URL.createObjectURL(file));
    selectFile(file);
  }

  function handleRetake() {
    setPreviewUrl(null);
    reset();
    fileInputRef.current?.click();
  }

  const review = state.step === "ready" || state.step === "low_confidence";
  const unavailable =
    state.step === "error" &&
    state.code !== null &&
    DOCUMENT_STORE_DOWN_CODES.has(state.code);
  const restart =
    state.step === "error" &&
    !state.retryable &&
    state.code !== null &&
    RESTART_CHECK_CODES.has(state.code);
  const choosing = state.step === "idle" || state.step === "client_rejected";
  return (
    <main className="voa-passport">
      <header className="voa-step-heading">
        <h1>
          {review ? "Check your passport details" : "Upload your passport"}
        </h1>
        <p>
          {review
            ? "Check each field against your document. You can correct the text below."
            : "Use the page with your photo and personal details."}
        </p>
      </header>
      <div className="voa-document">
        <div
          className="voa-document-photo"
          data-testid="voa-drop"
          data-dragging={choosing && dragging}
          onDragOver={(event) => {
            event.preventDefault();
            if (choosing) setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            if (choosing) readPhoto(event.dataTransfer.files[0]);
          }}
        >
          {(choosing || !previewUrl) && <PhotoGuide />}
          {choosing && (
            <span className="voa-drop-label">
              {dragging
                ? "Drop the photo here"
                : "You can also drop a photo here"}
            </span>
          )}
          {!choosing && previewUrl && (
            // eslint-disable-next-line @next/next/no-img-element -- transient local object URL, not a remote/optimizable asset
            <img
              src={previewUrl}
              alt="Selected passport photo preview"
              className="w-full rounded-lg border object-contain"
              style={{ borderColor: "var(--bz-border)" }}
            />
          )}
        </div>
        <div className="voa-document-actions">
          {choosing && <Checklist />}
          {/* No `capture="environment"` (refuter finding, 2026-08-25): that attribute
          bypasses the OS picker and launches the camera directly, locking out a customer
          who already has a photo/scan of their passport saved. The native picker (which
          still offers "Take Photo") covers both cases. */}
          <input
            ref={fileInputRef}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            className="hidden"
            onChange={(event) => readPhoto(event.target.files?.[0])}
            aria-label="Upload passport photo"
          />

          <StateView
            state={state}
            onPickFile={() => fileInputRef.current?.click()}
            onRetake={handleRetake}
            onRetry={retryUpload}
            onConfirmed={onConfirmed}
          />

          {!restart && !review && state.step !== "uploading" && (
            <Link
              href={"/visa/voa/checkout/" + encodeURIComponent(resultId)}
              onClick={() => clearCheckoutHandoff(resultId)}
              className={unavailable ? "voa-manual-primary" : "voa-manual"}
            >
              {assisted
                ? "Skip the photo and continue with the team"
                : "Type your passport details instead"}
            </Link>
          )}
        </div>
      </div>
    </main>
  );
}

function PhotoGuide() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 300 190"
      className="voa-photo-guide"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path
        d="M13 37V12h25m224 0h25v25M13 153v25h25m224 0h25v-25"
        strokeWidth="4"
      />
      <rect
        x="32"
        y="29"
        width="236"
        height="132"
        rx="9"
        fill="var(--bz-elevated)"
      />
      <rect
        x="48"
        y="47"
        width="65"
        height="77"
        rx="4"
        fill="var(--bz-base)"
        stroke="none"
      />
      <circle cx="80" cy="74" r="14" />
      <path d="M57 113c4-25 42-25 47 0M133 55h62m-62 19h112m-112 19h81m-81 19h98M48 138h202M48 147h202" />
      <path
        d="M48 138h202M48 147h202"
        stroke="var(--bz-elevated)"
        strokeDasharray="2 4"
        strokeWidth="3"
      />
    </svg>
  );
}

function Checklist() {
  return (
    <div className="voa-photo-tips">
      <h2>Before you take the photo</h2>
      <ul>
        {CHECKLIST_ITEMS.map((item) => (
          <li key={item}>
            <Check aria-hidden="true" size={18} />
            {item}
          </li>
        ))}
      </ul>
    </div>
  );
}

function StateView({
  state,
  onPickFile,
  onRetake,
  onRetry,
  onConfirmed,
}: {
  state: ReturnType<typeof useDocumentUpload>["state"];
  onPickFile: () => void;
  onRetake: () => void;
  onRetry: () => void;
  onConfirmed?: (values: Record<string, string>) => void;
}) {
  switch (state.step) {
    case "idle":
      return <PickButton label="Take or choose a photo" onClick={onPickFile} />;

    case "client_rejected":
      return (
        <div
          className="flex flex-col gap-3"
          role="alert"
          style={ALERT_TONE_STYLE}
        >
          <p className="text-sm" style={{ color: "var(--tx-pure)" }}>
            {state.message}
          </p>
          <PickButton label="Choose a different photo" onClick={onPickFile} />
        </div>
      );

    case "uploading":
      return (
        <p
          aria-live="polite"
          className="text-sm"
          style={{ color: "var(--tx-secondary)" }}
        >
          <ScanLine aria-hidden="true" size={26} /> Reading your passport…
        </p>
      );

    case "ready":
      return (
        <ReadyReview
          fields={state.fields}
          onConfirmed={onConfirmed}
          onRetake={onRetake}
        />
      );

    case "low_confidence":
      return (
        <LowConfidenceReview
          uncertainFields={state.uncertainFields}
          onRetake={onRetake}
          onConfirmed={onConfirmed}
        />
      );

    case "unreadable":
      return (
        <div
          className="flex flex-col gap-3"
          aria-live="polite"
          style={ALERT_TONE_STYLE}
        >
          <p className="text-sm" style={{ color: "var(--tx-pure)" }}>
            {COPY_UNREADABLE_INSTRUCTION}
          </p>
          <PickButton label="Retake photo" onClick={onRetake} />
        </div>
      );

    case "error":
      return (
        <div
          className="flex flex-col gap-3"
          aria-live="polite"
          style={ALERT_TONE_STYLE}
        >
          <p className="text-sm" style={{ color: "var(--tx-pure)" }}>
            {state.message}
          </p>
          {state.retryable && (
            <button
              type="button"
              onClick={onRetry}
              className="rounded-md px-4 py-2 text-sm font-medium"
              style={PRIMARY}
            >
              Try again
            </button>
          )}
          {!state.retryable &&
          state.code &&
          RESTART_CHECK_CODES.has(state.code) ? (
            <Link href="/visa/voa" className="voa-manual-primary">
              Start again →
            </Link>
          ) : null}
          {!state.retryable &&
          !(state.code && RESTART_CHECK_CODES.has(state.code)) &&
          !(state.code && DOCUMENT_STORE_DOWN_CODES.has(state.code)) ? (
            <PickButton label="Choose another photo" onClick={onRetake} />
          ) : null}
        </div>
      );

    default:
      return null;
  }
}

function PickButton({
  label,
  onClick,
}: {
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="rounded-md px-4 py-3 text-sm font-medium"
      style={PRIMARY}
    >
      {label}
    </button>
  );
}

function fieldLabel(fieldPath: string): string {
  // Fallback so an unrecognized field_path renders SOMETHING readable instead of an
  // empty span (refuter finding, 2026-08-25) — a future contract field this lane's
  // FIELD_LABELS map hasn't been updated for should still be usable, not invisible.
  return FIELD_LABELS[fieldPath] ?? fieldPath.replace(/_/g, " ");
}

function ReadyReview({
  fields,
  onConfirmed,
  onRetake,
}: {
  fields: ReviewField[];
  onConfirmed?: (values: Record<string, string>) => void;
  onRetake: () => void;
}) {
  // Contract note: these values ARE what local OCR read with high confidence — but
  // `confirmation_required` is true for every field the server sends (service.py never
  // marks a field as not needing confirmation), so this is always presented as editable,
  // never auto-accepted. "review + pay" per the product framing — the customer always
  // sees and can correct what was read before it goes anywhere else.
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(fields.map((f) => [f.field_path, f.value])),
  );
  // A field pre-filled from a confident OCR read can still be cleared by the customer —
  // an empty passport number must not be submittable (refuter finding, 2026-08-25),
  // matching the same invariant LowConfidenceReview already enforced.
  const allFilled =
    fields.length > 0 &&
    fields.every((f) => (values[f.field_path] ?? "").trim().length > 0);

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (allFilled) onConfirmed?.(values);
      }}
    >
      {fields.map((field) => (
        <label key={field.field_path} className="flex flex-col gap-1 text-sm">
          <span className="font-medium" style={{ color: "var(--tx-pure)" }}>
            {fieldLabel(field.field_path)}
          </span>
          <input
            type="text"
            autoComplete="off"
            spellCheck={false}
            required
            placeholder={
              field.field_path === "passport_expiry_date"
                ? "YYYY-MM-DD"
                : undefined
            }
            value={values[field.field_path] ?? ""}
            onChange={(e) =>
              setValues((v) => ({ ...v, [field.field_path]: e.target.value }))
            }
            className="rounded-md border px-3 py-2"
            style={FIELD}
          />
        </label>
      ))}
      <div className="voa-review-actions">
        <button
          type="submit"
          disabled={!allFilled}
          className="rounded-md px-4 py-3 text-sm font-medium disabled:opacity-50"
          style={PRIMARY}
        >
          Confirm and continue
        </button>
        <button
          type="button"
          onClick={onRetake}
          className="rounded-md border px-4 py-3 text-sm font-medium"
          style={SECONDARY}
        >
          Retake photo instead
        </button>
      </div>
    </form>
  );
}

function LowConfidenceReview({
  uncertainFields,
  onRetake,
  onConfirmed,
}: {
  uncertainFields: UncertainReviewField[];
  onRetake: () => void;
  onConfirmed?: (values: Record<string, string>) => void;
}) {
  // Contract note: `UncertainReviewField` carries NO extracted value — the server never
  // sends a low-confidence guess to the client (uncertain-ocr.feature: "no uncertain
  // value is silently accepted as verified"). Every field here starts genuinely empty;
  // the customer types it or retakes the photo.
  const [values, setValues] = useState<Record<string, string>>({});
  const allFilled =
    uncertainFields.length > 0 &&
    uncertainFields.every(
      (f) => (values[f.field_path] ?? "").trim().length > 0,
    );

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (allFilled) onConfirmed?.(values);
      }}
    >
      <p className="voa-review-hint" role="status">
        {COPY_LOW_CONFIDENCE_INSTRUCTION}
      </p>
      {uncertainFields.map((field) => (
        <label key={field.field_path} className="flex flex-col gap-1 text-sm">
          <span className="font-medium" style={{ color: "var(--tx-pure)" }}>
            {fieldLabel(field.field_path)}
          </span>
          <input
            type="text"
            autoComplete="off"
            spellCheck={false}
            required
            placeholder={
              field.field_path === "passport_expiry_date"
                ? "YYYY-MM-DD"
                : "Enter this field"
            }
            value={values[field.field_path] ?? ""}
            onChange={(e) =>
              setValues((v) => ({ ...v, [field.field_path]: e.target.value }))
            }
            className="rounded-md border px-3 py-2"
            style={FIELD}
          />
        </label>
      ))}
      <div className="voa-review-actions">
        <button
          type="submit"
          disabled={!allFilled}
          className="rounded-md px-4 py-3 text-sm font-medium disabled:opacity-50"
          style={PRIMARY}
        >
          Confirm and continue
        </button>
        <button
          type="button"
          onClick={onRetake}
          className="rounded-md border px-4 py-3 text-sm font-medium"
          style={SECONDARY}
        >
          Retake photo instead
        </button>
      </div>
    </form>
  );
}
