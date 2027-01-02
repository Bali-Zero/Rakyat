"use client";

import { wholeDayZone } from "@/lib/format/date";
import { glassCard } from "./editorial-tokens";

interface TimelineEntry {
  year: string;
  month?: string;
  typeLabel: string;
  title: string;
  body: string;
  refText: string;
  refColor: string;
  accentYear?: boolean;
}

interface LegalTimelineProps {
  aktaPendirianNo?: string;
  aktaPendirianDate?: string;
  aktaPerubahanNo?: string;
  aktaPerubahanDate?: string;
  skNo?: string;
  nib?: string;
  npwp?: string;
  companyName: string;
  companyType: string;
  capital: string | null;
  formatDate: (d: string) => string;
}

export function LegalTimeline({
  aktaPendirianNo,
  aktaPendirianDate,
  aktaPerubahanNo,
  aktaPerubahanDate,
  skNo,
  nib,
  npwp,
  companyName,
  companyType,
  capital,
  formatDate,
}: LegalTimelineProps) {
  const entries: TimelineEntry[] = [];

  const getMonth = (d: string) =>
    new Date(d).toLocaleDateString("en-US", {
      month: "long",
      ...wholeDayZone(d),
    });
  const getYear = (d: string) =>
    new Date(d).toLocaleDateString("en-US", {
      year: "numeric",
      ...wholeDayZone(d),
    });

  // Amendment (most recent first)
  if (aktaPerubahanNo && aktaPerubahanDate) {
    entries.push({
      year: getYear(aktaPerubahanDate),
      month: getMonth(aktaPerubahanDate),
      typeLabel: "Akta Perubahan \u00B7 Corporate Amendment",
      title: `Revision #${aktaPerubahanNo}${capital ? ` \u2014 Capital ${capital}` : ""}`,
      body: capital
        ? `Notarial deed of amendment (akta perubahan) no. ${aktaPerubahanNo} — authorized capital updated to ${capital}.`
        : `Notarial deed of amendment (akta perubahan) no. ${aktaPerubahanNo} filed with the Ministry of Law (Kemenkum / AHU).`,
      refText: `Akta Perubahan #${aktaPerubahanNo} \u00B7 ${formatDate(aktaPerubahanDate)}`,
      refColor: "var(--state-warning)",
      accentYear: true,
    });
  }

  // NIB / OSS registration
  if (nib) {
    entries.push({
      // No NIB issue date is sent, so no year is shown.
      year: "—",
      typeLabel: "Regulatory \u00B7 OSS Compliance",
      title: "NIB Issued & OSS Platform Verified",
      body: `Registered on the Online Single Submission (OSS) platform. NIB ${nib} issued.${npwp ? ` NPWP tax registration ${npwp} completed.` : ""}`,
      refText: `NIB ${nib}${npwp ? ` \u00B7 NPWP ${npwp}` : ""}`,
      refColor: "var(--state-success)",
    });
  }

  // Incorporation. The only date sent is the deed's: the decree is shown by
  // its number, never beside a date as if it were its own.
  const deed = aktaPendirianNo ? `Akta #${aktaPendirianNo}` : null;
  const decree = skNo ? `Decree no. ${skNo}` : null;
  const numbers = [deed, decree].filter(Boolean).join(" \u00B7 ");
  if (numbers && aktaPendirianDate) {
    const isPT = /^(PT|PMA|PMDN)/.test(companyType ?? "");
    const pma =
      companyType === "PT PMA" || companyType === "PMA"
        ? " under the PMA regime (foreign direct investment)"
        : "";
    const approval = skNo
      ? isPT
        ? ` Approval granted by the Ministry of Law (Kemenkum, formerly Kemenkumham; decree no. ${skNo}).`
        : ` Decree no. ${skNo}.`
      : "";
    entries.push({
      year: getYear(aktaPendirianDate),
      month: getMonth(aktaPendirianDate),
      typeLabel: "Incorporation \u00B7 Company Formation",
      title: `${companyName} Established`,
      body: `${isPT ? `Company incorporated as a Perseroan Terbatas${pma}.` : "Company established."}${approval}`,
      refText: [deed, formatDate(aktaPendirianDate)]
        .filter(Boolean)
        .join(" \u00B7 "),
      refColor: "var(--bz-copper)",
    });
  } else if (numbers) {
    entries.push({
      year: "—",
      typeLabel: "Incorporation \u00B7 Company Formation",
      title: "Founding documents on record",
      body: "The date of incorporation is not on record.",
      refText: numbers,
      refColor: "var(--bz-copper)",
    });
  }

  if (entries.length === 0) return null;

  return (
    <div className="flex flex-col">
      {entries.map((entry, i) => (
        <div
          key={i}
          className={`grid grid-cols-[80px_1fr] md:grid-cols-[100px_1fr] gap-5 md:gap-8 py-7 items-start ${
            i === 0 ? "pt-0" : ""
          } ${i < entries.length - 1 ? "border-b border-[var(--kbli-border)]" : ""}`}
        >
          {/* Date column */}
          <div className="text-right pt-1">
            <div
              className="text-[20px] font-[800] leading-none tracking-[-0.02em] tabular-nums"
              style={{
                /* WS3 slice 9: 20px extrabold year = large text — theme
                   copper (3.87:1 on paper) instead of --kbli-accent (2.57:1). */
                color: entry.accentYear
                  ? "var(--bz-copper)"
                  : "var(--kbli-text-muted)",
                opacity: entry.accentYear ? 1 : undefined,
              }}
            >
              {entry.year}
            </div>
            {entry.month && (
              <div className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--kbli-text-muted)] opacity-60 mt-0.5">
                {entry.month}
              </div>
            )}
          </div>

          {/* Content */}
          <div>
            <div className="text-[11px] font-bold uppercase tracking-[0.12em] text-[var(--kbli-text-muted)] mb-1.5">
              {entry.typeLabel}
            </div>
            <div className="text-base font-bold text-[var(--kbli-text-primary)] mb-2 leading-[1.3]">
              {entry.title}
            </div>
            <div className="text-[13px] text-[var(--kbli-text-secondary)] leading-relaxed">
              {entry.body}
            </div>
            {/* Reference pill */}
            <div
              className="inline-flex items-center gap-1.5 mt-2.5 text-[11px] text-[var(--kbli-text-muted)] tabular-nums px-2.5 py-1 rounded-[var(--kbli-radius-sm)]"
              style={{
                ...glassCard,
                borderRadius: "var(--kbli-radius-sm)",
                padding: "4px 10px",
              }}
            >
              <span
                className="w-[5px] h-[5px] rounded-full shrink-0"
                style={{ background: entry.refColor }}
              />
              {entry.refText}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}
