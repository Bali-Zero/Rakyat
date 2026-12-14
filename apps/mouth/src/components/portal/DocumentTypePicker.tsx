"use client";

/**
 * "What document is this?" for the portal chat file flow.
 *
 * Every type is on screen at once as a tile (Google Drive grid), common ones
 * first, the rest right below them: nothing sits behind a "More" toggle. A
 * search box narrows the grid. Each tile has an info button that opens a
 * panel (Drive's details pane) saying what the document is, in plain words,
 * so a client who does not know "NIB" or "SK Kemenkumham" can still choose.
 *
 * Values are the document_type values the Vault already stores
 * (DOCUMENT_TYPE_OPTIONS); only the words shown to the client are new.
 */

import { useId, useMemo, useState } from "react";
import { DOCUMENT_TYPE_OPTIONS } from "@/lib/types/required-documents";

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

/**
 * Plain-language face of each stored type. Order inside COMMON is a
 * judgement call for visa and company clients; it is not measured from
 * upload counts.
 */
const FACE: Record<TypeValue, Omit<DocType, "value">> = {
  passport: {
    label: "Passport",
    icon: "🛂",
    hint: "The page with your photo",
    keywords: "paspor id",
  },
  photo: {
    label: "Photo of you",
    icon: "🤳",
    hint: "Recent, plain background",
    keywords: "pas foto selfie face",
  },
  bank_statement: {
    label: "Bank Statement",
    icon: "🏦",
    hint: "Last 3 months",
    keywords: "rekening koran bank",
  },
  flight_ticket: {
    label: "Flight Ticket",
    icon: "✈️",
    hint: "Booking or e-ticket",
    keywords: "tiket pesawat onward return",
  },
  npwp: {
    label: "Tax ID (NPWP)",
    icon: "🧾",
    hint: "Indonesian tax number card",
    keywords: "pajak tax npwp",
  },
  nib: {
    label: "Business ID (NIB)",
    icon: "🆔",
    hint: "Company registration number",
    keywords: "nib oss business id",
  },
  cv: {
    label: "CV / Resume",
    icon: "📝",
    hint: "Your work history",
    keywords: "curriculum vitae",
  },
  diploma: {
    label: "Diploma / Degree",
    icon: "🎓",
    hint: "School or university certificate",
    keywords: "ijazah degree",
  },
  employment_letter: {
    label: "Employment Letter",
    icon: "💼",
    hint: "Letter from your employer",
    keywords: "work job surat kerja",
  },
  police_clearance: {
    label: "Police Clearance",
    icon: "🛡️",
    hint: "Criminal record check",
    keywords: "skck background",
  },
  medical_certificate: {
    label: "Medical Certificate",
    icon: "🩺",
    hint: "Health check result",
    keywords: "health doctor",
  },
  insurance: {
    label: "Insurance",
    icon: "☂️",
    hint: "Travel or health policy",
    keywords: "asuransi",
  },
  hotel_booking: {
    label: "Hotel Booking",
    icon: "🏨",
    hint: "Where you will stay",
    keywords: "accommodation villa address",
  },
  invitation_letter: {
    label: "Invitation Letter",
    icon: "✉️",
    hint: "From your sponsor or host",
    keywords: "sponsor undangan",
  },
  business_license: {
    label: "Business License",
    icon: "📄",
    hint: "Permit for your business",
    keywords: "izin usaha license permit",
  },
  deed_of_establishment: {
    label: "Company Deed (Akta)",
    icon: "📜",
    hint: "Founding deed of the company",
    keywords: "akta pendirian deed notary",
  },
  sk_kemenkumham: {
    label: "Company Approval (SK)",
    icon: "🏛️",
    hint: "Ministry of Law approval letter",
    keywords: "sk kemenkumham ahu",
  },
  other: {
    label: "Other",
    icon: "📎",
    hint: "Anything else",
    keywords: "lain",
  },
};

const COMMON: TypeValue[] = [
  "passport",
  "photo",
  "bank_statement",
  "flight_ticket",
  "npwp",
  "nib",
];

export const DOCUMENT_TYPES: (DocType & { description: string })[] =
  DOCUMENT_TYPE_OPTIONS.map((o) => ({
    value: o.value,
    description: o.description,
    ...FACE[o.value],
  }));

const byValue = new Map(DOCUMENT_TYPES.map((t) => [t.value as string, t]));

export function documentTypeLabel(value: string): string {
  return byValue.get(value)?.label ?? "Document";
}

const COMMON_TYPES = COMMON.map((v) => byValue.get(v)!);
const OTHER_TYPES = DOCUMENT_TYPES.filter(
  (t) => !COMMON.includes(t.value) && t.value !== "other",
);
const OTHER = byValue.get("other")!;

function matches(t: DocType & { description: string }, q: string) {
  return `${t.label} ${t.hint} ${t.description} ${t.keywords ?? ""} ${t.value}`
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
  const [query, setQuery] = useState("");
  const [infoFor, setInfoFor] = useState<string | null>(null);
  const searchId = useId();
  const q = query.trim().toLowerCase();

  const groups = useMemo(() => {
    const common = q ? COMMON_TYPES.filter((t) => matches(t, q)) : COMMON_TYPES;
    const rest = q ? OTHER_TYPES.filter((t) => matches(t, q)) : OTHER_TYPES;
    return { common, rest };
  }, [q]);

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
        aria-label="More info"
        title={`About ${t.label}`}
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
        Search document types
      </label>
      <input
        id={searchId}
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search, e.g. tax, akta, ticket"
        data-testid="doc-type-search"
        className="mb-3 w-full rounded-lg border p-2 text-sm dark:bg-neutral-800"
      />

      {info && (
        <aside
          role="region"
          aria-label={`About ${info.label}`}
          data-testid="doc-type-info-panel"
          className="mb-3 rounded-xl border border-blue-200 bg-blue-50 p-3 text-sm dark:border-blue-900 dark:bg-blue-950"
        >
          <div className="flex items-start justify-between gap-2">
            <p className="font-semibold">
              <span aria-hidden="true">{info.icon}</span> {info.label}
            </p>
            <button
              type="button"
              aria-label="Close info"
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
            This is my document
          </button>
        </aside>
      )}

      {groups.common.length > 0 && (
        <section aria-label="Most common" data-testid="doc-type-common">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-neutral-500">
            Most common
          </h3>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {groups.common.map(tile)}
          </div>
        </section>
      )}

      {groups.rest.length > 0 && (
        <section
          aria-label="All other types"
          data-testid="doc-type-rest"
          className="mt-4"
        >
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-neutral-500">
            All other types
          </h3>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {groups.rest.map(tile)}
          </div>
        </section>
      )}

      <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-3">
        {tile(OTHER)}
      </div>
      {q && groups.common.length + groups.rest.length === 0 && (
        <p
          className="mt-2 text-sm text-neutral-500"
          data-testid="doc-type-no-match"
        >
          No match. Choose Other and add a note.
        </p>
      )}
    </div>
  );
}
