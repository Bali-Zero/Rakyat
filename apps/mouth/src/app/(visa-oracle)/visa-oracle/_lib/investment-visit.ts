import type { LocalizedText, OutcomeCandidate } from "./outcome-view-model";
import type { Language } from "./flow";
import { translate } from "./i18n";
import type {
  VisaOracleCandidateDisplay,
  VisaOracleEvaluateResponse,
} from "./visa-oracle-contract";

type Quote = VisaOracleEvaluateResponse["decision"]["quotes"][number];
interface VisitCopy {
  tagline?: LocalizedText;
  c12Extension?: boolean;
  priceScope?: LocalizedText;
}

// Immigration, visa type and length of stay, checked 2026-12-29.
// https://www.imigrasi.go.id/id/detail-visa/c12-visa-kunjungan-pra-investasi
// https://www.imigrasi.go.id/id/detail-visa/d12-visa-kunjungan-pra-investasi
// Permenkumham 11/2024, art. 95(4), effective 2024-05-03, checked 2026-12-29.
// https://peraturan.bpk.go.id/Download/344251/Permenkumham%20Nomor%2011%20Tahun%202024.pdf#page=30
// The general extension sentence in a C12 tagline does not establish a
// sequence of shorter grants. Use the structured terms for this decision.
// Do not derive eligibility, a number of extensions or a price from a name.
export function investmentVisit(
  c: VisaOracleCandidateDisplay,
  days: number | null,
  quote: Quote | null,
): VisitCopy {
  if (c.product_code === "C12") {
    const stay = c.stay_policy?.stay;
    const ext = c.stay_policy?.extension;
    const documented =
      stay?.kind === "FIXED_DAYS" &&
      stay.minimum_days === 60 &&
      stay.maximum_days === 180 &&
      c.selected_duration_days == null &&
      !c.duration_options?.length &&
      c.extension_required !== true &&
      ext?.status === "VERIFIED" &&
      ext.allowed === true &&
      // The service's uncounted extension policy has zero and null here.
      ((ext.maximum_extensions === 0 && ext.days_per_extension === null) ||
        (ext.maximum_extensions === 1 && ext.days_per_extension === 180));
    if (!documented)
      return {
        tagline: {
          en: "Check the initial stay and any extension with Immigration before you make travel plans.",
          id: "Periksa masa tinggal awal dan ketentuan perpanjangan dengan Imigrasi sebelum merencanakan perjalanan.",
        },
      };
    const tagline =
      days && days > 180
        ? {
            en: "Your visit is longer than the initial stay of up to 180 days. Plan for a separate extension request. Approval is required.",
            id: "Kunjungan Anda melebihi masa tinggal awal hingga 180 hari. Ajukan perpanjangan secara terpisah. Persetujuan Imigrasi diperlukan.",
          }
        : days && days > 60
          ? {
              en:
                "For this " +
                days +
                "-day visit, ask Immigration about the 180-day C12 option.",
              id:
                "Untuk kunjungan " +
                days +
                " hari ini, tanyakan kepada Imigrasi tentang opsi C12 selama 180 hari.",
            }
          : {
              en: "C12 covers one entry. Your initial stay depends on the permit granted on arrival, up to 60 or 180 days.",
              id: "C12 berlaku untuk satu kali masuk. Masa tinggal awal mengikuti izin yang diberikan saat tiba, hingga 60 atau 180 hari.",
            };
    return { tagline, c12Extension: true };
  }
  if (c.product_code !== "D12") return c.tagline ? { tagline: c.tagline } : {};
  // D12 already has a verified summary derived from its policy. Do not
  // repeat a free-text tagline that can contradict the structured terms.
  if (!quote) return {};
  return {
    priceScope: {
      en: "This quote covers the one-year visa application. Ask for a separate quote for extension fees.",
      id: "Penawaran ini untuk pengajuan visa satu tahun. Minta penawaran terpisah untuk biaya perpanjangan.",
    },
  };
}

// The quoted application and the signed stay terms must describe the
// same option. A verified price is not evidence that an extension is allowed.
export function documentedD12Terms(c: VisaOracleCandidateDisplay): boolean {
  const stay = c.stay_policy?.stay;
  const extension = c.stay_policy?.extension;
  return (
    c.product_code === "D12" &&
    stay?.kind === "FIXED_DAYS" &&
    stay.minimum_days === 180 &&
    stay.maximum_days === 180 &&
    extension?.status === "VERIFIED" &&
    extension.allowed === true &&
    extension.maximum_extensions === 1 &&
    extension.days_per_extension === 180
  );
}

// A D12 quote has no separate term selector in the active contract.
// Only the exact application item establishes the scope of this total.
export function annualD12(quote: Quote, evaluatedAt: string) {
  const at = Date.parse(evaluatedAt);
  return (
    quote.status === "AVAILABLE" &&
    Date.parse(quote.quoted_at) <= at &&
    (quote.valid_until === null || at < Date.parse(quote.valid_until)) &&
    quote.pricing_key.category === "multiple_entry_visas" &&
    quote.pricing_key.item_key === "D12 Business Investigation (1 Year)"
  );
}

// Further reading, not additional citations from the signed decision.
export function investmentReferences(c: OutcomeCandidate, lang: Language) {
  const c12 = c.code === "C12" && c.c12Extension;
  const d12 =
    c.code === "D12" &&
    c.notes?.some((note) => note.code === "D12_VISIT_EXTENSION");
  if (!c12 && !d12) return [];
  const checked = (lang === "id" ? "Diperiksa" : "Checked") + " 2026-12-29";
  const law = {
    title:
      "Permenkumham 11/2024 · " +
      (lang === "id" ? "Pasal " : "Art. ") +
      "95(4)",
    url: "https://peraturan.bpk.go.id/Download/344251/Permenkumham%20Nomor%2011%20Tahun%202024.pdf#page=30",
    detail:
      (lang === "id" ? "Berlaku" : "Effective") + " 2024-05-03 · " + checked,
  };
  return c12
    ? [
        law,
        {
          title: translate(lang, "outcome.c12_extension_source"),
          url: "https://palembang.imigrasi.go.id/web/izin-tinggal-keimigrasian/1DKlHi0TLEx9ygcs85_IKaGc7DQ-AmuBx-Yjz6XPGx4",
          detail: checked,
        },
      ]
    : [law];
}
