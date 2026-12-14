"use client";

import React, { useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import * as hrApi from "@/lib/api/hr/hr";
import { PracticeTypePicker } from "@/components/hr/practice-type-picker";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import type { BonusPracticeType, HREmployee } from "@/types/hr";
import {
  REASON_MAX,
  validateManualBonus,
  witaToday,
  type ManualBonusDraft,
  type ManualBonusErrors,
} from "./manual-bonus-form";

export const DEPARTMENT_LABEL: Record<string, string> = {
  setup: "Setup",
  tax: "Tax",
  office: "Office",
};
const DEPARTMENT_ORDER = ["setup", "tax", "office"];

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  employees: readonly HREmployee[];
  types: readonly BonusPracticeType[];
  /** Called after the server accepted the bonus, so the page reloads its ledger. */
  onCreated: () => void;
}

const FIELD: React.CSSProperties = {
  background: "var(--bz-surface)",
  borderColor: "var(--bz-border)",
  color: "var(--bz-text-1)",
};

function Err({ id, message }: { id: string; message?: string }) {
  if (!message) return null;
  return (
    <p
      id={id}
      role="alert"
      className="mt-1 text-xs"
      style={{ color: "var(--state-danger)" }}
    >
      {message}
    </p>
  );
}

export function AddBonusDialog({
  open,
  onOpenChange,
  employees,
  types,
  onCreated,
}: Props) {
  const blank = (): ManualBonusDraft => ({
    employeeId: "",
    amount: "",
    reason: "",
    serviceCode: "",
    awardedOn: witaToday(),
  });
  // The typed values live in a ref, never in a controlled `value`: React mirrors a
  // controlled input's value into its DOM attribute, and Sentry's click breadcrumbs
  // serialise attributes. The inputs below are uncontrolled (defaultValue), so a
  // person's amount, reason and date stay out of the markup.
  const draftRef = useRef<ManualBonusDraft>(blank());
  const [serviceCode, setServiceCode] = useState("");
  const [reasonLength, setReasonLength] = useState(0);
  const [formKey, setFormKey] = useState(0);
  const [defaultDate, setDefaultDate] = useState(witaToday);
  const [errors, setErrors] = useState<ManualBonusErrors>({});
  const [saving, setSaving] = useState(false);
  // The same payload keeps its id, so retrying an unconfirmed save cannot add it twice.
  const attempt = useRef<{ key: string; id: string } | null>(null);

  const people = useMemo(() => {
    const groups = new Map<string, HREmployee[]>();
    for (const e of employees) {
      const dep = e.department || "office";
      groups.set(dep, [...(groups.get(dep) ?? []), e]);
    }
    return [...groups.entries()]
      .sort(
        ([a], [b]) =>
          (DEPARTMENT_ORDER.indexOf(a) + 1 || 99) -
          (DEPARTMENT_ORDER.indexOf(b) + 1 || 99),
      )
      .map(([dep, list]) => ({
        dep,
        list: [...list].sort((a, b) =>
          (a.full_name || a.email).localeCompare(b.full_name || b.email),
        ),
      }));
  }, [employees]);

  const set = (patch: Partial<ManualBonusDraft>) => {
    draftRef.current = { ...draftRef.current, ...patch };
  };

  const close = (next: boolean) => {
    if (!next) {
      draftRef.current = blank();
      setServiceCode("");
      setReasonLength(0);
      setFormKey((k) => k + 1);
      setDefaultDate(witaToday());
      setErrors({});
    }
    onOpenChange(next);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const draft = { ...draftRef.current, serviceCode };
    const found = validateManualBonus(draft);
    setErrors(found);
    if (Object.keys(found).length > 0) return;
    setSaving(true);
    try {
      const payload = {
        employee_id: Number(draft.employeeId),
        amount_idr: Number(draft.amount),
        reason: draft.reason.trim(),
        practice_type_code: draft.serviceCode || null,
        awarded_on: draft.awardedOn,
      };
      const key = JSON.stringify(payload);
      if (attempt.current?.key !== key) {
        attempt.current = { key, id: crypto.randomUUID() };
      }
      await hrApi.createManualBonus({
        client_request_id: attempt.current.id,
        ...payload,
      });
      attempt.current = null; // the next bonus gets its own id
      toast.success("Bonus added — waiting for approval");
      close(false);
      onCreated();
    } catch (err) {
      // A 409 of a reused key carries the server's own detail as the message.
      toast.error(err instanceof Error ? err.message : "Failed to add bonus");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent
        className="max-w-md rounded-3xl"
        style={{
          background: "var(--bz-card)",
          borderColor: "var(--bz-border)",
          color: "var(--bz-text-1)",
        }}
      >
        <div className="sentry-block contents" data-sentry-block="">
          <DialogHeader>
            <DialogTitle>Add a bonus</DialogTitle>
            <DialogDescription style={{ color: "var(--bz-text-2)" }}>
              For work that did not go through a completed practice — tax
              services included. It starts as pending, like any bonus.
            </DialogDescription>
          </DialogHeader>

          <form
            key={formKey}
            onSubmit={submit}
            className="space-y-3.5"
            noValidate
          >
            <div>
              <label
                htmlFor="bonus-person"
                className="mb-1 block text-xs font-medium"
              >
                Person
              </label>
              <select
                id="bonus-person"
                defaultValue=""
                onChange={(e) => set({ employeeId: e.target.value })}
                aria-invalid={!!errors.employeeId}
                aria-describedby="bonus-person-err"
                className="w-full rounded-xl border px-3 py-2 text-sm"
                style={FIELD}
              >
                <option value="">Choose a person</option>
                {people.map((g) => (
                  <optgroup
                    key={g.dep}
                    label={DEPARTMENT_LABEL[g.dep] ?? g.dep}
                  >
                    {g.list.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.full_name || p.email}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
              <Err id="bonus-person-err" message={errors.employeeId} />
            </div>

            <div>
              <span className="mb-1 block text-xs font-medium">
                Service{" "}
                <span style={{ color: "var(--bz-text-2)" }}>(optional)</span>
              </span>
              <PracticeTypePicker
                ariaLabel="Service"
                types={types}
                value={serviceCode}
                onChange={setServiceCode}
                placeholder="No specific service"
                clearable
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label
                  htmlFor="bonus-amount"
                  className="mb-1 block text-xs font-medium"
                >
                  Amount (IDR)
                </label>
                <input
                  id="bonus-amount"
                  type="number"
                  min={1}
                  inputMode="numeric"
                  defaultValue=""
                  onChange={(e) => set({ amount: e.target.value })}
                  aria-invalid={!!errors.amount}
                  aria-describedby="bonus-amount-err"
                  placeholder="250000"
                  className="w-full rounded-xl border px-3 py-2 text-sm"
                  style={FIELD}
                />
                <Err id="bonus-amount-err" message={errors.amount} />
              </div>
              <div>
                <label
                  htmlFor="bonus-date"
                  className="mb-1 block text-xs font-medium"
                >
                  Date
                </label>
                <input
                  id="bonus-date"
                  type="date"
                  defaultValue={defaultDate}
                  onChange={(e) => set({ awardedOn: e.target.value })}
                  aria-invalid={!!errors.awardedOn}
                  aria-describedby="bonus-date-err"
                  className="w-full rounded-xl border px-3 py-2 text-sm"
                  style={FIELD}
                />
                <Err id="bonus-date-err" message={errors.awardedOn} />
              </div>
            </div>

            <div>
              <label
                htmlFor="bonus-reason"
                className="mb-1 flex justify-between text-xs font-medium"
              >
                <span>Reason</span>
                <span style={{ color: "var(--bz-text-2)" }}>
                  {reasonLength}/{REASON_MAX}
                </span>
              </label>
              <textarea
                id="bonus-reason"
                rows={3}
                maxLength={REASON_MAX}
                defaultValue=""
                onChange={(e) => {
                  set({ reason: e.target.value });
                  setReasonLength(e.target.value.length);
                }}
                aria-invalid={!!errors.reason}
                aria-describedby="bonus-reason-err"
                placeholder="What was it for?"
                className="w-full resize-none rounded-xl border px-3 py-2 text-sm"
                style={FIELD}
              />
              <Err id="bonus-reason-err" message={errors.reason} />
            </div>

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => close(false)}
                className="rounded-full px-4 py-2 text-sm"
                style={{ color: "var(--bz-text-2)" }}
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="rounded-full bg-[var(--bz-accent)] px-5 py-2 text-sm font-semibold text-[var(--bz-on-warm)] disabled:opacity-50"
              >
                {saving ? "Adding…" : "Add bonus"}
              </button>
            </div>
          </form>
        </div>
      </DialogContent>
    </Dialog>
  );
}
