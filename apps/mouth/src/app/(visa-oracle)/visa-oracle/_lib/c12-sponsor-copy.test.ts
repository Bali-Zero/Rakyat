import { describe, expect, it } from "vitest";

import { buildEngineOutcome, SHAREABLE_SPONSOR_CODES } from "./engine-adapter";
import { VisaOracleResponseError } from "./engine-response";
import type { OracleFacts } from "./tree";
import {
  TEST_SOURCE_ID,
  makeVisaOracleResponse,
} from "./visa-oracle-test-fixture";

const code = "C12_GUARANTOR_REQUIRED";
const company = "E28A_SPONSORING_COMPANY_DECLINED";
const answers = {
  category: "business",
  business_activity: "exploring",
  business_sponsor_confirmed: "yes",
  sponsor_category: "NONE",
};
const expected = {
  yes: {
    en: "Immigration’s C12 page lists a sponsor as a requirement. You said a company or guarantor confirmed support, but selected no sponsor for your stay. Check both answers and correct any mistakes. Ask Immigration who can apply and what proof you need.",
    id: "Halaman C12 Imigrasi mencantumkan penjamin sebagai persyaratan. Anda menyatakan bahwa perusahaan atau penjamin sudah mengonfirmasi dukungan, tetapi memilih tanpa sponsor untuk masa tinggal Anda. Periksa kedua jawaban dan perbaiki jika ada yang keliru. Tanyakan kepada Imigrasi siapa yang dapat mengajukan permohonan dan bukti apa yang diperlukan.",
  },
  no: {
    en: "Immigration’s C12 page lists a sponsor as a requirement. You said support from a company or guarantor was unconfirmed and selected no sponsor for your stay. Ask Immigration who can apply and what proof you need.",
    id: "Halaman C12 Imigrasi mencantumkan penjamin sebagai persyaratan. Anda menyatakan bahwa perusahaan atau penjamin belum mengonfirmasi dukungan dan memilih tanpa sponsor untuk masa tinggal Anda. Tanyakan kepada Imigrasi siapa yang dapat mengajukan permohonan dan bukti apa yang diperlukan.",
  },
  unsure: {
    en: "Immigration’s C12 page lists a sponsor as a requirement. You were unsure whether a company or guarantor had confirmed support and selected no sponsor for your stay. Ask Immigration who can apply and what proof you need.",
    id: "Halaman C12 Imigrasi mencantumkan penjamin sebagai persyaratan. Anda belum yakin apakah perusahaan atau penjamin sudah mengonfirmasi dukungan dan memilih tanpa sponsor untuk masa tinggal Anda. Tanyakan kepada Imigrasi siapa yang dapat mengajukan permohonan dan bukti apa yang diperlukan.",
  },
  generic: {
    en: "Immigration’s C12 page lists a sponsor as a requirement. Ask Immigration who can apply and what proof you need.",
    id: "Halaman C12 Imigrasi mencantumkan penjamin sebagai persyaratan. Tanyakan kepada Imigrasi siapa yang dapat mengajukan permohonan dan bukti apa yang diperlukan.",
  },
} as const;

function present(facts: OracleFacts, codes = [code], refs = [TEST_SOURCE_ID]) {
  const response = makeVisaOracleResponse("NO_SUPPORTED_PATH");
  response.decision.no_path_reasons = codes.map((code) => ({
    code,
    rule_ids: [],
    source_refs: refs,
  }));
  const outcome = buildEngineOutcome(response, { facts });
  if (outcome.state !== "NO_SUPPORTED_PATH") throw new Error(outcome.state);
  return outcome.noPathReasons;
}

describe("C12 sponsor answers", () => {
  it("keeps the separate company refusal, order and sources", () => {
    const tail = [
      "BUSINESS_LOCAL_COMPENSATION_NOT_ALLOWED",
      "C2_PREINVESTMENT_SURVEY_SPECIAL_ROUTE",
      "VISITOR_ENTRY_NOT_ONSHORE_INVESTOR_CONVERSION",
      "D12_NOT_CONVERTIBLE",
      company,
    ];
    const facts = { ...answers, investment_sponsoring_company_confirmed: "no" };
    const reasons = present(facts, [code, ...tail]);
    expect(reasons[0]).toEqual({
      code,
      message: expected.yes,
      sourceIds: [TEST_SOURCE_ID],
    });
    expect(reasons.slice(1)).toEqual(present(facts, tail));
    expect(reasons[reasons.length - 1]?.message).toEqual({
      en: "The company in which you hold the qualifying shares declined to sponsor your E28A application.",
      id: "Perusahaan tempat Anda memiliki saham yang memenuhi syarat menyatakan tidak bersedia mensponsori permohonan E28A Anda.",
    });
    expect(SHAREABLE_SPONSOR_CODES.has(code)).toBe(false);
  });

  for (const activity of ["exploring", "exploring_meetings"]) {
    it.each(["yes", "no", "unsure"] as const)(
      "keeps the support answer %s for " + activity,
      (support) => {
        const facts = {
          ...answers,
          business_activity: activity,
          business_sponsor_confirmed: support,
        };
        for (const codes of [[code], [code, company], [company, code]]) {
          const result = present(facts, codes);
          expect(result.map((r) => r.code)).toEqual(codes);
          expect(result.find((r) => r.code === code)).toEqual({
            code,
            message: expected[support],
            sourceIds: [TEST_SOURCE_ID],
          });
        }
      },
    );
  }

  it.each([
    {},
    { ...answers, business_sponsor_confirmed: undefined },
    { ...answers, business_sponsor_confirmed: "unknown" },
    { ...answers, sponsor_category: undefined },
    { ...answers, sponsor_category: "INVESTMENT" },
    { ...answers, sponsor_category: "unsure" },
    { ...answers, category: "invest" },
    { ...answers, business_activity: "meetings" },
  ])(
    "avoids attributing answers outside the paired visit questions %o",
    (facts) => {
      expect(present(facts, [code, company])[0].message).toEqual(
        expected.generic,
      );
    },
  );

  it("explains how a sponsor can apply without assuming exclusive filing rights", () => {
    const r = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
    r.decision.candidates[0].product_code = "C12";
    r.display.candidates[0].product_code = "C12";
    r.decision.candidates[0].reason_codes = ["C12_SINGLE_ENTRY_PREINVESTMENT"];
    const outcome = buildEngineOutcome(r, { facts: answers });
    if (outcome.state !== "SUPPORTED_CANDIDATES")
      throw new Error(outcome.state);
    expect(outcome.candidates[0].decisionReasons[0].message).toEqual({
      en: "C12 covers a single visit for site surveys or a feasibility study. Immigration’s C12 page explains how a sponsor can apply for you.",
      id: "C12 mencakup satu kali kunjungan untuk survei lapangan atau studi kelayakan. Halaman C12 Imigrasi menjelaskan cara penjamin mengajukan permohonan untuk Anda.",
    });
  });

  it("does not introduce a C12 reason for another decision", () => {
    const codes = [
      "BUSINESS_LOCAL_COMPENSATION_NOT_ALLOWED",
      "VISITOR_ENTRY_NOT_ONSHORE_INVESTOR_CONVERSION",
    ];
    const facts = { ...answers, business_activity: "exploring_meetings" };
    expect(present(facts, codes).map((reason) => reason.code)).toEqual(codes);
  });

  it("still rejects a C12 reason without decisive references", () => {
    expect(() => present(answers, [code], [])).toThrow(VisaOracleResponseError);
  });
});
