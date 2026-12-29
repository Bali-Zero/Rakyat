import { mapStayDays } from "./fact-mapper";
import { ageYearsAt, isMinor } from "./flow";
import { baliCalendarDate, type OracleFacts } from "./tree";
import type { VisaOracleEvaluateResponse } from "./visa-oracle-contract";
import type { LocalizedText, OutcomeReason } from "./outcome-view-model";

// Evidence check on an already positive engine response. Never choose a
// product or decide whether any grant or individual exception applies.
// Permenkumham 11/2024, art. 105(8)(e),(g)-(i), pp. 36–37.
// https://peraturan.bpk.go.id/Download/344251/Permenkumham%20Nomor%2011%20Tahun%202024.pdf#page=36
// Effective 2024-05-03, checked 2026-12-29.
export function familyAgeCheck(
  response: VisaOracleEvaluateResponse,
  facts: OracleFacts,
): LocalizedText | null {
  const { candidates, evaluated_at } = response.decision;
  if (candidates.some((c) => c.product_code === "E31G")) {
    // The current interview knows the parent's birth date, never that
    // of the Indonesian child. Do not infer either age from the other.
    return {
      en: "We can’t verify this family route without checking the age of the Indonesian child you plan to join. Ask Immigration to confirm the age requirement.",
      id: "Kami belum dapat memastikan jalur keluarga ini tanpa memeriksa usia anak Anda yang berkewarganegaraan Indonesia. Tanyakan syarat usia kepada Imigrasi.",
    };
  }
  const children = candidates.filter((c) => c.product_code === "E31E");
  if (!children.length) return null;
  const hold = {
    en: "We can’t verify that the proposed stay and permit lengths fit before the child turns 18. Check the planned dates and the parent’s permit with Immigration.",
    id: "Kami belum dapat memastikan apakah masa tinggal dan pilihan durasi izin sesuai sebelum anak berusia 18 tahun. Periksa tanggal rencana tinggal dan izin orang tua dengan Imigrasi.",
  };
  const at = evaluated_at ? new Date(evaluated_at) : null;
  const day = at && baliCalendarDate(at);
  const birth = facts.birth_date;
  if (!at || !day || ageYearsAt(birth, at) === null || !isMinor(birth, at))
    return hold;
  const requested = mapStayDays(facts);
  if (children.length !== 1) return hold;
  const permit = response.display.candidates.find(
    (c) =>
      c.product_version_id === children[0].product_version_id &&
      c.product_code === "E31E",
  );
  if (!permit) return hold;
  const terms = [
    permit.selected_duration_days,
    permit.stay_policy?.stay.maximum_days,
    ...(permit.duration_options ?? []).map((o) => o.days),
  ].filter((n): n is number => n != null);
  // Use the earliest possible start as a lower bound. If a duration
  // reaches the boundary even then, the interface cannot substantiate it.
  // A 730-day option is displayed as two years. Check both readings.
  const reachesBoundary = (days: number, asPermit: boolean) => {
    if (!Number.isSafeInteger(days) || days <= 0) return true;
    const end = new Date(day);
    end.setUTCDate(end.getUTCDate() + days);
    if (!Number.isFinite(end.getTime()) || !isMinor(birth, end)) return true;
    if (asPermit && days % 365 === 0) {
      const anniversary = new Date(day);
      anniversary.setUTCFullYear(day.getUTCFullYear() + days / 365);
      return (
        !Number.isFinite(anniversary.getTime()) || !isMinor(birth, anniversary)
      );
    }
    return false;
  };
  return !terms.length ||
    terms.some((days) => reachesBoundary(days, true)) ||
    (requested.status === "KNOWN" && reachesBoundary(requested.value, false))
    ? hold
    : null;
}

// Only a distinct C1 already returned for this overseas interview is
// independent of the family age check. Do not select or substitute a visa.
export function separateVisit(
  response: VisaOracleEvaluateResponse,
  facts: OracleFacts,
) {
  const paths = response.decision.candidates;
  return (
    response.mode === "ENGINE" &&
    facts.in_indonesia === "no" &&
    paths.length === 2 &&
    paths.some((c) => c.product_code === "C1") &&
    paths.some((c) => c.product_code === "E31E" || c.product_code === "E31G") &&
    new Set(paths.map((c) => c.product_version_id)).size === 2 &&
    paths.every((c) =>
      response.display.candidates.some(
        (d) =>
          d.product_code === c.product_code &&
          d.product_version_id === c.product_version_id,
      ),
    )
  );
}

// Even a term short enough today depends on the actual entry date and
// the sponsoring relative's permit. The interview does not know its end.
export function familyPermitNote(code: string): {
  notes?: readonly OutcomeReason[];
} {
  const message =
    code === "E31E"
      ? {
          en: "Check the proposed dates against the child’s 18th birthday and the parent’s permit expiry. The actual stay may be shorter.",
          id: "Periksa tanggal rencana tinggal terhadap ulang tahun ke-18 anak dan masa berlaku izin tinggal orang tua. Masa tinggal sebenarnya bisa lebih singkat.",
        }
      : code === "E31H"
        ? {
            en: "Check when your child’s stay permit expires. Your actual stay may be shorter.",
            id: "Periksa kapan izin tinggal anak Anda berakhir. Masa tinggal Anda bisa lebih singkat.",
          }
        : code === "E31J"
          ? {
              en: "Check when your sibling’s stay permit expires. Your actual stay may be shorter.",
              id: "Periksa kapan izin tinggal saudara kandung Anda berakhir. Masa tinggal Anda bisa lebih singkat.",
            }
          : null;
  return message
    ? { notes: [{ code: "FAMILY_PERMIT_DATES", message, sourceIds: [] }] }
    : {};
}
