import { familyAgeCheck, separateVisit } from "./family-dates";
import { nextStepsFor } from "./engine-adapter";
import {
  excludesOrdinaryFamilyPermit,
  isFamilyReunificationBasis,
} from "./flow";
import { STAY_PERMIT_CODES, type OracleFacts } from "./tree";
import type { VisaOracleEvaluateResponse } from "./visa-oracle-contract";
import type {
  HumanReviewOutcome,
  InterviewAssumption,
  LocalizedText,
  OutcomeReason,
  TemporarilyUnavailableOutcome,
} from "./outcome-view-model";

const OUTAGE_MESSAGES: Record<
  "CLIENT_GUARD" | "NETWORK_FAILURE" | "SHADOW",
  LocalizedText
> = {
  CLIENT_GUARD: {
    en: "This interview contains information that cannot be handled safely here. No evaluation was submitted.",
    id: "Wawancara ini berisi informasi yang tidak dapat ditangani dengan aman di sini. Tidak ada evaluasi yang dikirim.",
  },
  NETWORK_FAILURE: {
    en: "The decision service did not return a usable response. No visa path is shown.",
    id: "Layanan keputusan tidak memberikan respons yang dapat digunakan. Tidak ada jalur visa yang ditampilkan.",
  },
  SHADOW: {
    en: "Your assessment was recorded for verification; no visa path is shown in this mode.",
    id: "Penilaian Anda dicatat untuk verifikasi; tidak ada jalur visa yang ditampilkan dalam mode ini.",
  },
};

interface FallbackOptions {
  code: string;
  assumptions?: readonly InterviewAssumption[];
  retryable?: boolean;
}

function buildFallback(
  provenance: "CLIENT_GUARD" | "NETWORK_FAILURE" | "SHADOW",
  options: FallbackOptions,
): TemporarilyUnavailableOutcome {
  const retryable = options.retryable ?? provenance === "NETWORK_FAILURE";
  return {
    state: "TEMPORARILY_UNAVAILABLE",
    provenance,
    assessment: null,
    candidates: [],
    pathsRemaining: 0,
    assumptions: options.assumptions ?? [],
    sources: [],
    nextSteps: nextStepsFor(
      retryable ? "TEMPORARILY_UNAVAILABLE" : "HUMAN_REVIEW_REQUIRED",
    ),
    conditions: [],
    outage: {
      code: options.code,
      message: OUTAGE_MESSAGES[provenance],
      retryable,
    },
  };
}

/** A local operational hold, visibly not an engine decision. */
export function buildClientGuardOutcome(
  options: FallbackOptions,
): TemporarilyUnavailableOutcome {
  return buildFallback("CLIENT_GUARD", { ...options, retryable: false });
}

// A positive product match alone cannot verify the selected in-country
// process. Withhold the entire result when that channel conflicts with
// the declared permit. Never turn this into an alternative visa decision.
function stayChannelCheck(facts: OracleFacts): LocalizedText | null {
  if (facts.in_indonesia !== "yes") return null;
  const status = facts.current_status_code;
  const exempt = status === "A1" || status === "ITK_FROM_BVK";
  // Permenkumham 22/2023 arts. 162(2), 163(2)(a)-(b).
  if (
    facts.application_channel === "ONSHORE_CONVERSION" &&
    (exempt || status === "B1")
  ) {
    return {
      en: "We can’t verify that you can change your current stay permit directly in Indonesia. Check the permit and application method you selected, or ask an advisor to review them.",
      id: "Kami belum dapat memastikan apakah status izin tinggal Anda saat ini bisa diubah langsung di Indonesia. Periksa izin dan cara pengajuan yang Anda pilih, atau tanyakan kepada konsultan.",
    };
  }
  // Permenkumham 11/2024 art. 94A(2). Visa on arrival, ITAS and ITAP
  // have a separate route. An existing ITK Peralihan is not a request for one.
  if (
    facts.application_channel === "STATUS_BRIDGING" &&
    (exempt ||
      status === "C1" ||
      status === "C2" ||
      status === "C6" ||
      status === "ITK_FROM_VISIT_C" ||
      status === "ITK_FROM_VISIT_D")
  ) {
    return {
      en: "We can’t verify a bridging application from your current stay permit. Check the permit and application method you selected, or ask an advisor to review them.",
      id: "Kami belum dapat memastikan apakah Anda bisa mengajukan izin tinggal peralihan dengan izin tinggal Anda saat ini. Periksa izin dan cara pengajuan yang Anda pilih, atau tanyakan kepada konsultan.",
    };
  }
  return null;
}

const UPDATED_ELIGIBILITY_PRODUCTS = new Set(["E33G", "E31E", "E31H"]);

/** Suppress a response from the old reader, including a forward rollback that
 * names a route contradicted by the applicant's answers. */
export function pendingEligibilityPolicy(
  response: VisaOracleEvaluateResponse,
  assumptions: readonly InterviewAssumption[],
  facts: OracleFacts,
): TemporarilyUnavailableOutcome | null {
  if (
    response.mode === "ENGINE" &&
    response.decision.state === "SUPPORTED_CANDIDATES"
  ) {
    const message = stayChannelCheck(facts);
    if (message) {
      const hold = buildClientGuardOutcome({
        code: "STAY_CHANNEL_CHECK",
        assumptions,
      });
      return { ...hold, outage: { ...hold.outage, message } };
    }
  }
  const sequence = response.decision.rule_pack?.sequence ?? 0;
  if (
    response.mode !== "ENGINE" ||
    response.decision.state !== "SUPPORTED_CANDIDATES"
  )
    return null;
  // A sponsor's own family permit needs verification before displaying
  // these results (Permenkumham 11/2024, arts. 33(7) and 101(6)).
  // E31B/J have no Golden Visa question. Do not apply E31E/H's wider
  // permit list to them. Never remove individual candidates or re-rank.
  const checkSponsor =
    response.decision.candidates.some(
      ({ product_code }) => product_code === "E31B" || product_code === "E31J",
    ) &&
    (isFamilyReunificationBasis(facts.family_sponsor_permit_basis) ||
      STAY_PERMIT_CODES.some(
        (code) =>
          code === facts.family_sponsor_status_code && code.startsWith("E31"),
      ));
  if (
    !checkSponsor &&
    !response.decision.candidates.some(({ product_code: code }) => {
      if (!UPDATED_ELIGIBILITY_PRODUCTS.has(code)) return false;
      if (sequence < 35) return true;
      if (code === "E33G") {
        return (
          facts.remote_foreign_employment_agreement_confirmed !== "yes" ||
          facts.remote_employer_country === "ID" ||
          facts.work_payer !== "no"
        );
      }
      return (
        facts.family_sponsor_golden_visa_confirmed !== "no" ||
        excludesOrdinaryFamilyPermit(facts.family_sponsor_status_code) ||
        isFamilyReunificationBasis(facts.family_sponsor_permit_basis)
      );
    })
  ) {
    const message = familyAgeCheck(response, facts);
    if (!message || separateVisit(response, facts)) return null;
    const ageHold = buildClientGuardOutcome({
      code: "FAMILY_AGE_CHECK",
      assumptions,
    });
    return { ...ageHold, outage: { ...ageHold.outage, message } };
  }
  const hold = buildFallback("CLIENT_GUARD", {
    code: "ELIGIBILITY_POLICY_UPDATE",
    assumptions,
    retryable: !checkSponsor,
  });
  return {
    ...hold,
    outage: {
      ...hold.outage,
      message: checkSponsor
        ? {
            en: "We can’t verify this result without checking your sponsor’s stay permit. You can ask an advisor to check which family route applies.",
            id: "Kami perlu memeriksa izin tinggal penjamin Anda untuk memastikan hasil ini. Anda dapat meminta konsultan memeriksa jalur keluarga yang sesuai.",
          }
        : {
            en: "Immigration eligibility checks for this route are being updated. Please try again later or ask an advisor to review your case.",
            id: "Pemeriksaan kelayakan imigrasi untuk jalur ini sedang diperbarui. Silakan coba lagi nanti atau minta konsultan meninjau kasus Anda.",
          },
    },
  };
}

/** A transport/parser failure, visibly not an engine decision. */
export function buildNetworkFailureOutcome(
  options: FallbackOptions,
): TemporarilyUnavailableOutcome {
  return buildFallback("NETWORK_FAILURE", options);
}

/** SHADOW submits and compares, but never exposes backend or preview paths. */
export function buildShadowOutcome(
  options: Omit<FallbackOptions, "retryable">,
): TemporarilyUnavailableOutcome {
  return buildFallback("SHADOW", { ...options, retryable: false });
}

const DEGRADED_REVIEW_REASON: OutcomeReason = {
  code: "CLIENT_UNABLE_TO_VERIFY_DETAIL",
  message: {
    en: "A Bali Zero advisor can review your full case by hand. Some supporting detail could not be safely verified in this browser, so it is not shown here.",
    id: "Konsultan Bali Zero dapat meninjau kasus Anda secara lengkap. Beberapa detail pendukung tidak dapat diverifikasi dengan aman di browser ini, sehingga tidak ditampilkan di sini.",
  },
  sourceIds: [],
};

/**
 * The server unambiguously returned `decision.state: "HUMAN_REVIEW_REQUIRED"`
 * with `outage: null` — an evaluation genuinely happened and a human review
 * was genuinely triggered — but some other part of the payload (an
 * individual review reason's source citation, most often) failed this
 * client's own stricter verification and was rejected before it could be
 * rendered. This is NOT "no evaluation was submitted": that claim must stay
 * reserved for TEMPORARILY_UNAVAILABLE/network/parse failures where the
 * server's decision is genuinely unknown. Candidates stay empty and no
 * citation is fabricated; only the honest, generic review copy is shown.
 */
export function buildDegradedHumanReviewOutcome(options: {
  assumptions?: readonly InterviewAssumption[];
}): HumanReviewOutcome {
  return {
    provenance: "CLIENT_GUARD",
    assessment: null,
    state: "HUMAN_REVIEW_REQUIRED",
    candidates: [],
    pathsRemaining: 1,
    assumptions: options.assumptions ?? [],
    sources: [],
    nextSteps: nextStepsFor("HUMAN_REVIEW_REQUIRED"),
    conditions: [],
    reviewReasons: [DEGRADED_REVIEW_REASON],
  };
}
