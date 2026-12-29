import type { Language } from "./flow";
import type { OutcomeDocument, LocalizedText } from "./outcome-view-model";
import type { VisaOracleCandidateDisplay } from "./visa-oracle-contract";

/** Legal stay evidence is independent of quote availability. An initial
 * permit quote alone never establishes the total for a longer trip. */
export interface InitialStay {
  days: number;
  coverage: "initial" | "extension" | "check";
  /** Minimum if each grant covers the full term, never a promise of approval. */
  c1Extensions?: { requested: number; minimum: number };
}

export function initialStay(
  candidate: VisaOracleCandidateDisplay,
  requested: number | null,
): { initialStay?: InitialStay } {
  const stay = candidate.stay_policy?.stay;
  if (
    !stay ||
    stay.kind !== "FIXED_DAYS" ||
    candidate.selected_duration_days != null ||
    candidate.duration_options?.length ||
    !stay.maximum_days ||
    stay.maximum_days !== stay.minimum_days ||
    !Number.isSafeInteger(stay.maximum_days) ||
    stay.maximum_days <= 0 ||
    !requested ||
    requested < 1 ||
    // Only the documented single-visit products have this comparison.
    // A recorded term can be just one of several grants for a residence
    // permit. A multi-entry trip can contain several distinct stays.
    !["A1", "B1", "C1", "C2", "C6"].includes(candidate.product_code)
  )
    return {};
  const days = stay.maximum_days;
  const ext = candidate.stay_policy.extension;
  const withinExtension =
    ext?.status === "VERIFIED" &&
    ext.allowed === true &&
    !!ext.maximum_extensions &&
    !!ext.days_per_extension &&
    ext.maximum_extensions > 0 &&
    ext.days_per_extension > 0 &&
    requested <= days + ext.maximum_extensions * ext.days_per_extension;
  return {
    initialStay: {
      days,
      // Limit the arithmetic to the C1 terms checked against Art. 95(3).
      // A different policy needs a new check, not extrapolation.
      ...(candidate.product_code === "C1" &&
      withinExtension &&
      days === 60 &&
      ext.days_per_extension === 60 &&
      ext.maximum_extensions === 2 &&
      requested > days &&
      Number.isSafeInteger(requested)
        ? {
            c1Extensions: {
              requested,
              minimum: Math.ceil((requested - days) / ext.days_per_extension),
            },
          }
        : {}),
      coverage:
        requested <= days ? "initial" : withinExtension ? "extension" : "check",
    },
  };
}

export function stayCopy(language: Language, stay?: InitialStay) {
  if (!stay) return;
  const longer = stay.coverage !== "initial";
  const id = language === "id";
  return {
    longer,
    initial: id
      ? "Masa tinggal awal hingga " + stay.days + " hari."
      : "Initial stay up to " + stay.days + " days.",
    priceLabel: id
      ? "Harga khusus untuk izin awal"
      : "Price for the initial permit only",
    condition: !longer
      ? ""
      : stay.coverage === "extension"
        ? id
          ? "Perpanjangan memerlukan persetujuan Imigrasi. Persetujuan tidak dijamin."
          : "An extension requires approval from Immigration. Approval is not guaranteed."
        : id
          ? "Konfirmasikan cara melanjutkan masa tinggal Anda sebelum bepergian."
          : "Check how to cover the rest of your stay before you travel.",
    quote: !longer
      ? ""
      : id
        ? "Minta penawaran untuk seluruh masa tinggal."
        : "Ask for a quote for the full stay.",
  };
}

export const B1_METHODS = ["online", "arrival"] as const;
export type B1Method = (typeof B1_METHODS)[number];
export const B1_TICKET_SOURCE = {
  url: "https://www.peraturan.go.id/filespengundangan/permenkumham-no-11-tahun-2024.pdf#page=14",
  title: "Permenkumham 11/2024 · Pasal 27 (2)–(3)",
  effective: "2024-05-03",
  checked: "2026-12-29",
};

// Only separate an upload instruction when both translations agree.
// Unrecognised requirements remain visible in both channels.
function method({ en, id }: LocalizedText) {
  const photo =
    en.startsWith("For an online application, upload a colour photograph") &&
    id.startsWith("Untuk permohonan daring, unggah pasfoto berwarna");
  if (photo || isTicket({ en, id })) return "online";
  if (
    en.startsWith("If applying and paying on arrival,") &&
    id.startsWith("Jika mengajukan dan membayar saat kedatangan,")
  )
    return "arrival";
  return null;
}

function isTicket({ en, id }: LocalizedText) {
  return (
    en.startsWith(
      "For an online application, upload a return or onward ticket.",
    ) &&
    id.startsWith(
      "Untuk permohonan daring, unggah tiket kembali atau tiket terusan ke negara lain.",
    )
  );
}

function atBorder(document: OutcomeDocument): OutcomeDocument | undefined {
  if (!isTicket(document.label)) return;
  // Uploading a file and bringing the ticket are separate actions.
  return {
    ...document,
    id: document.id + ":border",
    label: {
      en: "Bring a return or onward ticket to show on arrival. Crew stopping to join their vessel and continue to another country are exempt.",
      id: "Bawa tiket kembali atau tiket terusan ke negara lain untuk ditunjukkan saat kedatangan. Pengecualian berlaku bagi awak alat angkut yang singgah untuk bergabung dengan kapalnya dan melanjutkan perjalanan ke negara lain.",
    },
  };
}

export function filingMethods(
  code: string,
  documents: readonly OutcomeDocument[],
) {
  if (
    code !== "B1" ||
    !B1_METHODS.every((m) => documents.some((d) => method(d.label) === m))
  )
    return;
  const online = documents.filter((d) => method(d.label) !== "arrival");
  const arrival = documents.flatMap((d) =>
    method(d.label) !== "online" ? [d] : (atBorder(d) ?? []),
  );
  return { online, arrival };
}
