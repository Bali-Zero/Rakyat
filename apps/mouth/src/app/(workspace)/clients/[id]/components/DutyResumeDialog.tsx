"use client";

import { useEffect, useRef, useState } from "react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { periodLabel, type CompanyDuty } from "@/lib/types/company-duties";

type Company = { company_id: number; company_name: string; active: boolean };

type Props = {
  clientId: number;
  company: Company;
  duty: CompanyDuty;
  onDone: () => void;
  onStale: (message: string) => void;
  onRefresh?: () => void;
  returnFocusTo?: HTMLElement | null;
  onClose: () => void;
};

const UNKNOWN =
  "Could not record the decision. Check the list below before trying again.";

type Failure = {
  message: string;
  renewId: boolean;
  lock?: boolean;
  refresh?: boolean;
};

function errorMessage(error: unknown): Failure {
  if (!(error instanceof ApiError)) return { message: UNKNOWN, renewId: false };
  if (error.status === 401 || error.status === 403)
    return { message: error.message || UNKNOWN, renewId: false };
  if (error.status === 404)
    return {
      message: "You cannot change this duty.",
      renewId: false,
      lock: true,
    };
  if (error.status === 422) {
    return {
      message: "The reason must be 1 to 500 characters.",
      renewId: false,
    };
  }
  if (error.status === 409) {
    const detail = (error.data as { detail?: { code?: unknown } } | undefined)
      ?.detail;
    if (detail?.code === "company_not_found") {
      return {
        message: "This company no longer exists.",
        renewId: false,
        refresh: true,
      };
    }
    return {
      message: error.message,
      renewId: detail?.code === "request_id_reused",
    };
  }
  return { message: UNKNOWN, renewId: false };
}

export function DutyResumeDialog({
  clientId,
  company,
  duty,
  onDone,
  onStale,
  onRefresh,
  returnFocusTo,
  onClose,
}: Props) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [locked, setLocked] = useState(false);
  const requestId = useRef(crypto.randomUUID());
  const submitting = useRef(false);
  const mounted = useRef(true);
  const recorded = useRef(false);
  const stoppedFrom = duty.stopped_from!;
  const helperId = "resume-duty-helper";
  const errorId = "resume-duty-error";
  const trimmed = reason.trim();
  const invalid =
    trimmed.length === 0 || trimmed.length > 500 || reason.includes("\0");

  useEffect(() => () => void (mounted.current = false), []);

  const close = () => {
    if (!busy) onClose();
  };

  const refreshBeforeWrite = async () => {
    const raw = await api.get<unknown>(
      `/api/crm/duties/companies?client_id=${clientId}`,
    );
    const candidate = raw as {
      companies?: Array<{
        company_id?: number;
        active?: boolean;
        duties?: Array<{ duty_key?: string; stopped_from?: string | null }>;
      }>;
    };
    const currentCompany = candidate.companies?.find(
      (item) => item.company_id === company.company_id,
    );
    const currentDuty = currentCompany?.duties?.find(
      (item) => item.duty_key === duty.duty_key,
    );
    if (!currentCompany?.active)
      return "This company is inactive: nothing to resume.";
    if (currentDuty?.stopped_from !== stoppedFrom) {
      return "This duty was already resumed. The list is up to date.";
    }
    return null;
  };

  const submit = async () => {
    if (invalid || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError(null);
    try {
      const stale = await refreshBeforeWrite();
      if (stale) {
        onStale(stale);
        return;
      }
      await api.post<unknown>("/api/crm/duties/decisions", {
        company_id: company.company_id,
        duty_key: duty.duty_key,
        period_key: stoppedFrom,
        decision: "resume",
        reason: trimmed,
        request_id: requestId.current,
      });
      if (mounted.current) {
        recorded.current = true;
        onDone();
        onClose();
      }
    } catch (caught) {
      if (!mounted.current) return;
      const result = errorMessage(caught);
      if (result.renewId) requestId.current = crypto.randomUUID();
      if (result.lock) setLocked(true);
      if (result.refresh) onRefresh?.();
      if (result.message === UNKNOWN) {
        try {
          const stale = await refreshBeforeWrite();
          if (stale) {
            onStale("Resumed.");
            return;
          }
        } catch {
          // The original error is more useful than a failed confirmation read.
        }
      }
      setError(result.message);
    } finally {
      if (mounted.current) setBusy(false);
      submitting.current = false;
    }
  };

  return (
    <Dialog open onOpenChange={(next) => !next && close()}>
      <DialogContent
        aria-busy={busy}
        className="max-h-[calc(100dvh-2rem)] overflow-y-auto"
        onOpenAutoFocus={(event) => event.preventDefault()}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          if (!recorded.current) returnFocusTo?.focus();
        }}
        onEscapeKeyDown={(event) => busy && event.preventDefault()}
        onInteractOutside={(event) => busy && event.preventDefault()}
      >
        <DialogHeader>
          <DialogTitle>Resume this duty?</DialogTitle>
          <DialogDescription className="[overflow-wrap:anywhere]">
            {duty.duty_label} of {company.company_name} is stopped from{" "}
            {periodLabel(stoppedFrom)}. If you resume it, it is proposed again
            from {periodLabel(stoppedFrom)} onward, on the duty desk and on this
            page; periods that already have a practice are not proposed twice.
            The stop stays in the list of decisions. This opens no practice and
            notifies no one.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          <label
            htmlFor="resume-duty-reason"
            className="text-sm text-[var(--tx-secondary)]"
          >
            Why is it resumed?
          </label>
          <Textarea
            id="resume-duty-reason"
            autoFocus
            value={reason}
            disabled={busy}
            aria-invalid={Boolean(error)}
            aria-describedby={error ? `${helperId} ${errorId}` : helperId}
            onChange={(event) => setReason(event.target.value)}
          />
          <p id={helperId} className="text-sm text-[var(--tx-secondary)]">
            Required. Up to 500 characters. Kept with the decision.
          </p>
          {error ? (
            <p
              id={errorId}
              role="alert"
              className="text-sm text-[var(--tx-secondary)]"
            >
              {error}
            </p>
          ) : null}
        </div>
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            disabled={busy}
            onClick={close}
            className="[@media(hover:none)]:min-h-11"
          >
            Cancel
          </Button>
          <Button
            type="button"
            variant="secondary"
            disabled={invalid || busy || locked}
            onClick={submit}
            className="[@media(hover:none)]:min-h-11"
          >
            {busy ? "Resuming…" : "Resume duty"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
