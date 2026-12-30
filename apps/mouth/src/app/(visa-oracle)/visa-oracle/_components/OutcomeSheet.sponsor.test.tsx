import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { buildEngineOutcome } from "../_lib/engine-adapter";
import type { Language } from "../_lib/flow";
import type { OracleFacts } from "../_lib/tree";
import { makeVisaOracleResponse } from "../_lib/visa-oracle-test-fixture";
import { OutcomeSheet } from "./OutcomeSheet";

function result(code: string, facts: OracleFacts) {
  const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
  response.decision.candidates[0].product_code = code;
  response.display.candidates[0].product_code = code;
  response.decision.notices = [
    {
      code: "DISCLOSED_HEALTH_CONCERN_CONDITION",
      rule_ids: [],
      source_refs: [],
    },
  ];
  return buildEngineOutcome(response, { facts });
}

async function copyResult(
  language: Language,
  outcome: ReturnType<typeof buildEngineOutcome>,
  facts: OracleFacts,
) {
  render(<OutcomeSheet language={language} outcome={outcome} facts={facts} />);
  const copy = vi.mocked(navigator.clipboard.writeText);
  copy.mockClear();
  fireEvent.click(
    screen.getByRole("button", {
      name: language === "id" ? "Salin ringkasan" : "Copy summary",
    }),
  );
  await waitFor(() => expect(copy).toHaveBeenCalledTimes(1));
  return copy.mock.calls[0][0];
}

const cases: [string, OracleFacts, string][] = [
  ["E33F", { retirement_penjamin_confirmed: "no" }, "E33F_PENJAMIN_NOTE"],
  [
    "E31A",
    { family_sponsor_confirmed: "no" },
    "E31A_FAMILY_SPONSOR_NOT_CONFIRMED",
  ],
  [
    "E28A",
    { investment_sponsoring_company_confirmed: "unconfirmed" },
    "E28A_SPONSORING_COMPANY_NOT_CONFIRMED",
  ],
];

describe.each<Language>(["en", "id"])("%s sponsor requirements", (language) => {
  it.each([
    [
      "investment.sponsoring_company_confirmed",
      "investment_sponsoring_company_confirmed",
    ],
    ["family.sponsor_confirmed", "family_sponsor_confirmed"],
  ] as const)(
    "copies the outstanding %s question without sharing unrelated missing inputs",
    async (path, questionId) => {
      const response = makeVisaOracleResponse("NEEDS_INPUT");
      response.decision.missing_facts = [path, "intent.stay_days"];
      const facts = {};
      const outcome = buildEngineOutcome(response, {
        facts,
        editableQuestionIds: [questionId, "stay_days"],
      });
      if (outcome.state !== "NEEDS_INPUT")
        throw new Error("Expected a request for input");
      const summary = await copyResult(language, outcome, facts);
      expect(summary).toContain(outcome.missingInputs[0].message[language]);
      expect(summary).not.toContain(outcome.missingInputs[1].message[language]);
    },
  );
  it.each([
    "E31A_FAMILY_SPONSOR_NOT_CONFIRMED",
    "E28A_SPONSORING_COMPANY_NOT_CONFIRMED",
  ])(
    "copies the sponsor requirement when %s explains a dead end",
    async (code) => {
      const response = makeVisaOracleResponse("NO_SUPPORTED_PATH");
      response.decision.no_path_reasons[0].code = code;
      response.decision.notices = [
        {
          code: "DISCLOSED_HEALTH_CONCERN_CONDITION",
          rule_ids: [],
          source_refs: [],
        },
      ];
      const outcome = buildEngineOutcome(response);
      if (outcome.state !== "NO_SUPPORTED_PATH")
        throw new Error("Expected a dead end");
      const requirement = outcome.noPathReasons[0].message[language];
      const summary = await copyResult(language, outcome, {});
      expect(screen.getByText(requirement)).toBeInTheDocument();
      expect(summary).toContain(requirement);
      expect(summary).not.toContain(outcome.conditions[0].message[language]);
    },
  );
  it.each([
    [
      "work.foreign_employment_agreement_confirmed",
      "remote_foreign_employment_agreement_confirmed",
      /employment agreement|perjanjian kerja/i,
    ],
    [
      "family.sponsor_golden_visa_confirmed",
      "family_sponsor_golden_visa_confirmed",
      /Golden Visa/i,
    ],
  ] as const)(
    "gives evidence guidance when %s is still unverified",
    (path, questionId, hint) => {
      const response = makeVisaOracleResponse("NEEDS_INPUT");
      response.decision.missing_facts = [path];
      const facts = { [questionId]: "unsure" };
      const outcome = buildEngineOutcome(response, {
        facts,
        editableQuestionIds: [questionId],
      });
      const { container } = render(
        <OutcomeSheet
          language={language}
          outcome={outcome}
          facts={facts}
          onEditMissingInput={vi.fn()}
          onAskMissingInput={vi.fn()}
        />,
      );
      expect(
        container.querySelector(".oracle-action-list li"),
      ).toHaveTextContent(hint);
      expect(
        container.querySelector(".oracle-action-list li button"),
      ).toBeNull();
    },
  );
  it.each(["E31E", "E31H"])(
    "shows the initial visa filing evidence and official document source for %s",
    (code) => {
      const facts = { in_indonesia: "no" };
      const outcome = result(code, facts);
      if (outcome.state !== "SUPPORTED_CANDIDATES")
        throw new Error("Expected a candidate");
      const candidate = { ...outcome.candidates[0], documents: [] };
      render(
        <OutcomeSheet
          language={language}
          outcome={{ ...outcome, candidates: [candidate] }}
          facts={facts}
        />,
      );
      expect(screen.getByText(initialTitle)).toBeInTheDocument();
      expect(screen.getByText(/USD 2[,.]000/)).toBeInTheDocument();
      const source = screen.getByRole("link", {
        name: /Immigration website|situs Imigrasi/i,
      });
      expect(source).toHaveAttribute(
        "href",
        "https://www.imigrasi.go.id/wna/daftar-visa-indonesia/" + code,
      );
    },
  );
  const familyConversion = {
    in_indonesia: "yes",
    holds_stay_permit: "no",
    current_status_code: "C1",
    wants_onshore_conversion: "yes",
    application_channel: "ONSHORE_CONVERSION",
  };

  function showFiling(code: string, facts: OracleFacts, structured = false) {
    const outcome = result(code, facts);
    if (outcome.state !== "SUPPORTED_CANDIDATES")
      throw new Error("Expected a candidate");
    const document = {
      id: "document",
      status: "REQUIRED" as const,
      label: { en: "Family record", id: "Dokumen keluarga" },
      sourceIds: [],
    };
    const candidate = {
      ...outcome.candidates[0],
      documents: structured ? [document] : [],
    };
    const view = render(
      <OutcomeSheet
        language={language}
        outcome={{ ...outcome, candidates: [candidate] }}
        facts={facts}
      />,
    );
    return view.container.querySelector("article")!;
  }

  const methodTitle =
    language === "en" ? "Check how to apply" : "Periksa cara pengajuan";
  const initialTitle =
    language === "en" ? "Initial visa application" : "Permohonan visa awal";
  const conversionPage =
    "https://www.imigrasi.go.id/id/saat-berada-di-indonesia";

  for (const code of ["E31E", "E31H"]) {
    it.each(["C1", "C2", "C6", "ITK_FROM_VISIT_C", "ITK_FROM_VISIT_D"])(
      code +
        " points to the status change process for %s without importing the entry checklist",
      (permit) => {
        const card = showFiling(code, {
          ...familyConversion,
          current_status_code: permit,
        });
        expect(card).toHaveTextContent("(ITK)");
        expect(card).toHaveTextContent("(ITAS)");
        expect(card).not.toHaveTextContent(/USD 2[,.]000/);
        expect(card.querySelector('a[href$="/' + code + '"]')).toBeNull();
        expect(
          card.querySelector('a[href="' + conversionPage + '"]'),
        ).toHaveAttribute("rel", "noopener noreferrer");
        expect(card.querySelector('a[href$="#page=98"]')).toHaveTextContent(
          /(Art\.|Pasal) 168/,
        );
        expect(card).toHaveTextContent("2023-08-24");
      },
    );

    const missingStatus = { ...familyConversion } as OracleFacts;
    delete missingStatus.current_status_code;
    const uncertain: OracleFacts[] = [
      {},
      { in_indonesia: "unsure" },
      { in_indonesia: "no", application_channel: "STATUS_BRIDGING" },
      { in_indonesia: "yes", wants_onshore_conversion: "yes" },
      missingStatus,
      { ...familyConversion, current_status_code: "ITK_PERALIHAN" },
      { ...familyConversion, current_status_code: "other" },
      { ...familyConversion, current_status_code: "A1" },
      { ...familyConversion, current_status_code: "unsure" },
      { ...familyConversion, stay_permit_code: "E23" },
      { ...missingStatus, holds_stay_permit: "yes", stay_permit_code: "E23" },
      { ...familyConversion, application_channel: "STATUS_BRIDGING" },
      { ...familyConversion, application_channel: "OFFSHORE" },
      { ...familyConversion, wants_onshore_conversion: "unsure" },
      { ...familyConversion, wants_onshore_conversion: "no" },
    ];
    it.each(uncertain.map((facts) => [facts] as const))(
      code + " asks to verify the filing process for case %#",
      (facts) => {
        const card = showFiling(code, facts);
        expect(card).toHaveTextContent(methodTitle);
        expect(card).not.toHaveTextContent(/USD 2[,.]000/);
        expect(card.querySelector('a[href$="/' + code + '"]')).toBeNull();
        expect(
          card.querySelector('a[href="' + conversionPage + '"]'),
        ).toBeNull();
      },
    );

    it(
      code +
        " keeps the initial guide for an explicit application after departure",
      () => {
        const card = showFiling(code, {
          ...familyConversion,
          application_channel: "OFFSHORE",
          wants_onshore_conversion: "no",
        });
        expect(card).toHaveTextContent(initialTitle);
        expect(card).toHaveTextContent(/USD 2[,.]000/);
        expect(
          card.querySelector('a[href="' + conversionPage + '"]'),
        ).toBeNull();
      },
    );

    it(
      code + " preserves structured rows instead of adding a second checklist",
      () => {
        const card = showFiling(code, familyConversion, true);
        expect(
          card.querySelector('input[type="checkbox"]'),
        ).toBeInTheDocument();
        expect(card).toHaveTextContent(
          language === "en" ? "Family record" : "Dokumen keluarga",
        );
        expect(card).not.toHaveTextContent(methodTitle);
        expect(card).not.toHaveTextContent(initialTitle);
        expect(
          card.querySelector('a[href="' + conversionPage + '"]'),
        ).toBeNull();
      },
    );
  }

  it("does not apply the fallback to other products", () => {
    const card = showFiling("E31A", familyConversion);
    expect(card).not.toHaveTextContent(methodTitle);
    expect(card).not.toHaveTextContent(initialTitle);
    expect(card.querySelector('a[href="' + conversionPage + '"]')).toBeNull();
  });

  it.each(cases)(
    "preserves the %s sponsor requirement when copying the result",
    async (code, facts, reasonCode) => {
      const outcome = result(code, facts);
      const note = outcome.conditions.find((item) => item.code === reasonCode);
      expect(note).toBeDefined();
      const summary = await copyResult(language, outcome, facts);
      expect(screen.getByText(note!.message[language])).toBeInTheDocument();
      expect(summary).toContain(note!.message[language]);
      expect(summary).not.toContain(outcome.conditions[0].message[language]);
    },
  );
});

it.each<[string, OracleFacts, boolean]>([
  ["E31A", { family_spouse_application_support_confirmed: "yes" }, false],
  ["E31A", { family_sponsor_confirmed: "yes" }, true],
  ["E31A", {}, true],
  [
    "E28A",
    {
      sponsor_category: "INVESTMENT",
      investment_sponsoring_company_confirmed: "yes",
    },
    false,
  ],
  [
    "E28A",
    {
      sponsor_category: "NONE",
      investment_sponsoring_company_confirmed: "yes",
    },
    true,
  ],
  ["E28A", { family_sponsor_confirmed: "yes" }, true],
  ["E28B", { sponsor_category: "NONE" }, false],
])(
  "only qualifies a %s recommendation when its own sponsor is unconfirmed",
  (code, facts, expected) => {
    const notes = result(code, facts).conditions.filter(
      (item) => item.code !== "DISCLOSED_HEALTH_CONCERN_CONDITION",
    );
    expect(notes).toHaveLength(expected ? 1 : 0);
  },
);
