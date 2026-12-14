"use client";

import React, { useState, useEffect } from "react";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Loader2, AlertCircle } from "lucide-react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { logger } from "@/lib/logger";
import * as partnersApi from "@/lib/api/partners/partners";
import { commissionValueError } from "@/lib/api/partners/commission-value";
import type {
  Partner,
  UpdatePartnerBody,
  TaxWithholdingCategory,
} from "@/lib/api/partners/partners";

/** Dashboard panel recipe — mirrors the day/dark-aware Kita surfaces. */
const PANEL: React.CSSProperties = {
  background: "var(--bz-card)",
  borderColor: "var(--bz-border)",
};

/** Form controls on the panel surface. */
const INPUT_STYLE: React.CSSProperties = {
  background: "var(--bz-surface)",
  borderColor: "var(--bz-border)",
  color: "var(--bz-text-1)",
};

type FormSection = "profile" | "fiscal" | "payment" | "commission";

const SECTION_LABELS: Record<FormSection, string> = {
  profile: "Profile",
  fiscal: "Fiscal",
  payment: "Payment",
  commission: "Commission",
};

interface EditFormState {
  full_name: string;
  phone: string;
  company_name: string;
  work_role: string;
  // CRIT-8: was 'tax_id', backend expects 'npwp'
  npwp: string;
  bank_name: string;
  bank_account_number: string;
  // CRIT-8: was 'bank_account_name', backend expects 'bank_account_holder'
  bank_account_holder: string;
  tax_withholding_category: TaxWithholdingCategory;
  // CRIT-8: commission_tier replaced by default_commission_type + default_commission_value
  default_commission_type: "percentage" | "flat";
  default_commission_value: string;
}

function FieldGroup({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-1">
      <label className="block text-sm font-medium text-[var(--bz-text-1)]">
        {label}
      </label>
      {children}
    </div>
  );
}

function Input({
  value,
  onChange,
  placeholder,
  type = "text",
  error,
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  type?: string;
  error?: string;
}) {
  return (
    <div>
      <input
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="w-full px-3 py-2 border rounded-lg text-sm placeholder:text-[var(--bz-text-3)] focus:outline-none focus:border-[var(--bz-accent)]"
        style={{
          ...INPUT_STYLE,
          // inline wins over the focus class; error rim must live here
          ...(error ? { borderColor: "var(--state-danger)" } : {}),
        }}
      />
      {error && (
        <p className="text-xs text-[var(--state-danger)] mt-1">{error}</p>
      )}
    </div>
  );
}

function partnerToFormState(partner: Partner): EditFormState {
  return {
    full_name: partner.full_name,
    phone: partner.phone || "",
    company_name: partner.company_name || "",
    work_role: partner.work_role || "",
    // CRIT-8: backend field is 'npwp'
    npwp: partner.npwp || "",
    bank_name: partner.bank_name || "",
    bank_account_number: partner.bank_account_number || "",
    // CRIT-8: backend field is 'bank_account_holder'
    bank_account_holder: partner.bank_account_holder || "",
    tax_withholding_category: partner.tax_withholding_category,
    // CRIT-8: commission fields from backend
    default_commission_type: partner.default_commission_type || "percentage",
    // No silent default: a partner without a value loads as empty, and an
    // empty value is refused at save time, never defaulted to 10.
    default_commission_value:
      partner.default_commission_value != null
        ? String(partner.default_commission_value)
        : "",
  };
}

export default function EditPartnerPage() {
  const params = useParams();
  const router = useRouter();
  const { success: toastSuccess, error: toastError } = useToast();

  // CRIT-8: partner IDs are UUIDs (strings)
  const partnerId = params?.id ? String(params.id) : "";
  const [partner, setPartner] = useState<Partner | null>(null);
  const [form, setForm] = useState<EditFormState | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [commissionError, setCommissionError] = useState<string | null>(null);
  const [activeSection, setActiveSection] = useState<FormSection>("profile");

  useEffect(() => {
    const load = async () => {
      try {
        const data = await partnersApi.getPartner(partnerId);
        setPartner(data);
        setForm(partnerToFormState(data));
      } catch (err) {
        logger.error(
          "Failed to load partner for edit",
          { component: "EditPartnerPage" },
          err as Error,
        );
        setError("Failed to load partner data.");
      } finally {
        setIsLoading(false);
      }
    };
    load();
  }, [partnerId]);

  const setField = <K extends keyof EditFormState>(
    key: K,
    value: EditFormState[K],
  ) => {
    setForm((prev) => (prev ? { ...prev, [key]: value } : prev));
  };

  // The commission pair as loaded: the save compares against these, so a
  // commission the operator did not touch is not rewritten.
  const initialCommissionType: "percentage" | "flat" =
    partner?.default_commission_type || "percentage";
  const initialCommissionValue =
    partner?.default_commission_value != null
      ? String(partner.default_commission_value)
      : "";

  const handleCommissionTypeChange = (next: "percentage" | "flat") => {
    setForm((prev) =>
      prev
        ? {
            ...prev,
            default_commission_type: next,
            // A new type makes the old number meaningless (10% is not IDR 10):
            // clear it so the operator re-enters the value for the new type.
            // Switching back restores the loaded value.
            default_commission_value:
              next === initialCommissionType ? initialCommissionValue : "",
          }
        : prev,
    );
    setCommissionError(null);
  };

  const handleCommissionValueChange = (v: string) => {
    setField("default_commission_value", v);
    setCommissionError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form) return;

    // Commission fields are sent only when the operator changed them: the
    // backend treats a missing field as unchanged. When one changed, the value
    // must be present and in range — an emptied box is refused, never omitted.
    const typeChanged = form.default_commission_type !== initialCommissionType;
    const valueChanged =
      form.default_commission_value.trim() !== initialCommissionValue;
    if (typeChanged || valueChanged) {
      const problem = commissionValueError(
        form.default_commission_type,
        form.default_commission_value,
      );
      if (problem) {
        setCommissionError(problem);
        setActiveSection("commission");
        toastError("Please fix the commission value before saving");
        return;
      }
    }

    setIsSubmitting(true);
    try {
      // CRIT-8: field names aligned to backend PartnerUpdate model.
      // A field left empty is sent as null: that is how the backend empties it. Left
      // out of the body, the old value (a retired bank account) would stay.
      const body: UpdatePartnerBody = {
        full_name: form.full_name.trim(),
        phone: form.phone.trim() || null,
        company_name: form.company_name.trim() || null,
        work_role: form.work_role.trim() || null,
        npwp: form.npwp.trim() || null,
        bank_name: form.bank_name.trim() || null,
        bank_account_number: form.bank_account_number.trim() || null,
        bank_account_holder: form.bank_account_holder.trim() || null,
        tax_withholding_category: form.tax_withholding_category,
      };
      // Type and value travel together: a value sent alone would be read
      // under whatever type the record holds now, which may have changed
      // since this form was opened.
      if (typeChanged || valueChanged) {
        body.default_commission_type = form.default_commission_type;
        body.default_commission_value = parseFloat(
          form.default_commission_value,
        );
      }

      await partnersApi.updatePartner(partnerId, body);
      toastSuccess("Partner updated");
      router.push(`/partners/${partnerId}`);
    } catch (err) {
      logger.error(
        "Failed to update partner",
        { component: "EditPartnerPage" },
        err as Error,
      );
      toastError("Failed to update partner. Please try again.");
    } finally {
      setIsSubmitting(false);
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-32">
        <Loader2 size={32} className="animate-spin text-[var(--bz-accent)]" />
      </div>
    );
  }

  if (error || !form) {
    return (
      <div className="flex flex-col items-center gap-4 py-16">
        <AlertCircle size={32} className="text-[var(--state-danger)]" />
        <p className="text-[var(--bz-text-2)]">
          {error || "Partner not found"}
        </p>
      </div>
    );
  }

  return (
    <div className="max-w-2xl mx-auto space-y-6">
      {/* Header */}
      <div className="flex items-center gap-4">
        <Link href={`/partners/${partnerId}`}>
          <Button
            variant="ghost"
            size="sm"
            className="text-[var(--bz-text-2)] hover:text-[var(--bz-text-1)]"
          >
            <ArrowLeft size={16} className="mr-1" />
            Back
          </Button>
        </Link>
        <div>
          <h1 className="text-xl font-bold text-[var(--bz-text-1)]">
            Edit Partner
          </h1>
          {partner && (
            <p className="text-sm text-[var(--bz-text-3)]">
              {partner.full_name}
            </p>
          )}
        </div>
      </div>

      <form onSubmit={handleSubmit} className="space-y-6">
        {/* Section Tabs */}
        <div className="flex gap-1 border rounded-xl p-1" style={PANEL}>
          {(
            ["profile", "fiscal", "payment", "commission"] as FormSection[]
          ).map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setActiveSection(s)}
              className={`px-4 py-2 text-sm font-medium rounded-lg transition-colors ${
                activeSection === s
                  ? "bg-[var(--surface-selected)] text-[var(--bz-text-1)]"
                  : "text-[var(--bz-text-2)] hover:text-[var(--bz-text-1)] hover:bg-[var(--bz-glass-rim)]"
              }`}
            >
              {SECTION_LABELS[s]}
            </button>
          ))}
        </div>

        <div className="border rounded-xl p-6 space-y-4" style={PANEL}>
          {/* Profile */}
          {activeSection === "profile" && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <FieldGroup label="Full Name">
                <Input
                  value={form.full_name}
                  onChange={(v) => setField("full_name", v)}
                  placeholder="Full legal name"
                />
              </FieldGroup>
              <FieldGroup label="Phone">
                <Input
                  value={form.phone}
                  onChange={(v) => setField("phone", v)}
                  placeholder="+62 8xx xxxx xxxx"
                />
              </FieldGroup>
              <FieldGroup label="Company Name">
                <Input
                  value={form.company_name}
                  onChange={(v) => setField("company_name", v)}
                  placeholder="Company or agency"
                />
              </FieldGroup>
              <FieldGroup label="Work Role">
                <Input
                  value={form.work_role}
                  onChange={(v) => setField("work_role", v)}
                  placeholder="e.g. Real Estate Agent"
                />
              </FieldGroup>
            </div>
          )}

          {/* Fiscal */}
          {activeSection === "fiscal" && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {/* CRIT-8: was 'tax_id', backend field is 'npwp' */}
              <FieldGroup label="NPWP (Tax ID)">
                <Input
                  value={form.npwp}
                  onChange={(v) => setField("npwp", v)}
                  placeholder="XX.XXX.XXX.X-XXX.XXX"
                />
              </FieldGroup>
              <FieldGroup label="Tax Withholding Category">
                <select
                  value={form.tax_withholding_category}
                  onChange={(e) =>
                    setField(
                      "tax_withholding_category",
                      e.target.value as TaxWithholdingCategory,
                    )
                  }
                  className="w-full px-3 py-2 border rounded-lg text-sm focus:outline-none focus:border-[var(--bz-accent)]"
                  style={INPUT_STYLE}
                >
                  {/* CRIT-8: aligned to backend enum (pph21/pph23) */}
                  <option value="tbd">TBD (not yet determined)</option>
                  <option value="pph21">PPh 21 (withheld)</option>
                  <option value="pph23">PPh 23 (withheld)</option>
                  <option value="exempt">Exempt</option>
                </select>
              </FieldGroup>
            </div>
          )}

          {/* Payment */}
          {activeSection === "payment" && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <FieldGroup label="Bank Name">
                <Input
                  value={form.bank_name}
                  onChange={(v) => setField("bank_name", v)}
                  placeholder="e.g. BCA, Mandiri"
                />
              </FieldGroup>
              <FieldGroup label="Account Number">
                <Input
                  value={form.bank_account_number}
                  onChange={(v) => setField("bank_account_number", v)}
                  placeholder="Account number"
                />
              </FieldGroup>
              {/* CRIT-8: was 'bank_account_name', backend field is 'bank_account_holder' */}
              <FieldGroup label="Account Holder Name">
                <Input
                  value={form.bank_account_holder}
                  onChange={(v) => setField("bank_account_holder", v)}
                  placeholder="Name on account"
                />
              </FieldGroup>
            </div>
          )}

          {/* Commission — CRIT-8: commission_tier replaced by default_commission_type + value */}
          {activeSection === "commission" && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <FieldGroup label="Commission Type">
                <select
                  value={form.default_commission_type}
                  onChange={(e) =>
                    handleCommissionTypeChange(
                      e.target.value as "percentage" | "flat",
                    )
                  }
                  className="w-full px-3 py-2 border rounded-lg text-sm focus:outline-none focus:border-[var(--bz-accent)]"
                  style={INPUT_STYLE}
                >
                  <option value="percentage">Percentage (%)</option>
                  <option value="flat">Flat (IDR)</option>
                </select>
              </FieldGroup>
              <FieldGroup
                label={
                  form.default_commission_type === "percentage"
                    ? "Commission Rate (%)"
                    : "Commission Amount (IDR)"
                }
              >
                <Input
                  value={form.default_commission_value}
                  onChange={handleCommissionValueChange}
                  type="number"
                  placeholder={
                    form.default_commission_type === "percentage"
                      ? "e.g. 10"
                      : "e.g. 500000"
                  }
                  error={commissionError ?? undefined}
                />
              </FieldGroup>
            </div>
          )}
        </div>

        {/* Actions */}
        <div className="flex items-center justify-between">
          <Link href={`/partners/${partnerId}`}>
            <Button type="button" variant="outline">
              Cancel
            </Button>
          </Link>
          <Button type="submit" disabled={isSubmitting}>
            {isSubmitting ? (
              <>
                <Loader2 size={14} className="mr-2 animate-spin" />
                Saving…
              </>
            ) : (
              "Save Changes"
            )}
          </Button>
        </div>
      </form>
    </div>
  );
}
