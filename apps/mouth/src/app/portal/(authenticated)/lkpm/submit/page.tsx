"use client";

/**
 * Portal LKPM Submit — quarterly investment activity data form.
 *
 * WS3 slice 8 (GARUDA Day Edition, 2026-07-27): day-theme token alignment,
 * mirroring slice 5 (lkpm list, PR #3066) and slice 7 (profile form inputs,
 * PR #3071). Masthead = copper rule + Cormorant serif (--font-serif) in
 * --tx-pure; form sections read --bz-card / --bz-border + the concept .panel
 * shadow; fields/selects/textareas sit on --glass-rim with token borders and
 * a --bz-copper focus ring (slice-7 profile pattern); the warm submit button
 * carries --bz-on-warm text (4.86:1 on daylight gold / 8.43:1 on dark sand,
 * slice 6). No hardcoded hexes.
 */

import React, { useState } from "react";
import { Loader2, Send, ArrowLeft, Globe } from "lucide-react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { logger } from "@/lib/logger";
import { ApiError } from "@/lib/api/error-handler";

type Lang = "en" | "id";

const T = {
  en: {
    title: "Submit LKPM Data",
    subtitle: "Enter your quarterly investment activity data",
    period: "Reporting Period",
    quarter: "Quarter",
    year: "Year",
    modalTetap: "Fixed Capital Realization (IDR)",
    component: "Component",
    domestic: "Domestic",
    import: "Import",
    building: "Building / Construction",
    buildingHint: "Construction, renovation, office setup",
    equipment: "Machinery / Equipment",
    equipmentHint: "Computers, machinery, furniture, office equipment",
    vehicle: "Vehicles",
    vehicleHint: "Company cars, motorbikes, operational vehicles",
    land: "Land Acquisition / Preparation",
    landHint: "Hak Pakai, HGB, land lease",
    other: "Others",
    otherHint: "Pre-operational costs, licensing, feasibility studies",
    modalKerja: "Working Capital — 1 Turnover (IDR)",
    modalKerjaHint: "Raw materials, salaries, utilities, spare parts, overhead",
    modalKerjaPlaceholder: "Total working capital for 1 operational cycle",
    employment: "Employment Data",
    tki: "Indonesian Workers (TKI)",
    tkiPlaceholder: "Local employees",
    tka: "Foreign Workers (TKA)",
    tkaPlaceholder: "Work KITAS / RPTKA holders only (not Investor KITAS)",
    revenue: "Revenue (IDR)",
    revenueQ: "Quarterly Revenue",
    revenueY: "Annual Revenue",
    narrative: "Challenges & Plans",
    obstacles: "Challenges Encountered",
    obstaclesPlaceholder:
      "e.g. permit delays, supply chain issues, construction delays...",
    plans: "Plans for Next Period",
    plansPlaceholder:
      "e.g. hire 2 TKI, complete renovation, expand operations...",
    submit: "Submit Data",
    submitting: "Submitting...",
  },
  id: {
    title: "Submit Data LKPM",
    subtitle: "Input data realisasi investasi triwulanan",
    period: "Periode Pelaporan",
    quarter: "Triwulan",
    year: "Tahun",
    modalTetap: "Realisasi Modal Tetap (Rp)",
    component: "Komponen",
    domestic: "Domestik",
    import: "Impor",
    building: "Bangunan / Gedung",
    buildingHint: "Konstruksi, renovasi, pembangunan kantor",
    equipment: "Mesin / Peralatan",
    equipmentHint: "Komputer, mesin, furnitur, perlengkapan kantor",
    vehicle: "Kendaraan",
    vehicleHint: "Mobil, motor, kendaraan operasional",
    land: "Pembelian / Pematangan Tanah",
    landHint: "Hak Pakai, HGB, sewa tanah",
    other: "Lain-lain",
    otherHint: "Biaya pra-operasional, perizinan, studi kelayakan",
    modalKerja: "Modal Kerja — 1 Turnover (Rp)",
    modalKerjaHint:
      "Bahan baku, gaji/upah, listrik-air-telepon, suku cadang, overhead",
    modalKerjaPlaceholder: "Total modal kerja untuk 1 siklus operasional",
    employment: "Realisasi Tenaga Kerja",
    tki: "TKI (Tenaga Kerja Indonesia)",
    tkiPlaceholder: "Jumlah karyawan lokal",
    tka: "TKA (Tenaga Kerja Asing)",
    tkaPlaceholder: "Khusus pemegang ITAS Kerja / RPTKA (bukan ITAS Investor)",
    revenue: "Pendapatan (Rp)",
    revenueQ: "Pendapatan Triwulan",
    revenueY: "Pendapatan Tahunan",
    narrative: "Kendala & Rencana",
    obstacles: "Permasalahan yang Dihadapi",
    obstaclesPlaceholder:
      "Contoh: keterlambatan perizinan, gangguan rantai pasokan...",
    plans: "Rencana Kegiatan Berikutnya",
    plansPlaceholder: "Contoh: penambahan 2 TKI, penyelesaian renovasi...",
    submit: "Kirim Data",
    submitting: "Mengirim...",
  },
} as const;

const QUARTERS = ["Q1", "Q2", "Q3", "Q4"] as const;

// Day form section (GARUDA Day concept .panel): white card on warm paper,
// hairline warm border, soft navy shadow (near-invisible on dark).
const FORM_SECTION_STYLE = {
  background: "var(--bz-card)",
  borderColor: "var(--bz-border)",
  boxShadow: "0 14px 34px rgba(22, 33, 58, 0.07)",
  backdropFilter: "blur(24px)",
} as const;

// Day field (slice-7 profile pattern): recessed token tint, hairline token
// border, ink text; the copper focus ring rides on the className.
const FIELD_STYLE = {
  background: "var(--glass-rim)",
  borderColor: "var(--bz-border)",
  color: "var(--bz-text-1)",
} as const;

const FIELD_FOCUS_CLASS =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]";

export default function LKPMSubmitPage() {
  const router = useRouter();
  const { error, success } = useToast();
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [lang, setLang] = useState<Lang>("en");
  const t = T[lang];

  const currentYear = new Date().getFullYear();
  const [quarter, setQuarter] = useState<string>(QUARTERS[0]);
  const [year, setYear] = useState<number>(currentYear);

  const [investment, setInvestment] = useState<Record<string, number>>({
    equipment_domestic: 0,
    equipment_import: 0,
    building_domestic: 0,
    building_import: 0,
    vehicle_domestic: 0,
    vehicle_import: 0,
    land: 0,
    working_capital: 0,
    other: 0,
  });

  const [tki, setTki] = useState(0);
  const [tka, setTka] = useState(0);
  const [revenueQuarterly, setRevenueQuarterly] = useState(0);
  const [revenueAnnual, setRevenueAnnual] = useState(0);
  const [obstacles, setObstacles] = useState("");
  const [plans, setPlans] = useState("");

  const updateInvestment = (field: string, value: string) => {
    const num = parseInt(value.replace(/\D/g, ""), 10) || 0;
    setInvestment((prev) => ({ ...prev, [field]: num }));
  };

  const formatNumber = (n: number) =>
    n > 0 ? new Intl.NumberFormat("id-ID").format(n) : "";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmitting(true);

    try {
      const result = await api.post<{
        success: boolean;
        draft_id: number;
        quarter: string;
        year: number;
        realized_total: number;
      }>("/api/v1/lkpm/submit-data", {
        client_id: 0, // 0 = resolve from authenticated session
        quarter,
        year,
        ...investment,
        tki,
        tka,
        quarterly_revenue: revenueQuarterly || 0,
        annual_revenue: revenueAnnual || 0,
        narrative_obstacles: obstacles || undefined,
        narrative_plans: plans || undefined,
      });
      success(
        "Data submitted successfully",
        `Draft created for ${result.quarter} ${result.year}`,
      );
      router.push(`/portal/lkpm/${result.quarter}?year=${result.year}`);
    } catch (err) {
      if (err instanceof ApiError && err.statusCode === 409) {
        error(
          "Report already locked",
          "Approved or submitted reports cannot be replaced. Contact your Bali Zero team if a correction is needed.",
        );
        logger.warn("LKPM submission blocked by report lifecycle", {
          component: "LKPMSubmitPage",
          action: "submit_locked_report",
        });
      } else {
        error("Submission failed", "Please check your data and try again");
        logger.error("LKPM submission failed", {
          component: "LKPMSubmitPage",
          action: "submit_draft",
          reason: "unavailable",
        });
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const modalTetap = [
    { key: "building", label: t.building, hint: t.buildingHint },
    { key: "equipment", label: t.equipment, hint: t.equipmentHint },
    { key: "vehicle", label: t.vehicle, hint: t.vehicleHint },
  ];

  const modalTetapSingle = [
    { key: "land", label: t.land, hint: t.landHint },
    { key: "other", label: t.other, hint: t.otherHint },
  ];

  return (
    <div className="space-y-6 animate-in fade-in duration-500">
      {/* Header — day masthead: copper rule + Cormorant serif in --tx-pure */}
      <section className="flex items-center gap-3">
        <Link
          href="/portal/lkpm"
          prefetch={false}
          aria-label="Back to LKPM reports"
          className={`rounded ${FIELD_FOCUS_CLASS}`}
        >
          <ArrowLeft
            className="w-5 h-5"
            style={{ color: "var(--bz-text-2)" }}
          />
        </Link>
        <div className="flex-1">
          <div
            aria-hidden="true"
            className="w-14 h-[3px] rounded-sm mb-3 bg-[var(--bz-copper)]"
          />
          <h1
            className="text-2xl font-semibold tracking-tight text-[var(--tx-pure)]"
            style={{ fontFamily: "var(--font-serif)" }}
          >
            {t.title}
          </h1>
          <p className="text-sm mt-1" style={{ color: "var(--bz-text-2)" }}>
            {t.subtitle}
          </p>
        </div>
        <button
          type="button"
          onClick={() => setLang(lang === "en" ? "id" : "en")}
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border self-start ${FIELD_FOCUS_CLASS}`}
          style={{
            background: "var(--glass-rim)",
            borderColor: "var(--bz-border)",
            color: "var(--bz-text-2)",
          }}
        >
          <Globe className="w-3.5 h-3.5" />
          {lang === "en" ? "Bahasa" : "English"}
        </button>
      </section>

      <form onSubmit={handleSubmit} className="space-y-6">
        {/* Period */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={FORM_SECTION_STYLE}
        >
          <h2 className="text-lg font-semibold">{t.period}</h2>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="lkpm-quarter"
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                {t.quarter}
              </label>
              <select
                id="lkpm-quarter"
                value={quarter}
                onChange={(e) => setQuarter(e.target.value)}
                className={`w-full rounded-lg border px-3 py-2 text-sm ${FIELD_FOCUS_CLASS}`}
                style={FIELD_STYLE}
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
                htmlFor="lkpm-year"
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                {t.year}
              </label>
              <select
                id="lkpm-year"
                value={year}
                onChange={(e) => setYear(Number(e.target.value))}
                className={`w-full rounded-lg border px-3 py-2 text-sm ${FIELD_FOCUS_CLASS}`}
                style={FIELD_STYLE}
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

        {/* Modal Tetap */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={FORM_SECTION_STYLE}
        >
          <h2 className="text-lg font-semibold">{t.modalTetap}</h2>
          <div className="grid grid-cols-1 gap-4">
            <div
              className="grid grid-cols-3 gap-3 text-xs font-medium"
              style={{ color: "var(--bz-text-2)" }}
            >
              <span>{t.component}</span>
              <span>{t.domestic}</span>
              <span>{t.import}</span>
            </div>

            {modalTetap.map((cat) => (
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
                <input
                  type="text"
                  inputMode="numeric"
                  aria-label={`${cat.label} — ${t.domestic}`}
                  value={formatNumber(investment[`${cat.key}_domestic`])}
                  onChange={(e) =>
                    updateInvestment(`${cat.key}_domestic`, e.target.value)
                  }
                  placeholder="0"
                  className={`w-full rounded-lg border px-3 py-2 text-sm text-right ${FIELD_FOCUS_CLASS}`}
                  style={FIELD_STYLE}
                />
                <input
                  type="text"
                  inputMode="numeric"
                  aria-label={`${cat.label} — ${t.import}`}
                  value={formatNumber(investment[`${cat.key}_import`])}
                  onChange={(e) =>
                    updateInvestment(`${cat.key}_import`, e.target.value)
                  }
                  placeholder="0"
                  className={`w-full rounded-lg border px-3 py-2 text-sm text-right ${FIELD_FOCUS_CLASS}`}
                  style={FIELD_STYLE}
                />
              </div>
            ))}

            {modalTetapSingle.map((field) => (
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
                <input
                  type="text"
                  inputMode="numeric"
                  aria-label={field.label}
                  value={formatNumber(investment[field.key])}
                  onChange={(e) => updateInvestment(field.key, e.target.value)}
                  placeholder="0"
                  className={`w-full rounded-lg border px-3 py-2 text-sm text-right col-span-2 ${FIELD_FOCUS_CLASS}`}
                  style={FIELD_STYLE}
                />
              </div>
            ))}
          </div>
        </section>

        {/* Modal Kerja */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={FORM_SECTION_STYLE}
        >
          <div>
            <h2 className="text-lg font-semibold">{t.modalKerja}</h2>
            <p
              className="text-[10px] mt-1"
              style={{ color: "var(--bz-text-2)" }}
            >
              {t.modalKerjaHint}
            </p>
          </div>
          <input
            type="text"
            inputMode="numeric"
            aria-label={t.modalKerja}
            value={formatNumber(investment.working_capital)}
            onChange={(e) =>
              updateInvestment("working_capital", e.target.value)
            }
            placeholder={t.modalKerjaPlaceholder}
            className={`w-full rounded-lg border px-3 py-2 text-sm text-right ${FIELD_FOCUS_CLASS}`}
            style={FIELD_STYLE}
          />
        </section>

        {/* Employment */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={FORM_SECTION_STYLE}
        >
          <h2 className="text-lg font-semibold">{t.employment}</h2>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="lkpm-tki"
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                {t.tki}
              </label>
              <input
                id="lkpm-tki"
                type="number"
                min="0"
                value={tki || ""}
                onChange={(e) => setTki(Number(e.target.value) || 0)}
                placeholder={t.tkiPlaceholder}
                className={`w-full rounded-lg border px-3 py-2 text-sm ${FIELD_FOCUS_CLASS}`}
                style={FIELD_STYLE}
              />
            </div>
            <div>
              <label
                htmlFor="lkpm-tka"
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                {t.tka}
              </label>
              <input
                id="lkpm-tka"
                type="number"
                min="0"
                value={tka || ""}
                onChange={(e) => setTka(Number(e.target.value) || 0)}
                placeholder={t.tkaPlaceholder}
                className={`w-full rounded-lg border px-3 py-2 text-sm ${FIELD_FOCUS_CLASS}`}
                style={FIELD_STYLE}
              />
            </div>
          </div>
        </section>

        {/* Revenue */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={FORM_SECTION_STYLE}
        >
          <h2 className="text-lg font-semibold">{t.revenue}</h2>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="lkpm-revenue-q"
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                {t.revenueQ}
              </label>
              <input
                id="lkpm-revenue-q"
                type="text"
                inputMode="numeric"
                value={formatNumber(revenueQuarterly)}
                onChange={(e) =>
                  setRevenueQuarterly(
                    parseInt(e.target.value.replace(/\D/g, ""), 10) || 0,
                  )
                }
                placeholder="0"
                className={`w-full rounded-lg border px-3 py-2 text-sm text-right ${FIELD_FOCUS_CLASS}`}
                style={FIELD_STYLE}
              />
            </div>
            <div>
              <label
                htmlFor="lkpm-revenue-y"
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                {t.revenueY}
              </label>
              <input
                id="lkpm-revenue-y"
                type="text"
                inputMode="numeric"
                value={formatNumber(revenueAnnual)}
                onChange={(e) =>
                  setRevenueAnnual(
                    parseInt(e.target.value.replace(/\D/g, ""), 10) || 0,
                  )
                }
                placeholder="0"
                className={`w-full rounded-lg border px-3 py-2 text-sm text-right ${FIELD_FOCUS_CLASS}`}
                style={FIELD_STYLE}
              />
            </div>
          </div>
        </section>

        {/* Narrative */}
        <section
          className="rounded-xl border p-6 space-y-4"
          style={FORM_SECTION_STYLE}
        >
          <h2 className="text-lg font-semibold">{t.narrative}</h2>
          <div className="space-y-4">
            <div>
              <label
                htmlFor="lkpm-obstacles"
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                {t.obstacles}
              </label>
              <textarea
                id="lkpm-obstacles"
                value={obstacles}
                onChange={(e) => setObstacles(e.target.value)}
                placeholder={t.obstaclesPlaceholder}
                rows={3}
                className={`w-full rounded-lg border px-3 py-2 text-sm resize-none ${FIELD_FOCUS_CLASS}`}
                style={FIELD_STYLE}
              />
            </div>
            <div>
              <label
                htmlFor="lkpm-plans"
                className="block text-xs mb-1"
                style={{ color: "var(--bz-text-2)" }}
              >
                {t.plans}
              </label>
              <textarea
                id="lkpm-plans"
                value={plans}
                onChange={(e) => setPlans(e.target.value)}
                placeholder={t.plansPlaceholder}
                rows={3}
                className={`w-full rounded-lg border px-3 py-2 text-sm resize-none ${FIELD_FOCUS_CLASS}`}
                style={FIELD_STYLE}
              />
            </div>
          </div>
        </section>

        {/* Submit */}
        <div className="flex justify-end">
          <button
            type="submit"
            disabled={isSubmitting}
            className={`px-6 py-2.5 rounded-lg text-sm font-medium flex items-center gap-2 disabled:opacity-50 ${FIELD_FOCUS_CLASS}`}
            style={{
              background: "var(--bz-accent-warm)",
              // --bz-on-warm: white on daylight gold (4.86:1), near-black on
              // dark sand (8.43:1) — AA in both themes (slice 6 token).
              color: "var(--bz-on-warm)",
            }}
          >
            {isSubmitting ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Send className="w-4 h-4" />
            )}
            {isSubmitting ? t.submitting : t.submit}
          </button>
        </div>
      </form>
    </div>
  );
}
