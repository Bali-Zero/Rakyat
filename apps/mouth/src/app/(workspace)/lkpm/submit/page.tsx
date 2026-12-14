"use client";

import React, { useEffect, useRef, useState } from "react";
import { Loader2, Send, ArrowLeft, Search, Building2 } from "lucide-react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { logger } from "@/lib/logger";

// Kategori sesuai format OSS (PerBKPM 5/2025)
// Backend keys: equipment, building, vehicle — each with _domestic/_import
const MODAL_TETAP = [
  {
    key: "building",
    label: "Bangunan / Gedung",
    hint: "Konstruksi, renovasi, pembangunan kantor",
  },
  {
    key: "equipment",
    label: "Mesin / Peralatan",
    hint: "Komputer, mesin, furnitur, perlengkapan kantor",
  },
  {
    key: "vehicle",
    label: "Kendaraan",
    hint: "Mobil, motor, kendaraan operasional",
  },
] as const;

// Kategori tanpa split domestik/impor
const MODAL_TETAP_SINGLE = [
  {
    key: "land",
    label: "Pembelian / Pematangan Tanah",
    hint: "Hak Pakai, HGB, sewa tanah",
  },
  {
    key: "other",
    label: "Lain-lain",
    hint: "Biaya pra-operasional, perizinan, studi kelayakan",
  },
] as const;

const QUARTERS = ["Q1", "Q2", "Q3", "Q4"] as const;

const formatAmount = (n: number) =>
  n > 0 ? new Intl.NumberFormat("id-ID").format(n) : "";

const AMOUNT_DECIMAL_MESSAGE = "Whole rupiah only: remove the decimal part";
const AMOUNT_INVALID_MESSAGE =
  "Enter a whole rupiah amount, e.g. 1500000 or 1.500.000";
const WORKER_DECIMAL_MESSAGE = "Whole numbers only: remove the decimal part";
const WORKER_INVALID_MESSAGE = "Enter a whole number of workers";

const digitsOf = (s: string) => s.replace(/\D/g, "");

// LKPM amounts are whole rupiah (backend LKPMClientSubmission declares every
// amount field as int) and end up in a client's official government report, so
// a refused input is fine and a guessed amount is not. Accepted: digits with an
// optional "Rp"/"IDR" marker (any case, before or after) and thousands
// separators that are all dots or all commas, every group after the first
// exactly 3 digits. Everything else — a decimal part of any length, an
// exponent, trailing text or punctuation, parentheses, a minus sign, mixed
// separators, internal whitespace, a value above Number.MAX_SAFE_INTEGER — is
// refused: the field keeps its value and shows why.
type ParsedAmount =
  | { ok: true; amount: number }
  | { ok: false; message: string };

const parseWholeRupiah = (raw: string): ParsedAmount => {
  let text = raw.trim();
  const prefix = /^(?:rp|idr)\s?/i.exec(text);
  if (prefix) {
    text = text.slice(prefix[0].length);
  } else {
    const suffix = /\s?(?:rp|idr)$/i.exec(text);
    if (suffix) text = text.slice(0, text.length - suffix[0].length);
  }
  text = text.trim();
  if (text === "" || !/^[\d.,]+$/.test(text)) {
    return { ok: false, message: AMOUNT_INVALID_MESSAGE };
  }
  if (/^(?:\d{1,3}(?:[.,]\d{3})*|\d+)[.,]\d{1,2}$/.test(text)) {
    return { ok: false, message: AMOUNT_DECIMAL_MESSAGE };
  }
  let digits: string | null = null;
  if (/^\d+$/.test(text)) digits = text;
  else if (/^\d{1,3}(?:\.\d{3})+$/.test(text)) digits = text.replace(/\./g, "");
  else if (/^\d{1,3}(?:,\d{3})+$/.test(text)) digits = text.replace(/,/g, "");
  if (digits === null) return { ok: false, message: AMOUNT_INVALID_MESSAGE };
  const amount = Number(digits);
  if (!Number.isSafeInteger(amount)) {
    return { ok: false, message: AMOUNT_INVALID_MESSAGE };
  }
  return { ok: true, amount };
};

type AmountEdit = { text: string } | { message: string };

const amountFromDigits = (digits: string): AmountEdit => {
  const amount = Number(digits);
  return Number.isSafeInteger(amount)
    ? { text: formatAmount(amount) }
    : { message: AMOUNT_INVALID_MESSAGE };
};

// The display text is always canonical (digits grouped by dots) or empty, so a
// typed digit lands right after the previous text.
const isSingleDigitInsertion = (raw: string, prev: string) => {
  if (raw.length !== prev.length + 1) return false;
  let i = 0;
  while (i < prev.length && raw[i] === prev[i]) i += 1;
  return /\d/.test(raw[i]) && raw.slice(i + 1) === prev.slice(i);
};

// One edit of an amount field, as the next display text or a refusal message.
// No decimal part is ever displayed, so a deletion or a mid-number edit works
// on the displayed digits only: Backspace on "1.500.000" means "150.000".
const parseAmountEdit = (raw: string, prevText: string): AmountEdit => {
  if (raw.trim() === "") return { text: "" };
  const displayish = /^[\d.,]*$/.test(raw);
  if (displayish && digitsOf(raw).length < digitsOf(prevText).length) {
    const digits = digitsOf(raw);
    return digits === "" ? { text: "" } : amountFromDigits(digits);
  }
  if (isSingleDigitInsertion(raw, prevText)) {
    return amountFromDigits(digitsOf(raw));
  }
  const parsed = parseWholeRupiah(raw);
  return parsed.ok
    ? { text: formatAmount(parsed.amount) }
    : { message: parsed.message };
};

const parseWorkerCount = (
  raw: string,
): { ok: true; count: number } | { ok: false; message: string } => {
  if (/^\d+$/.test(raw)) {
    const count = Number(raw);
    return Number.isSafeInteger(count)
      ? { ok: true, count }
      : { ok: false, message: WORKER_INVALID_MESSAGE };
  }
  return /^\d+[.,]\d+$/.test(raw)
    ? { ok: false, message: WORKER_DECIMAL_MESSAGE }
    : { ok: false, message: WORKER_INVALID_MESSAGE };
};

interface CRMCompany {
  id: number;
  company_name: string;
  company_type?: string;
  nib?: string;
  npwp_company?: string;
  status?: string;
  associates_count?: number;
}

export default function WorkspaceLKPMSubmitPage() {
  const router = useRouter();
  const { error, success } = useToast();
  const searchRef = useRef<HTMLDivElement>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Company selection
  const [companies, setCompanies] = useState<CRMCompany[]>([]);
  const [selectedCompany, setSelectedCompany] = useState<CRMCompany | null>(
    null,
  );
  const [companySearch, setCompanySearch] = useState("");
  const [isSearchingCompanies, setIsSearchingCompanies] = useState(false);
  const [showCompanyDropdown, setShowCompanyDropdown] = useState(false);
  const [resolvingClient, setResolvingClient] = useState(false);

  // Period
  const currentYear = new Date().getFullYear();
  const [quarter, setQuarter] = useState<string>(QUARTERS[0]);
  const [year, setYear] = useState<number>(currentYear);

  // Investment data — flat keys matching backend LKPMClientSubmission. The
  // fields keep their canonical display text (accepted edits only, so it never
  // holds a decimal part); the submitted integers are the displayed digits.
  const [investmentText, setInvestmentText] = useState<Record<string, string>>(
    {},
  );
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const amountFromDisplay = (text: string) => {
    const digits = digitsOf(text);
    return digits === "" ? 0 : Number(digits);
  };
  const investment: Record<string, number> = Object.fromEntries(
    [
      "equipment_domestic",
      "equipment_import",
      "building_domestic",
      "building_import",
      "vehicle_domestic",
      "vehicle_import",
      "land",
      "working_capital",
      "other",
    ].map((field) => [field, amountFromDisplay(investmentText[field] ?? "")]),
  );

  const [tki, setTki] = useState(0);
  const [tka, setTka] = useState(0);
  const [revenueQuarterlyText, setRevenueQuarterlyText] = useState("");
  const [revenueAnnualText, setRevenueAnnualText] = useState("");
  const revenueQuarterly = amountFromDisplay(revenueQuarterlyText);
  const revenueAnnual = amountFromDisplay(revenueAnnualText);
  const [obstacles, setObstacles] = useState("");
  const [plans, setPlans] = useState("");

  // Debounced company search
  useEffect(() => {
    const searchCompanies = async () => {
      if (!companySearch.trim()) {
        setCompanies([]);
        return;
      }
      setIsSearchingCompanies(true);
      try {
        const results = await api.get<CRMCompany[]>(
          `/api/crm/companies?search=${encodeURIComponent(companySearch)}&limit=20`,
        );
        setCompanies(results);
      } catch (err) {
        logger.error("Failed to search companies for LKPM", {}, err as Error);
      } finally {
        setIsSearchingCompanies(false);
      }
    };

    const debounce = setTimeout(searchCompanies, 300);
    return () => clearTimeout(debounce);
  }, [companySearch]);

  // Close dropdown on outside click or Escape
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (searchRef.current && !searchRef.current.contains(e.target as Node)) {
        setShowCompanyDropdown(false);
      }
    };
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowCompanyDropdown(false);
    };
    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleEscape);
    };
  }, []);

  const setFieldError = (field: string, message: string) =>
    setFieldErrors((prev) => ({ ...prev, [field]: message }));
  const clearFieldError = (field: string) =>
    setFieldErrors((prev) => {
      if (!(field in prev)) return prev;
      const next = { ...prev };
      delete next[field];
      return next;
    });

  const updateInvestment = (field: string, value: string) => {
    const next = parseAmountEdit(value, investmentText[field] ?? "");
    if ("message" in next) {
      setFieldError(field, next.message);
      return;
    }
    clearFieldError(field);
    setInvestmentText((prev) => ({ ...prev, [field]: next.text }));
  };

  const updateRevenue = (
    value: string,
    field: "revenueQuarterly" | "revenueAnnual",
  ) => {
    const prevText =
      field === "revenueQuarterly" ? revenueQuarterlyText : revenueAnnualText;
    const setText =
      field === "revenueQuarterly"
        ? setRevenueQuarterlyText
        : setRevenueAnnualText;
    const next = parseAmountEdit(value, prevText);
    if ("message" in next) {
      setFieldError(field, next.message);
      return;
    }
    clearFieldError(field);
    setText(next.text);
  };

  const handleInvestmentPaste = (
    field: string,
    e: React.ClipboardEvent<HTMLInputElement>,
  ) => {
    e.preventDefault();
    const parsed = parseWholeRupiah(e.clipboardData.getData("text"));
    if (!parsed.ok) {
      setFieldError(field, parsed.message);
      return;
    }
    clearFieldError(field);
    setInvestmentText((prev) => ({
      ...prev,
      [field]: formatAmount(parsed.amount),
    }));
  };

  const handleRevenuePaste = (
    e: React.ClipboardEvent<HTMLInputElement>,
    field: "revenueQuarterly" | "revenueAnnual",
  ) => {
    e.preventDefault();
    const parsed = parseWholeRupiah(e.clipboardData.getData("text"));
    if (!parsed.ok) {
      setFieldError(field, parsed.message);
      return;
    }
    clearFieldError(field);
    (field === "revenueQuarterly"
      ? setRevenueQuarterlyText
      : setRevenueAnnualText)(formatAmount(parsed.amount));
  };

  const updateWorkerCount = (raw: string, field: "tki" | "tka") => {
    const setCount = field === "tki" ? setTki : setTka;
    if (raw === "") {
      clearFieldError(field);
      setCount(0);
      return;
    }
    const parsed = parseWorkerCount(raw);
    if (!parsed.ok) {
      setFieldError(field, parsed.message);
      return;
    }
    clearFieldError(field);
    setCount(parsed.count);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (!selectedCompany) {
      error(
        "Missing Company",
        "Please select a company to submit LKPM data for.",
      );
      return;
    }

    setIsSubmitting(true);
    try {
      // Resolve primary client_id for this company
      setResolvingClient(true);
      const companyDetail = await api.get<{
        id: number;
        associates: Array<{
          client_id: number;
          is_primary: boolean;
          role: string;
        }>;
      }>(`/api/crm/companies/${selectedCompany.id}`);
      setResolvingClient(false);

      const primaryLink =
        companyDetail.associates?.find((a) => a.is_primary) ??
        companyDetail.associates?.[0];

      if (!primaryLink) {
        error(
          "No Client Linked",
          "This company has no linked clients. Please link a client first.",
        );
        setIsSubmitting(false);
        return;
      }

      const result = await api.post<{
        success: boolean;
        draft_id: number;
        quarter: string;
        year: number;
        realized_total: number;
      }>("/api/v1/lkpm/submit-data", {
        client_id: primaryLink.client_id,
        // The company the operator chose. Without it the server picks one of the
        // client's own companies, which need not be this one.
        company_id: selectedCompany.id,
        quarter,
        year,
        // Flat investment fields matching LKPMClientSubmission
        ...investment,
        tki,
        tka,
        quarterly_revenue: revenueQuarterly || 0,
        annual_revenue: revenueAnnual || 0,
        narrative_obstacles: obstacles || undefined,
        narrative_plans: plans || undefined,
      });
      success(
        "Data submitted",
        `Draft created for ${selectedCompany.company_name} — ${result.quarter} ${result.year}`,
      );
      router.push("/lkpm");
    } catch (err) {
      error("Submission failed", "Please check your data and try again");
      logger.error("LKPM workspace submission failed", {}, err as Error);
    } finally {
      setIsSubmitting(false);
      setResolvingClient(false);
    }
  };

  return (
    <div className="space-y-6 animate-in fade-in duration-500">
      {/* Header */}
      <section className="flex items-center gap-3">
        <Link href="/lkpm">
          <ArrowLeft
            className="w-5 h-5"
            style={{ color: "var(--bz-text-2)" }}
          />
        </Link>
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            Submit Data LKPM
          </h1>
          <p style={{ color: "var(--bz-text-2)" }}>
            Input data realisasi investasi triwulanan
          </p>
        </div>
      </section>

      <form onSubmit={handleSubmit} className="space-y-6">
        {/* Company Selection */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        >
          <h2 className="text-lg font-semibold">
            Company <span className="text-[var(--state-danger)]">*</span>
          </h2>

          <div className="relative" ref={searchRef}>
            {selectedCompany ? (
              <div
                className="flex items-center justify-between p-3 rounded-lg border"
                style={{
                  background:
                    "color-mix(in srgb, var(--bz-accent-warm) 10%, transparent)",
                  borderColor:
                    "color-mix(in srgb, var(--bz-accent-warm) 30%, transparent)",
                }}
              >
                <div className="flex items-center gap-3">
                  <div
                    className="w-8 h-8 rounded-full flex items-center justify-center"
                    style={{
                      background:
                        "color-mix(in srgb, var(--bz-accent-warm) 20%, transparent)",
                    }}
                  >
                    <Building2
                      className="w-4 h-4"
                      style={{ color: "var(--bz-accent-warm)" }}
                    />
                  </div>
                  <div>
                    <p className="text-sm font-medium">
                      {selectedCompany.company_name}
                    </p>
                    <p
                      className="text-xs"
                      style={{ color: "var(--bz-text-2)" }}
                    >
                      {[
                        selectedCompany.company_type,
                        selectedCompany.nib
                          ? `NIB: ${selectedCompany.nib}`
                          : null,
                      ]
                        .filter(Boolean)
                        .join(" · ") || "No details"}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedCompany(null);
                    setCompanySearch("");
                  }}
                  className="text-xs px-2 py-1 rounded"
                  style={{ color: "var(--bz-text-2)" }}
                >
                  Change
                </button>
              </div>
            ) : (
              <>
                <Search
                  className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4"
                  style={{ color: "var(--bz-text-2)" }}
                />
                <input
                  type="text"
                  aria-label="Search company by name, NIB, or NPWP"
                  value={companySearch}
                  onChange={(e) => {
                    setCompanySearch(e.target.value);
                    setShowCompanyDropdown(true);
                  }}
                  onFocus={() => setShowCompanyDropdown(true)}
                  placeholder="Search company by name, NIB, or NPWP..."
                  className="w-full rounded-lg border pl-9 pr-3 py-2 text-sm"
                  style={{
                    background: "var(--bz-surface)",
                    borderColor: "var(--bz-border)",
                  }}
                />
                {isSearchingCompanies && (
                  <Loader2
                    className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 animate-spin"
                    style={{ color: "var(--bz-text-2)" }}
                  />
                )}

                {/* Search Results Dropdown */}
                {showCompanyDropdown && companySearch && (
                  <div
                    className="absolute z-10 w-full mt-1 rounded-lg border shadow-lg max-h-60 overflow-y-auto"
                    style={{
                      background: "var(--bz-card)",
                      borderColor: "var(--bz-border)",
                    }}
                  >
                    {companies.length > 0 ? (
                      companies.map((company) => (
                        <button
                          key={company.id}
                          type="button"
                          onClick={() => {
                            setSelectedCompany(company);
                            setShowCompanyDropdown(false);
                          }}
                          className="w-full text-left px-4 py-3 transition-colors flex items-center justify-between border-b last:border-0 hover:bg-[var(--bz-surface)]"
                          style={{ borderColor: "var(--bz-border)" }}
                        >
                          <div>
                            <p className="text-sm font-medium">
                              {company.company_name}
                            </p>
                            <p
                              className="text-xs"
                              style={{ color: "var(--bz-text-2)" }}
                            >
                              {[
                                company.company_type,
                                company.nib ? `NIB: ${company.nib}` : null,
                              ]
                                .filter(Boolean)
                                .join(" · ") || "No details"}
                            </p>
                          </div>
                          {company.associates_count != null &&
                            company.associates_count > 0 && (
                              <span
                                className="text-xs px-2 py-0.5 rounded"
                                style={{
                                  background: "var(--bz-surface)",
                                  color: "var(--bz-text-2)",
                                }}
                              >
                                {company.associates_count} shareholder
                                {company.associates_count > 1 ? "s" : ""}
                              </span>
                            )}
                        </button>
                      ))
                    ) : (
                      <div
                        className="p-4 text-center text-sm"
                        style={{ color: "var(--bz-text-2)" }}
                      >
                        {isSearchingCompanies
                          ? "Searching..."
                          : "No companies found"}
                      </div>
                    )}
                    {companies.length === 20 && (
                      <div
                        className="px-4 py-2 text-xs border-t"
                        style={{
                          color: "var(--bz-text-2)",
                          borderColor: "var(--bz-border)",
                        }}
                      >
                        Showing top 20 results. Type more to refine search.
                      </div>
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        </section>

        {/* Period Selection */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        >
          <h2 className="text-lg font-semibold">Periode Pelaporan</h2>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Triwulan
              </label>
              <select
                value={quarter}
                onChange={(e) => setQuarter(e.target.value)}
                className="w-full rounded-lg border px-3 py-2 text-sm"
                style={{
                  background: "var(--bz-surface)",
                  borderColor: "var(--bz-border)",
                }}
              >
                {QUARTERS.map((q) => (
                  <option key={q} value={q}>
                    {q}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Tahun
              </label>
              <select
                value={year}
                onChange={(e) => setYear(Number(e.target.value))}
                className="w-full rounded-lg border px-3 py-2 text-sm"
                style={{
                  background: "var(--bz-surface)",
                  borderColor: "var(--bz-border)",
                }}
              >
                {[currentYear, currentYear - 1, currentYear - 2].map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </section>

        {/* Realisasi Modal Tetap */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        >
          <h2 className="text-lg font-semibold">Realisasi Modal Tetap (Rp)</h2>
          <div className="grid grid-cols-1 gap-4">
            <div
              className="grid grid-cols-3 gap-3 text-xs font-medium"
              style={{ color: "var(--bz-text-2)" }}
            >
              <span>Komponen</span>
              <span>Domestik</span>
              <span>Impor</span>
            </div>

            {MODAL_TETAP.map((cat) => (
              <div
                key={cat.key}
                className="grid grid-cols-3 gap-3 items-center"
              >
                <div>
                  <span className="text-sm">{cat.label}</span>
                  <p
                    className="text-[10px] mt-0.5"
                    style={{ color: "var(--bz-text-2)" }}
                  >
                    {cat.hint}
                  </p>
                </div>
                <div>
                  <input
                    type="text"
                    inputMode="numeric"
                    value={investmentText[`${cat.key}_domestic`] ?? ""}
                    onChange={(e) =>
                      updateInvestment(`${cat.key}_domestic`, e.target.value)
                    }
                    onPaste={(e) =>
                      handleInvestmentPaste(`${cat.key}_domestic`, e)
                    }
                    aria-label={`${cat.label} - Domestik`}
                    placeholder="0"
                    className="w-full rounded-lg border px-3 py-2 text-sm text-right"
                    style={{
                      background: "var(--bz-surface)",
                      borderColor: "var(--bz-border)",
                    }}
                  />
                  <FieldError
                    message={fieldErrors[`${cat.key}_domestic`]}
                  />
                </div>
                <div>
                  <input
                    type="text"
                    inputMode="numeric"
                    value={investmentText[`${cat.key}_import`] ?? ""}
                    onChange={(e) =>
                      updateInvestment(`${cat.key}_import`, e.target.value)
                    }
                    onPaste={(e) => handleInvestmentPaste(`${cat.key}_import`, e)}
                    aria-label={`${cat.label} - Impor`}
                    placeholder="0"
                    className="w-full rounded-lg border px-3 py-2 text-sm text-right"
                    style={{
                      background: "var(--bz-surface)",
                      borderColor: "var(--bz-border)",
                    }}
                  />
                  <FieldError message={fieldErrors[`${cat.key}_import`]} />
                </div>
              </div>
            ))}

            {MODAL_TETAP_SINGLE.map((field) => (
              <div
                key={field.key}
                className="grid grid-cols-3 gap-3 items-center"
              >
                <div>
                  <span className="text-sm">{field.label}</span>
                  <p
                    className="text-[10px] mt-0.5"
                    style={{ color: "var(--bz-text-2)" }}
                  >
                    {field.hint}
                  </p>
                </div>
                <div className="col-span-2">
                  <input
                    type="text"
                    inputMode="numeric"
                    value={investmentText[field.key] ?? ""}
                    onChange={(e) => updateInvestment(field.key, e.target.value)}
                    onPaste={(e) => handleInvestmentPaste(field.key, e)}
                    aria-label={field.label}
                    placeholder="0"
                    className="w-full rounded-lg border px-3 py-2 text-sm text-right"
                    style={{
                      background: "var(--bz-surface)",
                      borderColor: "var(--bz-border)",
                    }}
                  />
                  <FieldError message={fieldErrors[field.key]} />
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Modal Kerja */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        >
          <div>
            <h2 className="text-lg font-semibold">
              Modal Kerja — 1 Turnover (Rp)
            </h2>
            <p
              className="text-[10px] mt-1"
              style={{ color: "var(--bz-text-2)" }}
            >
              Bahan baku, gaji/upah, listrik-air-telepon, suku cadang, overhead
            </p>
          </div>
          <input
            type="text"
            inputMode="numeric"
            value={investmentText.working_capital ?? ""}
            onChange={(e) =>
              updateInvestment("working_capital", e.target.value)
            }
            onPaste={(e) => handleInvestmentPaste("working_capital", e)}
            aria-label="Total modal kerja untuk 1 siklus operasional"
            placeholder="Total modal kerja untuk 1 siklus operasional"
            className="w-full rounded-lg border px-3 py-2 text-sm text-right"
            style={{
              background: "var(--bz-surface)",
              borderColor: "var(--bz-border)",
            }}
          />
          <FieldError message={fieldErrors.working_capital} />
        </section>

        {/* Tenaga Kerja */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        >
          <h2 className="text-lg font-semibold">Realisasi Tenaga Kerja</h2>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                TKI (Tenaga Kerja Indonesia)
              </label>
              <input
                type="number"
                min="0"
                step="1"
                value={tki || ""}
                onChange={(e) => updateWorkerCount(e.target.value, "tki")}
                placeholder="Jumlah karyawan lokal"
                className="w-full rounded-lg border px-3 py-2 text-sm"
                style={{
                  background: "var(--bz-surface)",
                  borderColor: "var(--bz-border)",
                }}
              />
              <FieldError message={fieldErrors.tki} />
            </div>
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                TKA (Tenaga Kerja Asing)
              </label>
              <input
                type="number"
                min="0"
                step="1"
                value={tka || ""}
                onChange={(e) => updateWorkerCount(e.target.value, "tka")}
                placeholder="Pemegang KITAS"
                className="w-full rounded-lg border px-3 py-2 text-sm"
                style={{
                  background: "var(--bz-surface)",
                  borderColor: "var(--bz-border)",
                }}
              />
              <FieldError message={fieldErrors.tka} />
            </div>
          </div>
        </section>

        {/* Pendapatan */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        >
          <h2 className="text-lg font-semibold">Pendapatan (Rp)</h2>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Pendapatan Triwulan
              </label>
              <input
                type="text"
                inputMode="numeric"
                value={revenueQuarterlyText}
                onChange={(e) =>
                  updateRevenue(e.target.value, "revenueQuarterly")
                }
                onPaste={(e) => handleRevenuePaste(e, "revenueQuarterly")}
                placeholder="0"
                className="w-full rounded-lg border px-3 py-2 text-sm text-right"
                style={{
                  background: "var(--bz-surface)",
                  borderColor: "var(--bz-border)",
                }}
              />
              <FieldError message={fieldErrors.revenueQuarterly} />
            </div>
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Pendapatan Tahunan
              </label>
              <input
                type="text"
                inputMode="numeric"
                value={revenueAnnualText}
                onChange={(e) => updateRevenue(e.target.value, "revenueAnnual")}
                onPaste={(e) => handleRevenuePaste(e, "revenueAnnual")}
                placeholder="0"
                className="w-full rounded-lg border px-3 py-2 text-sm text-right"
                style={{
                  background: "var(--bz-surface)",
                  borderColor: "var(--bz-border)",
                }}
              />
              <FieldError message={fieldErrors.revenueAnnual} />
            </div>
          </div>
        </section>

        {/* Kendala & Rencana */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        >
          <h2 className="text-lg font-semibold">Kendala & Rencana</h2>
          <div className="space-y-4">
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Permasalahan yang Dihadapi
              </label>
              <textarea
                value={obstacles}
                onChange={(e) => setObstacles(e.target.value)}
                placeholder="Contoh: keterlambatan perizinan, gangguan rantai pasokan, kendala konstruksi..."
                rows={3}
                className="w-full rounded-lg border px-3 py-2 text-sm resize-none"
                style={{
                  background: "var(--bz-surface)",
                  borderColor: "var(--bz-border)",
                }}
              />
            </div>
            <div>
              <label
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                Rencana Kegiatan Berikutnya
              </label>
              <textarea
                value={plans}
                onChange={(e) => setPlans(e.target.value)}
                placeholder="Contoh: penambahan 2 TKI, penyelesaian renovasi, ekspansi operasional..."
                rows={3}
                className="w-full rounded-lg border px-3 py-2 text-sm resize-none"
                style={{
                  background: "var(--bz-surface)",
                  borderColor: "var(--bz-border)",
                }}
              />
            </div>
          </div>
        </section>

        {/* Submit Button */}
        <div className="flex justify-end">
          <button
            type="submit"
            disabled={isSubmitting || !selectedCompany}
            className="px-6 py-2.5 rounded-lg text-sm font-medium text-white flex items-center gap-2 disabled:opacity-50"
            style={{ background: "var(--bz-accent-warm)" }}
          >
            {isSubmitting ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Send className="w-4 h-4" />
            )}
            {resolvingClient
              ? "Memproses..."
              : isSubmitting
                ? "Mengirim..."
                : "Kirim Data"}
          </button>
        </div>
      </form>
    </div>
  );
}

function FieldError({ message }: { message?: string }) {
  if (!message) return null;
  return (
    <p
      role="alert"
      className="text-xs mt-1 text-left"
      style={{ color: "var(--state-danger)" }}
    >
      {message}
    </p>
  );
}
