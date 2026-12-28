"use client";

/**
 * Company Detail — Portal (Read-only)
 *
 * Mirrors the workspace CompanyTab layout using the same editorial components
 * (imported from components/portal/company/*). Staff-only edit affordances
 * (EditCompanyModal, DocUpload) are intentionally omitted: shareholders see
 * the same rich view but cannot mutate.
 *
 * WS3 slice 9 (GARUDA Day Edition, 2026-07-24): license cards read the theme
 * surface (--bz-card / --bz-border + concept .panel shadow) and license
 * statuses reuse the shared StatusBadge on the semantic --state-* tokens
 * (was hardcoded neon rgba tints + hex fg — 1.7-2.5:1 on operative-light
 * paper). The editorial components themselves (EditorialHero, FactBoxes,
 * PeopleColumn, …) were moved to the same state/copper tokens in this slice —
 * they are shared with the workspace CompanyTab, and on dark the state
 * primitives reproduce the previous neon hues.
 */

import React, { useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { useParams } from "next/navigation";
import { Building2 } from "lucide-react";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { wholeDayZone } from "@/lib/format/date";
import { logger } from "@/lib/logger";
import type {
  CompanyLicense,
  PortalCompany,
} from "@/lib/api/portal/portal.types";
import {
  PortalBackButton,
  PortalEmptyState,
  PortalPageLoader,
  StatusBadge,
} from "@/components/portal";

// Above-fold components: eager (first paint)
import { EditorialHero } from "@/components/portal/company/EditorialHero";
import { IdentityRow } from "@/components/portal/company/IdentityRow";

// Below-fold components: lazy (loaded after first paint)
// Reduces initial chunk count on /portal/company/[id] — ERR_INSUFFICIENT_RESOURCES mitigation.
const FactBoxes = dynamic(
  () =>
    import("@/components/portal/company/FactBoxes").then((m) => ({
      default: m.FactBoxes,
    })),
  { ssr: false },
);
const DividerLabel = dynamic(
  () =>
    import("@/components/portal/company/DividerLabel").then((m) => ({
      default: m.DividerLabel,
    })),
  { ssr: false },
);
const KeyNumbersColumn = dynamic(
  () =>
    import("@/components/portal/company/KeyNumbersColumn").then((m) => ({
      default: m.KeyNumbersColumn,
    })),
  { ssr: false },
);
const PeopleColumn = dynamic(
  () =>
    import("@/components/portal/company/PeopleColumn").then((m) => ({
      default: m.PeopleColumn,
    })),
  { ssr: false },
);
const LegalTimeline = dynamic(
  () =>
    import("@/components/portal/company/LegalTimeline").then((m) => ({
      default: m.LegalTimeline,
    })),
  { ssr: false },
);

function formatDate(d: string): string {
  if (!d) return "—";
  try {
    return new Date(d).toLocaleDateString("en-GB", {
      year: "numeric",
      month: "short",
      day: "numeric",
      ...wholeDayZone(d),
    });
  } catch {
    return d;
  }
}

// The API sends the stored value: plain digits, or whatever was typed.
function formatAuthorizedCapital(value?: string | null): string | null {
  if (!value) return null;
  return /^\d+$/.test(value)
    ? `Rp ${Number(value).toLocaleString("id-ID")}`
    : value;
}

function LicenseCard({ lic }: { lic: CompanyLicense }) {
  return (
    <div
      className="rounded-xl border p-4"
      style={{
        /* WS3 slice 9: theme surface instead of the dark-only
           rgba(30,30,35,0.7) glass + white hairline; shadow =
           concept .panel (soft navy on paper, near-invisible on
           dark). */
        background: "var(--bz-card)",
        borderColor: "var(--bz-border)",
        boxShadow: "0 14px 34px rgba(22, 33, 58, 0.07)",
        backdropFilter: "blur(24px)",
      }}
    >
      <div className="flex items-center justify-between">
        <div>
          <p className="font-medium">{lic.name}</p>
          {lic.expiryDate && (
            <p className="text-xs mt-0.5" style={{ color: "var(--bz-text-2)" }}>
              Expires {formatDate(lic.expiryDate)}
              {typeof lic.daysRemaining === "number" &&
                ` · ${lic.daysRemaining}d left`}
            </p>
          )}
        </div>
        {/* Shared StatusBadge: the practice statuses are in its
            STATUS_MAP and render the semantic --state-* tokens
            with the AA-verified 12% color-mix tint (was hardcoded
            neon rgba + hex fg — 1.7-2.5:1 on paper). */}
        {lic.status && <StatusBadge status={lic.status} />}
      </div>
    </div>
  );
}

/** "president_director" -> "President Director". */
function officerRoleLabel(role: string): string {
  return role
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

function deriveFoundingYear(aktaDate?: string | null): number | null {
  if (!aktaDate) return null;
  const d = new Date(aktaDate);
  if (Number.isNaN(d.getTime())) return null;
  return Number(
    d.toLocaleDateString("en-US", {
      year: "numeric",
      ...wholeDayZone(aktaDate),
    }),
  );
}

function extractCity(address?: string): string | undefined {
  if (!address) return undefined;
  // OSS address format: "JALAN ..., KELURAHAN, KECAMATAN, KABUPATEN/KOTA X, PROVINSI Y"
  // Take the kabupaten/kota token (before the province) as best-effort city.
  const parts = address.split(",").map((p) => p.trim());
  const kabIdx = parts.findIndex((p) => /^kabupaten|^kota /i.test(p));
  if (kabIdx >= 0) return parts[kabIdx].replace(/^kabupaten |^kota /i, "");
  return parts[parts.length - 2];
}

function extractProvince(address?: string): string | undefined {
  if (!address) return undefined;
  const parts = address.split(",").map((p) => p.trim());
  return parts[parts.length - 1];
}

export default function CompanyDetailPage() {
  const params = useParams();
  const { error } = useToast();
  const [company, setCompany] = useState<PortalCompany | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const companyId = params?.id ? parseInt(params.id as string) : null;

  useEffect(() => {
    if (!companyId) return;
    let cancelled = false;
    (async () => {
      try {
        setIsLoading(true);
        const data = await api.portal.getCompanyDetail(companyId);
        if (!cancelled) setCompany(data);
      } catch (err) {
        if (!cancelled) {
          error("Failed to load company details", "Please try again later");
          logger.error(
            "Failed to load portal company detail",
            {},
            err as Error,
          );
        }
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [companyId, error]);

  if (isLoading) {
    return <PortalPageLoader />;
  }

  if (!company) {
    return (
      <div>
        <PortalBackButton href="/portal/companies" label="Back to Companies" />
        <PortalEmptyState
          icon={Building2}
          title="Company not found"
          description="The company you're looking for doesn't exist or you don't have access to it."
        />
      </div>
    );
  }

  // Editorial props derived from portal shape
  const foundingYear = deriveFoundingYear(
    company.aktaDate || company.akta_pendirian_date,
  );
  const city = extractCity(company.address);
  const province = extractProvince(company.address);

  // PortalCompany uses simple `shareholders: {name, pct}[]` and `officers: {name, role}[]`
  // (`directors: string[]` from an API that does not send the roles yet).
  // Editorial components (PeopleColumn) want `associates: {client_name, role, ownership_percentage}[]`.
  // Adapt in-line.
  const directorsArr = Array.isArray(company.directors)
    ? company.directors
    : [];
  const officersArr = Array.isArray(company.officers)
    ? company.officers
    : directorsArr.map((name) => ({ name, role: "director" }));
  const shareholdersArr = Array.isArray(company.shareholders)
    ? company.shareholders
    : [];
  const associates: Array<{
    client_name?: string;
    role: string;
    ownership_percentage?: number;
  }> = [
    ...officersArr.map(({ name, role }) => ({
      client_name: typeof name === "string" ? name : undefined,
      role: officerRoleLabel(role),
    })),
    ...shareholdersArr.map((s) => ({
      client_name: s.name,
      role: "Shareholder",
      ownership_percentage: s.pct ?? undefined,
    })),
  ];

  const capital = formatAuthorizedCapital(company.authorizedCapital);
  const licenses = Array.isArray(company.licenses) ? company.licenses : [];
  const untiedLicenses = licenses.filter((l) => l.tied_to_company === false);
  const tiedLicenses = licenses.filter((l) => l.tied_to_company !== false);

  return (
    <div className="animate-in fade-in duration-500">
      <PortalBackButton href="/portal/companies" label="Back to Companies" />

      {/* Editorial Hero */}
      <EditorialHero
        companyName={company.name}
        companyType={company.type}
        companyStatus={company.status}
        nib={company.nib}
        kbliDescription={undefined} // portal endpoint doesn't send KBLI descriptions yet
        city={city}
        province={province}
        addressStr={company.address}
        capital={capital}
        shareholderCount={shareholdersArr.length}
        foundingYear={foundingYear}
        // No companyId passed + no onEdit → edit pencil hidden
      />

      {/* Identity row (NIB / NPWP / Entity Type) */}
      <div className="mb-8">
        <IdentityRow
          nib={company.nib}
          npwp={company.npwp}
          companyType={company.type}
        />
      </div>

      {/* Fact Boxes (capital + amendments + documents count) */}
      <div className="mb-10">
        <FactBoxes
          capital={capital}
          aktaPerubahanNo={undefined}
          aktaPerubahanDate={undefined}
          foundingDate={company.aktaDate}
          documentCount={(company.documents || []).length}
        />
      </div>

      <DividerLabel text="Structure" />

      {/* Two-column: legal/numeric facts + people */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-10">
        <KeyNumbersColumn
          sharesCount={undefined}
          shareNominalValue={undefined}
          capital={capital}
          aktaPerubahanNo={undefined}
          aktaPerubahanDate={undefined}
          foundingDate={company.aktaDate}
          skNo={company.skNumber}
          addressStr={company.address}
          city={city}
          fullAddress={company.address}
          formatDate={formatDate}
        />
        <PeopleColumn
          associates={associates}
          fallbackName={undefined}
          totalShares={undefined}
        />
      </div>

      {/* Legal Timeline */}
      {(company.aktaNo || company.skNumber) && (
        <>
          <DividerLabel text="Legal Journey" />
          <div className="mb-10">
            <LegalTimeline
              aktaPendirianNo={company.aktaNo}
              aktaPendirianDate={company.aktaDate}
              aktaPerubahanNo={undefined}
              aktaPerubahanDate={undefined}
              skNo={company.skNumber}
              nib={company.nib}
              npwp={company.npwp}
              companyName={company.name}
              companyType={company.type}
              capital={capital}
              formatDate={formatDate}
            />
          </div>
        </>
      )}

      {/* Licenses (if present). A practice tied to another company never
          arrives; those with no subject yet go in a block of their own. An
          item without the key (older backend) stays under Licenses. */}
      {tiedLicenses.length > 0 && (
        <>
          <DividerLabel text="Licenses" />
          <section className="space-y-3 mb-10">
            {tiedLicenses.map((lic) => (
              <LicenseCard key={lic.id} lic={lic} />
            ))}
          </section>
        </>
      )}
      {untiedLicenses.length > 0 && (
        <>
          <DividerLabel text="Not yet tied to a company" />
          <section className="space-y-3 mb-10">
            {untiedLicenses.map((lic) => (
              <LicenseCard key={lic.id} lic={lic} />
            ))}
          </section>
        </>
      )}
    </div>
  );
}
