"use client";

/**
 * "What document is this?" for the portal chat file flow.
 *
 * Every type is on screen at once as a tile (Google Drive grid), common ones
 * first, the rest right below them: nothing sits behind a "More" toggle. A
 * search box narrows the grid. Each tile has an info button that opens a
 * panel (Drive's details pane) saying what the document is, in plain words,
 * so a client who does not know "NIB" or "SK Kemenkum" can still choose.
 *
 * Values are the document_type values the Vault already stores
 * (DOCUMENT_TYPE_OPTIONS); only the words shown to the client are new.
 */

import { useId, useMemo, useState } from "react";
import { DOCUMENT_TYPE_OPTIONS } from "@/lib/types/required-documents";
import {
  PORTAL_COPY,
  formatTemplate,
  usePortalCopy,
  type PortalCopy,
} from "@/lib/portal/i18n";

type TypeValue = (typeof DOCUMENT_TYPE_OPTIONS)[number]["value"];

interface DocType {
  value: TypeValue;
  label: string;
  icon: string;
  /** One line under the label: what to send. */
  hint: string;
  /** Extra words people search with. */
  keywords?: string;
}

const META: Record<TypeValue, { icon: string; keywords?: string }> = {
  passport: { icon: "🛂", keywords: "paspor id" },
  photo: { icon: "🤳", keywords: "pas foto selfie face" },
  bank_statement: { icon: "🏦", keywords: "rekening koran bank" },
  flight_ticket: { icon: "✈️", keywords: "tiket pesawat onward return" },
  npwp: { icon: "🧾", keywords: "pajak tax npwp" },
  nib: { icon: "🆔", keywords: "nib oss business id" },
  cv: { icon: "📝", keywords: "curriculum vitae" },
  diploma: { icon: "🎓", keywords: "ijazah degree" },
  employment_letter: { icon: "💼", keywords: "work job surat kerja" },
  police_clearance: { icon: "🛡️", keywords: "skck background" },
  medical_certificate: { icon: "🩺", keywords: "health doctor" },
  insurance: { icon: "☂️", keywords: "asuransi" },
  hotel_booking: { icon: "🏨", keywords: "accommodation villa address" },
  invitation_letter: { icon: "✉️", keywords: "sponsor undangan" },
  business_license: { icon: "📄", keywords: "izin usaha license permit" },
  deed_of_establishment: { icon: "📜", keywords: "akta pendirian deed notary" },
  sk_kemenkumham: { icon: "🏛️", keywords: "sk kemenkum kemenkumham ahu" },
  other: { icon: "📎", keywords: "lain" },
};

const COMMON: TypeValue[] = [
  "passport",
  "photo",
  "bank_statement",
  "flight_ticket",
  "npwp",
  "nib",
];

function buildDocumentTypes(
  copy: PortalCopy,
): (DocType & { description: string; searchExtra: string })[] {
  return DOCUMENT_TYPE_OPTIONS.map((o) => {
    const localized = copy.docTypes[o.value] ?? PORTAL_COPY.en.docTypes[o.value];
    const en = PORTAL_COPY.en.docTypes[o.value];
    return {
      value: o.value,
      label: localized.label,
      hint: localized.hint,
      description: localized.description,
      icon: META[o.value].icon,
      keywords: META[o.value].keywords,
      searchExtra: `${en.label} ${en.hint} ${en.description}`,
    };
  });
}

export const DOCUMENT_TYPES: (DocType & { description: string })[] =
  buildDocumentTypes(PORTAL_COPY.en).map(
    ({ searchExtra: _searchExtra, ...rest }) => rest,
  );

const enByValue = new Map(DOCUMENT_TYPES.map((t) => [t.value as string, t]));

export function documentTypeLabel(value: string, copy?: PortalCopy): string {
  if (copy && Object.prototype.hasOwnProperty.call(copy.docTypes, value)) {
    return copy.docTypes[value as TypeValue].label;
  }
  return enByValue.get(value)?.label ?? (copy?.docPicker.fallbackLabel ?? "Document");
}

function matches(
  t: DocType & { description: string; searchExtra: string },
  q: string,
) {
  return `${t.label} ${t.hint} ${t.description} ${t.keywords ?? ""} ${t.searchExtra} ${t.value}`
    .toLowerCase()
    .includes(q);
}

export default function DocumentTypePicker({
  value,
  onPick,
}: {
  value: string;
  onPick: (value: string) => void;
}) {
  const copy = usePortalCopy();
  const [query, setQuery] = useState("");
  const [infoFor, setInfoFor] = useState<string | null>(null);
  const searchId = useId();
  const q = query.trim().toLowerCase();

  const allTypes = useMemo(() => buildDocumentTypes(copy), [copy]);
  const byValue = useMemo(
    () => new Map(allTypes.map((t) => [t.value as string, t])),
    [allTypes],
  );
  const commonTypes = useMemo(
    () => COMMON.map((v) => byValue.get(v)!),
    [byValue],
  );
  const otherTypes = useMemo(
    () =>
      allTypes.filter((t) => !COMMON.includes(t.value) && t.value !== "other"),
    [allTypes],
  );
  const otherItem = byValue.get("other")!;

  const groups = useMemo(() => {
    const common = q ? commonTypes.filter((t) => matches(t, q)) : commonTypes;
    const rest = q ? otherTypes.filter((t) => matches(t, q)) : otherTypes;
    return { common, rest };
  }, [commonTypes, otherTypes, q]);

  const info = infoFor ? byValue.get(infoFor) : undefined;

  const tile = (t: DocType) => (
    <div key={t.value} className="relative">
      <button
        type="button"
        aria-label={t.label}
        aria-pressed={value === t.value}
        data-testid={`doc-type-${t.value}`}
        onClick={() => onPick(t.value)}
        className={`flex h-full w-full flex-col items-start overflow-hidden rounded-xl border text-left transition ${
          value === t.value
            ? "border-blue-600 ring-2 ring-blue-600/30"
            : "border-neutral-200 hover:border-neutral-400 dark:border-neutral-700"
        }`}
      >
        <span
          aria-hidden="true"
          className="flex h-14 w-full items-center justify-center bg-neutral-100 text-2xl dark:bg-neutral-800"
        >
          {t.icon}
        </span>
        <span className="block px-2 pt-2 text-sm font-medium leading-tight">
          {t.label}
        </span>
        <span className="block px-2 pb-2 text-xs text-neutral-500">
          {t.hint}
        </span>
      </button>
      <button
        type="button"
        aria-label={copy.docPicker.moreInfo}
        title={formatTemplate(copy.docPicker.aboutTitle, { label: t.label })}
        data-testid={`doc-type-info-${t.value}`}
        aria-expanded={infoFor === t.value}
        onClick={() => setInfoFor((v) => (v === t.value ? null : t.value))}
        className="absolute right-1 top-1 inline-flex h-6 w-6 items-center justify-center rounded-full bg-white/90 text-xs font-semibold text-neutral-600 shadow hover:bg-white dark:bg-neutral-900/90 dark:text-neutral-300"
      >
        i
      </button>
    </div>
  );

  return (
    <div data-testid="doc-type-picker">
      <label htmlFor={searchId} className="sr-only">
        {copy.docPicker.searchLabel}
      </label>
      <input
        id={searchId}
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder={copy.docPicker.searchPlaceholder}
        data-testid="doc-type-search"
        className="mb-3 w-full rounded-lg border p-2 text-sm dark:bg-neutral-800"
      />

      {info && (
        <aside
          role="region"
          aria-label={formatTemplate(copy.docPicker.aboutTitle, {
            label: info.label,
          })}
          data-testid="doc-type-info-panel"
          className="mb-3 rounded-xl border border-blue-200 bg-blue-50 p-3 text-sm dark:border-blue-900 dark:bg-blue-950"
        >
          <div className="flex items-start justify-between gap-2">
            <p className="font-semibold">
              <span aria-hidden="true">{info.icon}</span> {info.label}
            </p>
            <button
              type="button"
              aria-label={copy.docPicker.closeInfo}
              onClick={() => setInfoFor(null)}
              className="text-neutral-500 hover:text-neutral-800"
            >
              ✕
            </button>
          </div>
          <p className="mt-1">{info.hint}.</p>
          <p className="mt-1 text-neutral-600 dark:text-neutral-400">
            {info.description}
          </p>
          <button
            type="button"
            data-testid="doc-type-info-choose"
            onClick={() => onPick(info.value)}
            className="mt-2 rounded-full bg-blue-600 px-4 py-1.5 text-xs font-medium text-white"
          >
            {copy.docPicker.chooseThis}
          </button>
        </aside>
      )}

      {groups.common.length > 0 && (
        <section
          aria-label={copy.docPicker.mostCommon}
          data-testid="doc-type-common"
        >
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-neutral-500">
            {copy.docPicker.mostCommon}
          </h3>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {groups.common.map(tile)}
          </div>
        </section>
      )}

      {groups.rest.length > 0 && (
        <section
          aria-label={copy.docPicker.allOtherTypes}
          data-testid="doc-type-rest"
          className="mt-4"
        >
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-neutral-500">
            {copy.docPicker.allOtherTypes}
          </h3>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {groups.rest.map(tile)}
          </div>
        </section>
      )}

      <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-3">
        {tile(otherItem)}
      </div>
      {q && groups.common.length + groups.rest.length === 0 && (
        <p
          className="mt-2 text-sm text-neutral-500"
          data-testid="doc-type-no-match"
        >
          {copy.docPicker.noMatch}
        </p>
      )}
    </div>
  );
}
