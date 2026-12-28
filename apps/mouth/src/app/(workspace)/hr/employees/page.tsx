"use client";

import React, { useEffect, useState, useCallback, useMemo } from "react";
import { Users, Plus, X, Shield, ShieldAlert, ChevronDown } from "lucide-react";
import { toast } from "sonner";
import * as hrApi from "@/lib/api/hr/hr";
import { isNonHumanRole, useTeamMembers } from "@/hooks/useTeamMembers";
import { useHrCapabilities } from "@/lib/hr/use-hr-capabilities";
import type { HREmployee, EmployeeCreatePayload, PTKPStatus } from "@/types/hr";
import { Money } from "@balizero/core";

const PTKP_OPTIONS: PTKPStatus[] = [
  "TK/0",
  "TK/1",
  "TK/2",
  "TK/3",
  "K/0",
  "K/1",
  "K/2",
  "K/3",
];

/** Dashboard panel recipe — mirrors the day/dark-aware Kita surfaces. */
const PANEL: React.CSSProperties = {
  background: "var(--bz-card)",
  borderColor: "var(--bz-border)",
};

/** Inline danger strip (load error, form error). */
const DANGER_STRIP: React.CSSProperties = {
  background: "color-mix(in srgb, var(--state-danger) 12%, transparent)",
  borderColor: "color-mix(in srgb, var(--state-danger) 30%, transparent)",
  color: "var(--state-danger)",
};

const INPUT_STYLE: React.CSSProperties = {
  background: "var(--bz-surface)",
  borderColor: "var(--bz-border)",
  color: "var(--bz-text-1)",
};

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("id-ID", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

const INITIAL_FORM: EmployeeCreatePayload = {
  team_member_id: "",
  hire_date: "",
  base_salary_idr: 0,
  bank_name: "",
  bank_account: "",
  bank_account_holder: "",
  npwp: "",
  ptkp_status: "TK/0",
  bpjs_kesehatan_number: "",
  bpjs_ketenagakerjaan_number: "",
  notes: "",
};

type TeamMemberOption = {
  id: string | null;
  email: string;
  full_name: string | null;
  role: string | null;
};

const OPTIONAL_TEXT_FIELDS = [
  "bank_name",
  "bank_account",
  "bank_account_holder",
  "npwp",
  "bpjs_kesehatan_number",
  "bpjs_ketenagakerjaan_number",
  "notes",
] as const;

/** The form filled with what is stored for a person who already has a record. */
function formFromRecord(record: HREmployee): EmployeeCreatePayload {
  return {
    team_member_id: record.team_member_id,
    hire_date: (record.hire_date ?? "").slice(0, 10),
    base_salary_idr: record.base_salary_idr ?? 0,
    bank_name: record.bank_name ?? "",
    bank_account: record.bank_account ?? "",
    bank_account_holder: record.bank_account_holder ?? "",
    npwp: record.npwp ?? "",
    ptkp_status: record.ptkp_status ?? "TK/0",
    bpjs_kesehatan_number: record.bpjs_kesehatan_number ?? "",
    bpjs_ketenagakerjaan_number: record.bpjs_ketenagakerjaan_number ?? "",
    notes: record.notes ?? "",
  };
}

export default function EmployeesPage() {
  // Same rule as the People card edit (STAFF_CARD.md C11): only `hr_card_write` creates or
  // changes a record here; the server refuses everyone else with a 403 anyway.
  const canWrite = useHrCapabilities().capabilities.hr_card_write;
  const [employees, setEmployees] = useState<HREmployee[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [form, setForm] = useState<EmployeeCreatePayload>({ ...INITIAL_FORM });
  const { data: rawTeamMembers = [], isLoading: loadingTeam } =
    useTeamMembers();
  // This is the HR employee-record form: an admin picking from this list is
  // creating a payroll/PKWTT record for whoever is selected. It must exclude
  // clients AND service accounts (e.g. the "monitoring" healthcheck probe) —
  // neither should ever get an HR record. Previously unfiltered entirely.
  //
  // The roster API answers a non-leadership caller with their own department
  // only, so the accountant (an HR writer) could not pick anyone else to edit.
  // The active people in the table below are already theirs to read: offer them too.
  const teamMembers = useMemo(() => {
    const byId = new Map<string, TeamMemberOption>();
    for (const m of rawTeamMembers) {
      byId.set(m.id ?? m.email, m);
    }
    for (const e of employees) {
      if (e.is_active && !byId.has(e.team_member_id)) {
        byId.set(e.team_member_id, {
          id: e.team_member_id,
          email: e.email,
          full_name: e.full_name,
          role: e.role,
        });
      }
    }
    return Array.from(byId.values())
      .filter((m) => !isNonHumanRole(m.role))
      .sort((a, b) =>
        (a.full_name ?? a.email).localeCompare(b.full_name ?? b.email),
      );
  }, [rawTeamMembers, employees]);

  const fetchEmployees = useCallback(async () => {
    try {
      setError(null);
      const data = await hrApi.listEmployees({ includeInactive: true });
      setEmployees(data.employees || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load employees");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchEmployees();
  }, [fetchEmployees]);

  // The save sends every field of the form and the server stores what it receives.
  // For a person who already has a record the form therefore starts from what is
  // stored: saved untouched it changes nothing, where the blanks of an empty form
  // would replace their bank, tax and BPJS data.
  // The list carries inactive records too, so the form can find and prefill them;
  // the table and the counter show active people only, as before.
  const activeEmployees = useMemo(
    () => employees.filter((e) => e.is_active),
    [employees],
  );
  const existingRecord = useMemo(
    () => employees.find((e) => e.team_member_id === form.team_member_id),
    [employees, form.team_member_id],
  );

  const handleMemberChange = (teamMemberId: string) => {
    const record = employees.find((e) => e.team_member_id === teamMemberId);
    setForm((prev) => {
      if (record) return formFromRecord(record);
      // Leaving a person whose stored data filled the form: none of it follows.
      const leavingRecord = employees.some(
        (e) => e.team_member_id === prev.team_member_id,
      );
      return leavingRecord
        ? { ...INITIAL_FORM, team_member_id: teamMemberId }
        : { ...prev, team_member_id: teamMemberId };
    });
  };

  const handleFieldChange = (
    field: keyof EmployeeCreatePayload,
    value: string | number,
  ) => {
    setForm((prev) => ({ ...prev, [field]: value }));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (
      !form.team_member_id.trim() ||
      !form.hire_date ||
      !form.base_salary_idr
    ) {
      setFormError("Team member ID, hire date, and base salary are required.");
      return;
    }
    setSubmitting(true);
    setFormError(null);
    try {
      const payload: EmployeeCreatePayload = {
        ...form,
        base_salary_idr: Number(form.base_salary_idr),
      };
      if (existingRecord) {
        // A value stored as empty stays empty: the blank the form shows for it is not sent.
        for (const field of OPTIONAL_TEXT_FIELDS) {
          if (payload[field] === "" && existingRecord[field] == null) {
            delete payload[field];
          }
        }
      }
      const result = await hrApi.upsertEmployee(payload);
      // The save answer is the bare stored row (no name, e-mail, role, department,
      // payroll flag): the table needs the joined list, so read it again.
      // A failed refresh must not turn a saved record into the page-level error
      // screen: keep the rows already shown and say the list is stale.
      let refreshed = true;
      try {
        const data = await hrApi.listEmployees({ includeInactive: true });
        setEmployees(data.employees || []);
      } catch {
        refreshed = false;
      }
      toast.success("Employee saved successfully");
      if (!refreshed) {
        toast.error(
          "Saved. The list could not be refreshed; reload the page to see the latest.",
        );
      }
      setForm({ ...INITIAL_FORM });
      setShowForm(false);
    } catch (err) {
      setFormError(
        err instanceof Error ? err.message : "Failed to save employee",
      );
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-4">
        <h1
          className="text-2xl font-bold"
          style={{ color: "var(--bz-text-1)" }}
        >
          Employees
        </h1>
        <div className="animate-pulse space-y-3">
          {[...Array(5)].map((_, i) => (
            <div key={i} className="h-16 rounded-lg" style={PANEL} />
          ))}
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="space-y-4">
        <h1
          className="text-2xl font-bold"
          style={{ color: "var(--bz-text-1)" }}
        >
          Employees
        </h1>
        <div className="border rounded-xl p-6" style={DANGER_STRIP}>
          {error}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1
          className="text-2xl font-bold"
          style={{ color: "var(--bz-text-1)" }}
        >
          Employees
        </h1>
        <div className="flex items-center gap-4">
          <div
            className="flex items-center gap-2 text-sm"
            style={{ color: "var(--bz-text-2)" }}
          >
            <Users size={16} />
            {activeEmployees.length} total
          </div>
          {canWrite && (
            <button
              onClick={() => setShowForm(!showForm)}
              className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[var(--bz-accent)]/10 text-[var(--bz-accent)] hover:bg-[var(--bz-accent)]/20 text-sm transition-colors"
            >
              {showForm ? <X size={16} /> : <Plus size={16} />}
              {showForm ? "Cancel" : "Add Employee"}
            </button>
          )}
        </div>
      </div>

      {canWrite && showForm && (
        <form
          onSubmit={handleSubmit}
          className="border rounded-xl p-5 space-y-4"
          style={{ ...PANEL, borderColor: "var(--bz-border-accent)" }}
        >
          <h2
            className="text-sm font-semibold uppercase tracking-wider"
            style={{ color: "var(--bz-text-1)" }}
          >
            {existingRecord ? "Edit Employee Record" : "New Employee"}
          </h2>
          {existingRecord && (
            <p className="text-xs" style={{ color: "var(--bz-text-2)" }}>
              This person already has a record. The form shows what is stored;
              saving replaces it with what the form shows.
              {!existingRecord.is_active &&
                " This record is inactive. Saving updates its data but does not reactivate it; reactivate it from the person's card."}
            </p>
          )}

          {formError && (
            <div
              className="border rounded-lg px-4 py-2 text-sm"
              style={DANGER_STRIP}
            >
              {formError}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div>
              <label
                htmlFor="hr-employee-team-member"
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Team Member *
              </label>
              <div className="relative">
                <select
                  id="hr-employee-team-member"
                  value={form.team_member_id}
                  onChange={(e) => handleMemberChange(e.target.value)}
                  disabled={loadingTeam}
                  className="w-full appearance-none border rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-[var(--bz-border-accent)]"
                  style={INPUT_STYLE}
                  required
                >
                  <option value="">
                    {loadingTeam ? "Loading..." : "Select team member"}
                  </option>
                  {teamMembers.map((m) => (
                    <option key={m.id ?? m.email} value={m.id ?? ""}>
                      {m.full_name ?? m.email} ({m.role ?? "member"})
                    </option>
                  ))}
                </select>
                <ChevronDown
                  size={14}
                  className="absolute right-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  style={{ color: "var(--bz-text-2)" }}
                />
              </div>
            </div>
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Hire Date *
              </label>
              <input
                type="date"
                value={form.hire_date}
                onChange={(e) => handleFieldChange("hire_date", e.target.value)}
                className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-[var(--bz-border-accent)]"
                style={INPUT_STYLE}
                required
              />
            </div>
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Base Salary (IDR) *
              </label>
              <input
                type="number"
                value={form.base_salary_idr || ""}
                onChange={(e) =>
                  handleFieldChange("base_salary_idr", Number(e.target.value))
                }
                placeholder="5000000"
                className="w-full border rounded-lg px-3 py-2 text-sm placeholder:text-[var(--bz-text-3)] focus:outline-none focus:border-[var(--bz-border-accent)]"
                style={INPUT_STYLE}
                min={0}
                required
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Bank Name
              </label>
              <input
                type="text"
                value={form.bank_name || ""}
                onChange={(e) => handleFieldChange("bank_name", e.target.value)}
                placeholder="e.g. BCA, Mandiri"
                className="w-full border rounded-lg px-3 py-2 text-sm placeholder:text-[var(--bz-text-3)] focus:outline-none focus:border-[var(--bz-border-accent)]"
                style={INPUT_STYLE}
              />
            </div>
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Bank Account
              </label>
              <input
                type="text"
                value={form.bank_account || ""}
                onChange={(e) =>
                  handleFieldChange("bank_account", e.target.value)
                }
                placeholder="Account number"
                className="w-full border rounded-lg px-3 py-2 text-sm placeholder:text-[var(--bz-text-3)] focus:outline-none focus:border-[var(--bz-border-accent)]"
                style={INPUT_STYLE}
              />
            </div>
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Account Holder
              </label>
              <input
                type="text"
                value={form.bank_account_holder || ""}
                onChange={(e) =>
                  handleFieldChange("bank_account_holder", e.target.value)
                }
                placeholder="Name on account"
                className="w-full border rounded-lg px-3 py-2 text-sm placeholder:text-[var(--bz-text-3)] focus:outline-none focus:border-[var(--bz-border-accent)]"
                style={INPUT_STYLE}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                NPWP
              </label>
              <input
                type="text"
                value={form.npwp || ""}
                onChange={(e) => handleFieldChange("npwp", e.target.value)}
                placeholder="Tax ID number"
                className="w-full border rounded-lg px-3 py-2 text-sm placeholder:text-[var(--bz-text-3)] focus:outline-none focus:border-[var(--bz-border-accent)]"
                style={INPUT_STYLE}
              />
            </div>
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                PTKP Status
              </label>
              <div className="relative">
                <select
                  value={form.ptkp_status || "TK/0"}
                  onChange={(e) =>
                    handleFieldChange("ptkp_status", e.target.value)
                  }
                  className="w-full appearance-none border rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-[var(--bz-border-accent)]"
                  style={INPUT_STYLE}
                >
                  {PTKP_OPTIONS.map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
                <ChevronDown
                  size={14}
                  className="absolute right-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  style={{ color: "var(--bz-text-2)" }}
                />
              </div>
            </div>
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                BPJS Kesehatan
              </label>
              <input
                type="text"
                value={form.bpjs_kesehatan_number || ""}
                onChange={(e) =>
                  handleFieldChange("bpjs_kesehatan_number", e.target.value)
                }
                placeholder="BPJS health number"
                className="w-full border rounded-lg px-3 py-2 text-sm placeholder:text-[var(--bz-text-3)] focus:outline-none focus:border-[var(--bz-border-accent)]"
                style={INPUT_STYLE}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                BPJS Ketenagakerjaan
              </label>
              <input
                type="text"
                value={form.bpjs_ketenagakerjaan_number || ""}
                onChange={(e) =>
                  handleFieldChange(
                    "bpjs_ketenagakerjaan_number",
                    e.target.value,
                  )
                }
                placeholder="BPJS employment number"
                className="w-full border rounded-lg px-3 py-2 text-sm placeholder:text-[var(--bz-text-3)] focus:outline-none focus:border-[var(--bz-border-accent)]"
                style={INPUT_STYLE}
              />
            </div>
            <div className="md:col-span-2">
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Notes
              </label>
              <input
                type="text"
                value={form.notes || ""}
                onChange={(e) => handleFieldChange("notes", e.target.value)}
                placeholder="Optional notes"
                className="w-full border rounded-lg px-3 py-2 text-sm placeholder:text-[var(--bz-text-3)] focus:outline-none focus:border-[var(--bz-border-accent)]"
                style={INPUT_STYLE}
              />
            </div>
          </div>

          <div className="flex justify-end pt-2">
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 rounded-lg bg-[var(--bz-accent)] text-[var(--bz-navy-900)] text-sm font-medium hover:bg-[var(--bz-accent)]/90 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            >
              {submitting ? "Saving..." : "Save Employee"}
            </button>
          </div>
        </form>
      )}

      {activeEmployees.length === 0 ? (
        <div
          className="border rounded-xl p-8 text-center"
          style={{ ...PANEL, color: "var(--bz-text-2)" }}
        >
          No employees registered yet. Click &quot;Add Employee&quot; to get
          started.
        </div>
      ) : (
        <div className="overflow-x-auto border rounded-xl" style={PANEL}>
          <table className="w-full text-sm">
            <thead>
              <tr
                className="text-xs uppercase tracking-wider border-b"
                style={{
                  color: "var(--bz-text-2)",
                  borderColor: "var(--bz-border)",
                }}
              >
                <th className="text-left px-4 py-3">Name</th>
                <th className="text-left px-4 py-3">Email</th>
                <th className="text-left px-4 py-3">Role</th>
                <th className="text-right px-4 py-3">Base Salary</th>
                <th className="text-left px-4 py-3">Hire Date</th>
                <th className="text-center px-4 py-3">BPJS</th>
                <th className="text-center px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody>
              {activeEmployees.map((emp) => {
                const hasBpjs = !!(
                  emp.bpjs_kesehatan_number && emp.bpjs_ketenagakerjaan_number
                );
                return (
                  <tr
                    key={emp.id}
                    className="border-b last:border-0 hover:bg-[var(--surface-raised)] transition-colors"
                    style={{
                      borderColor:
                        "color-mix(in srgb, var(--bz-border) 50%, transparent)",
                    }}
                  >
                    <td
                      className="px-4 py-3 font-medium"
                      style={{ color: "var(--bz-text-1)" }}
                    >
                      {emp.full_name}
                    </td>
                    <td
                      className="px-4 py-3"
                      style={{ color: "var(--bz-text-2)" }}
                    >
                      {emp.email}
                    </td>
                    <td
                      className="px-4 py-3 capitalize"
                      style={{ color: "var(--bz-text-2)" }}
                    >
                      {emp.role}
                    </td>
                    <td className="px-4 py-3 text-right font-medium">
                      <Money
                        value={emp.base_salary_idr}
                        style={{ color: "var(--bz-accent)" }}
                      />
                    </td>
                    <td
                      className="px-4 py-3 tabular-nums"
                      style={{ color: "var(--bz-text-2)" }}
                    >
                      {formatDate(emp.hire_date)}
                    </td>
                    <td className="px-4 py-3 text-center">
                      <div
                        className="flex items-center justify-center gap-1.5"
                        title={hasBpjs ? "BPJS complete" : "BPJS missing"}
                      >
                        {hasBpjs ? (
                          <Shield
                            size={16}
                            style={{ color: "var(--state-success)" }}
                          />
                        ) : (
                          <ShieldAlert
                            size={16}
                            style={{ color: "var(--state-danger)" }}
                          />
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-center">
                      <span
                        className="inline-block text-xs px-2 py-0.5 rounded-full border"
                        style={
                          emp.is_active
                            ? {
                                background:
                                  "color-mix(in srgb, var(--state-success) 12%, transparent)",
                                color: "var(--state-success)",
                                borderColor:
                                  "color-mix(in srgb, var(--state-success) 30%, transparent)",
                              }
                            : {
                                background:
                                  "color-mix(in srgb, var(--bz-text-pure) 6%, transparent)",
                                color: "var(--bz-text-2)",
                                borderColor: "var(--bz-border)",
                              }
                        }
                      >
                        {emp.is_active ? "Active" : "Inactive"}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
