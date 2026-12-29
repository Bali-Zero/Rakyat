import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { vi } from "vitest";
import type { ComponentProps } from "react";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import {
  OutcomeSheet,
  SYSTEM_REVIEW_REASON_CODES,
  demonstratedReviewCauses,
} from "./OutcomeSheet";
import {
  PROHIBITED_ACTIVITY_COPY,
  PROHIBITED_ACTIVITY_PRODUCT_COPY,
  E33F_E33E_DEPOSIT_NOTE_CODE,
  GENERAL_SPONSOR_CONTEXT_COPY,
  REVIEW_REASON_COPY,
  SECOND_HOME_STUDIO_REVIEW_REASON_CODE,
  SECOND_HOME_STUDIO_URL,
  prohibitedActivitiesFor,
  SUPPORT_REASON_COPY,
  buildEngineOutcome,
} from "../_lib/engine-adapter";
import { makeVisaOracleResponse } from "../_lib/visa-oracle-test-fixture";
import {
  ACTIVITY_BOUNDARY_DECIDABLE_ANSWERS,
  mapDisclosedReviewFlags,
} from "../_lib/fact-mapper";
import { QUESTIONS, REVIEW_GATE_ITEMS, type OracleFacts } from "../_lib/tree";
import { translate, type I18nKey } from "../_lib/i18n";
import { assumptionDisplay } from "./ConfirmationCard";
import type { Language } from "../_lib/flow";
import type {
  HumanReviewOutcome,
  NoSupportedPathOutcome,
  OutcomeCandidate,
  OutcomePrice,
  OutcomeReason,
  OutcomeState,
  OutcomeViewModel,
} from "../_lib/outcome-view-model";

const FACTS = { in_indonesia: "yes", category: "tourism" };

const DISCLAIMER_EN = [
  "This is a private decision-support tool, not a government service.",
  "The result reflects only the facts you entered and the dated sources shown above.",
  "It is not an approval, a guarantee, or a filing.",
  "If you disclosed a criminal record, or gave an answer these rules cannot assess, a Bali Zero advisor reviews your case before any path is confirmed. Any other disclosure appears on your result as a condition we check with you before filing. The decision is always Ditjen Imigrasi’s, never this tool’s.",
];

const DISCLAIMER_ID = [
  "Ini alat bantu keputusan privat, bukan layanan pemerintah.",
  "Hasil ini hanya mencerminkan data yang Anda masukkan dan sumber bertanggal yang ditampilkan di atas.",
  "Ini bukan persetujuan, jaminan, atau pengajuan resmi.",
  "Jika Anda mengungkapkan catatan kriminal, atau memberi jawaban yang tidak dapat dinilai oleh aturan ini, konsultan Bali Zero meninjau kasus Anda sebelum jalur mana pun dikonfirmasi. Pengungkapan lainnya tampil pada hasil Anda sebagai syarat yang kami periksa bersama Anda sebelum pengajuan. Keputusan selalu di tangan Ditjen Imigrasi, bukan alat ini.",
];

const text = (en: string, id = en) => ({ en, id });
const reason = {
  code: "fixture.reason",
  message: text("Verified fixture reason", "Alasan fixture terverifikasi"),
  sourceIds: ["source-1"],
};
const source = {
  id: "source-1",
  title: "Primary source fixture",
  publisher: "Authority fixture",
  url: "https://example.test/primary-source",
  authority: "PRIMARY_LAW",
  primary: true,
  effectiveAtIso: "2026-07-01T00:00:00Z",
  observedAtIso: "2026-07-23T00:00:00Z",
  freshness: "CURRENT" as const,
};
const nextSteps = [
  { id: "one", title: text("Review this result", "Tinjau hasil ini") },
  { id: "two", title: text("Prepare carefully", "Siapkan dengan teliti") },
  {
    id: "three",
    title: text("Confirm before filing", "Konfirmasi sebelum mengajukan"),
  },
] as const;
const assessment = {
  publicId: "decisionfixture01",
  effectiveAtIso: "2026-07-23T00:00:00Z",
  observedAtIso: "2026-07-23T00:00:00Z",
  evaluatedAtIso: "2026-07-23T00:00:00Z",
};

const CANDIDATE: OutcomeCandidate = {
  id: "candidate-1",
  code: "TEST-1",
  rank: 1,
  name: text("Test path", "Jalur uji"),
  tagline: text("A UI fixture, not a recommendation"),
  legal: { status: "SUPPORTED", reasons: [reason] },
  operational: { status: "AVAILABLE", reasons: [] },
  service: { status: "CONTACT_REQUIRED", reasons: [] },
  decisionReasons: [reason],
  timeline: {
    status: "AVAILABLE",
    basisDateIso: "2026-07-23",
    earliestDateIso: "2026-07-26",
    latestDateIso: "2026-07-30",
  },
  price: {
    status: "AVAILABLE",
    currency: "IDR",
    amount: 1_000_000,
    allInclusive: true,
    quotedAtIso: "2026-07-23T00:00:00Z",
  },
  documents: [
    {
      id: "document-1",
      label: text("Fixture document", "Dokumen fixture"),
      status: "REQUIRED",
      sourceIds: [source.id],
    },
  ],
  prohibitedActivities: [],
};

function common() {
  return {
    provenance: "ENGINE" as const,
    assessment,
    pathsRemaining: 0,
    assumptions: [],
    sources: [source],
    nextSteps,
    conditions: [] as readonly OutcomeReason[],
  };
}

function outcomeFor(
  state: OutcomeState,
  conditions: readonly OutcomeReason[] = [],
): OutcomeViewModel {
  switch (state) {
    case "SUPPORTED_CANDIDATES":
      return {
        ...common(),
        state,
        pathsRemaining: 1,
        candidates: [CANDIDATE],
        conditions,
      };
    case "NEEDS_INPUT":
      return {
        ...common(),
        state,
        candidates: [],
        missingInputs: [
          { ...reason, code: "missing.stay", questionId: "stay_days" },
        ],
        conditions,
      };
    case "HUMAN_REVIEW_REQUIRED":
      return {
        ...common(),
        state,
        candidates: [],
        reviewReasons: [reason],
        conditions,
      };
    case "NO_SUPPORTED_PATH":
      return {
        ...common(),
        state,
        candidates: [],
        noPathReasons: [reason],
        alternatives: [{ category: "remote" }],
        conditions,
      };
    case "TEMPORARILY_UNAVAILABLE":
      return {
        ...common(),
        state,
        candidates: [],
        outage: {
          code: "fixture.outage",
          message: text("Decision service unavailable"),
          retryable: true,
        },
        conditions,
      };
  }
}

const ALL_STATES: OutcomeState[] = [
  "SUPPORTED_CANDIDATES",
  "NEEDS_INPUT",
  "HUMAN_REVIEW_REQUIRED",
  "NO_SUPPORTED_PATH",
  "TEMPORARILY_UNAVAILABLE",
];

function renderSheet(
  state: OutcomeState,
  language: Language = "en",
  props: Partial<ComponentProps<typeof OutcomeSheet>> = {},
) {
  return render(
    <OutcomeSheet
      language={language}
      outcome={outcomeFor(state)}
      facts={FACTS}
      {...props}
    />,
  );
}

describe("OutcomeSheet — honest five-state rendering", () => {
  it.each<Language>(["en", "id"])(
    "counts only documents for the selected B1 application method in %s",
    (language) => {
      const catalog = JSON.parse(
        fs.readFileSync(
          path.resolve(
            M7_HERE,
            "../../../../../../../apps/backend-rag/backend/data/bali_zero_documentation_catalog_2026.json",
          ),
          "utf8",
        ),
      );
      const labels: { en: string; id: string }[] =
        catalog.products.B1.requirements;
      const documents = labels.map((label, i) => ({
        ...CANDIDATE.documents[0],
        id: String(i),
        label,
      }));
      const b1 = { ...CANDIDATE, id: "b1", code: "B1", documents };
      const c1 = { ...CANDIDATE, id: "c1", code: "C1" };
      renderSheet("SUPPORTED_CANDIDATES", language, {
        facts: {
          category: "tourism",
          in_indonesia: "no",
          trip_scope: "single",
          entry_pattern: "SINGLE",
          stay_days: "21",
        },
        outcome: {
          ...common(),
          state: "SUPPORTED_CANDIDATES",
          candidates: [b1, c1],
        },
      });
      expect(
        screen.getByText(
          language === "en"
            ? "You chose a 21-day stay."
            : "Anda berencana tinggal 21 hari.",
        ),
      ).toBeVisible();
      const [first, second] = screen
        .getAllByRole("article")
        .map((el) => within(el));
      const online = first.getByRole("button", {
        name: language === "en" ? /Online/ : /Daring/,
      });
      const arrival = first.getByRole("button", {
        name: language === "en" ? /On arrival/ : /Saat kedatangan/,
      });
      const [price, timeline] = first.getAllByRole("heading", { level: 3 });
      expect(price).toHaveTextContent(
        translate(language, "outcome.price_label"),
      );
      expect(timeline).toHaveTextContent(
        translate(language, "outcome.timeline_title"),
      );
      const indicators = () =>
        Array.from(document.querySelectorAll("article progress"), (bar) => [
          bar.getAttribute("value"),
          bar.getAttribute("max"),
        ]);
      expect(indicators()).toEqual([
        ["0", "3"],
        ["0", "3"],
        ["0", "1"],
      ]);
      const checks = () => first.getAllByRole("checkbox");
      expect(checks()).toHaveLength(4);
      expect(
        first
          .getByRole("group", { name: /B1/ })
          .querySelectorAll('[aria-live="polite"]'),
      ).toHaveLength(0);
      fireEvent.click(online);
      expect(online).toHaveAttribute("aria-pressed", "true");
      expect(checks()).toHaveLength(3);
      expect(first.queryByText(labels[3][language])).toBeNull();
      fireEvent.click(checks()[0]);
      fireEvent.click(checks()[1]);
      fireEvent.click(checks()[2]);
      expect(online).toHaveTextContent("3 / 3");
      expect(indicators()).toEqual([
        ["3", "3"],
        ["0", "1"],
      ]);
      fireEvent.click(arrival);
      expect(checks()).toHaveLength(3);
      const ticket = first.getByRole("checkbox", {
        name:
          language === "en"
            ? /return or onward ticket/i
            : /tiket kembali atau tiket terusan/i,
      });
      expect(ticket).toBeVisible();
      expect(ticket).not.toBeChecked();
      expect(first.queryByText(labels[1][language])).toBeNull();
      expect(first.queryByText(labels[2][language])).toBeNull();
      expect(first.getByRole("link", { name: /27/ })).toHaveAttribute(
        "href",
        "https://www.peraturan.go.id/filespengundangan/permenkumham-no-11-tahun-2024.pdf#page=14",
      );
      expect(checks()[0]).toBeChecked();
      expect(first.getByText(labels[3][language])).toBeVisible();
      expect(arrival).toHaveTextContent("1 / 3");
      expect(indicators()).toEqual([
        ["1", "3"],
        ["0", "1"],
      ]);
      fireEvent.click(checks()[0]);
      expect(arrival).toHaveTextContent("0 / 3");
      fireEvent.click(online);
      expect(checks()[1]).toBeChecked();
      expect(checks()[2]).toBeChecked();
      fireEvent.click(checks()[2]);
      expect(online).toHaveTextContent("1 / 3");
      expect(second.getByRole("checkbox")).not.toBeChecked();
      fireEvent.click(online);
      expect(checks()).toHaveLength(4);
      fireEvent.click(second.getByRole("checkbox"));
      expect(indicators()).toEqual([
        ["1", "3"],
        ["0", "3"],
        ["1", "1"],
      ]);
    },
  );

  it.each<Language>(["en", "id"])(
    "summarizes a simple visit without changing the engine's order in %s",
    (language) => {
      const b1 = { ...CANDIDATE, id: "b1", code: "B1" };
      const c1 = { ...CANDIDATE, id: "c1", code: "C1" };
      for (const [days, pattern, simple, condition] of [
        ["30", "SINGLE", true],
        ["31", "SINGLE", true],
        ["45", "SINGLE", true],
        ["60", "SINGLE", true],
        ["61", "SINGLE", false],
        ["unsure", "SINGLE", false],
        ["21", "MULTIPLE", false],
        ["21", "SINGLE", false, reason],
      ] as const) {
        const view = renderSheet("SUPPORTED_CANDIDATES", language, {
          facts: {
            category: "tourism",
            in_indonesia: "no",
            trip_scope: "single",
            entry_pattern: pattern,
            stay_days: days,
          },
          outcome: {
            ...common(),
            state: "SUPPORTED_CANDIDATES",
            candidates: [c1, b1],
            conditions: condition ? [condition] : [],
          },
        });
        const summary = screen.queryByText(
          /^(You chose a \d+-day stay|Anda berencana tinggal \d+ hari)\.$/,
        );
        if (simple) expect(summary).toHaveTextContent(days);
        else expect(summary).toBeNull();
        expect(
          screen.queryByText(/Start with [BC]1|Mulai dengan [BC]1/),
        ).toBeNull();
        const cards = screen.getAllByRole("article");
        expect(cards).toHaveLength(2);
        expect(within(cards[0]).getByText("C1")).toBeVisible();
        expect(within(cards[1]).getByText("B1")).toBeVisible();
        view.unmount();
      }
    },
  );

  it.each<Language>(["en", "id"])(
    "compares the two tourist candidates only when both were returned in %s",
    (language) => {
      const c1 = { ...CANDIDATE, code: "C1", id: "c1" };
      const b1 = { ...CANDIDATE, code: "B1", id: "b1" };
      const renderTourist = (
        candidates: [OutcomeCandidate, ...OutcomeCandidate[]],
      ) =>
        renderSheet("SUPPORTED_CANDIDATES", language, {
          facts: { category: "tourism", stay_days: "21" },
          outcome: { ...common(), state: "SUPPORTED_CANDIDATES", candidates },
        });
      const solo = renderTourist([c1]);
      expect(
        screen.queryByRole("navigation", {
          name: translate(language, "outcome.supported_paths"),
        }),
      ).toBeNull();
      const comparison =
        language === "en"
          ? /your nationality makes B1/i
          : /kewarganegaraan Anda memungkinkan/i;
      expect(screen.queryByText(comparison)).toBeNull();
      solo.unmount();
      renderTourist([c1, b1]);
      const text = screen.getByText(comparison);
      expect(text).toHaveTextContent(
        language === "en" ? "(21 days)" : "(21 hari)",
      );
      expect(text).toHaveTextContent(
        language === "en"
          ? "up to 60 days initially and up to 180 days with extensions"
          : "izin tinggal awal hingga 60 hari yang dapat diperpanjang hingga total 180 hari",
      );
      expect(text).toHaveTextContent(
        language === "en" ? "USD 2,000" : "USD 2.000",
      );
      const paths = screen.getAllByRole("article");
      const nav = screen.getByRole("navigation", {
        name: translate(language, "outcome.supported_paths"),
      });
      for (const [i, code] of ["C1", "B1"].entries()) {
        fireEvent.click(
          within(nav).getByRole("button", {
            name: language === "en" ? `Go to ${code}` : `Lihat ${code}`,
          }),
        );
        expect(
          within(paths[i]).getByRole("heading", { level: 2 }),
        ).toHaveFocus();
        fireEvent.click(
          within(paths[i]).getByRole("button", {
            name: translate(language, "outcome.back_to_paths"),
          }),
        );
        expect(within(nav).getAllByRole("button")[i]).toHaveFocus();
      }
      // The two paths intentionally share the fixture document ID.
      const checkbox = within(paths[1]).getByRole("checkbox");
      fireEvent.click(checkbox);
      for (const [i, code] of ["C1", "B1"].entries()) {
        expect(
          within(paths[i]).getByText(
            translate(language, "outcome.checked", { code, done: i, total: 1 }),
          ),
        ).toBeInTheDocument();
      }
      fireEvent.click(checkbox);
      expect(
        within(paths[1]).getByText(
          translate(language, "outcome.checked", {
            code: "B1",
            done: 0,
            total: 1,
          }),
        ),
      ).toBeInTheDocument();
    },
  );

  it.each(ALL_STATES)("renders the disclaimer on %s in EN", (state) => {
    const { container } = renderSheet(state);
    const disclaimer = container.querySelector(".oracle-disclaimer");
    for (const line of DISCLAIMER_EN)
      expect(disclaimer).toHaveTextContent(line);
  });

  it.each(ALL_STATES)("renders the disclaimer on %s in ID", (state) => {
    const { container } = renderSheet(state, "id");
    const disclaimer = container.querySelector(".oracle-disclaimer");
    for (const line of DISCLAIMER_ID)
      expect(disclaimer).toHaveTextContent(line);
  });

  it.each(ALL_STATES)("renders exactly three next steps on %s", (state) => {
    const { container } = renderSheet(state);
    expect(screen.getByText("What to do next")).toBeInTheDocument();
    expect(container.querySelectorAll(".oracle-next-steps > li")).toHaveLength(
      3,
    );
  });

  it("renders one supported candidate with three distinct status axes", () => {
    renderSheet("SUPPORTED_CANDIDATES");
    expect(
      screen.getByRole("heading", { name: "Test path" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Legal eligibility")).toBeInTheDocument();
    expect(screen.getByText("Current availability")).toBeInTheDocument();
    expect(screen.getByText("Bali Zero service")).toBeInTheDocument();
    expect(document.querySelector(".oracle-price__value")).toHaveTextContent(
      /IDR.*1,000,000/,
    );
    // ENDING-ROUND E6: the inline per-reason source link was removed (it
    // duplicated the legal references and read as an application link) —
    // the source title now appears exactly once, in Legal references.
    expect(screen.getAllByText("Primary source fixture")).toHaveLength(1);
  });

  it.each([
    ["en", "NEEDS_INPUT"],
    ["id", "NEEDS_INPUT"],
    ["en", "NO_SUPPORTED_PATH"],
    ["id", "NO_SUPPORTED_PATH"],
  ] as const)(
    "offers a work assessment when an explorer discloses local pay in %s for %s",
    async (language, state) => {
      const onSelectCategory = vi.fn();
      renderSheet(state, language, {
        facts: {
          category: "business",
          business_activity: "exploring",
          work_indonesia_compensation: "yes",
        },
        onSelectCategory,
      });
      const label =
        language === "en" ? "Work & employment" : "Kerja & ketenagakerjaan";
      fireEvent.click(screen.getByRole("button", { name: label }));
      expect(onSelectCategory).toHaveBeenCalledWith("work");
      expect(
        screen.getByText(translate(language, "q.sponsor_category.work")),
      ).toBeVisible();
      const writeText = vi.mocked(navigator.clipboard.writeText);
      writeText.mockClear();
      fireEvent.click(
        screen.getByRole("button", {
          name: language === "id" ? /salin ringkasan/i : "Copy summary",
        }),
      );
      await waitFor(() =>
        expect(writeText).toHaveBeenCalledWith(
          expect.stringContaining(
            translate(language, "verdict.headline.LOCAL_PAY"),
          ),
        ),
      );
    },
  );

  it.each([
    ["ACTIVE_OVERSTAY_SETTLE_FIRST", false],
    ["OVERSTAY_EXCEEDS_60_DAYS", false],
    ["APPLICANT_IS_INDONESIAN_CITIZEN", false],
    ["CALLING_VISA_NATIONALITY_NOT_ASSESSED", false],
    ["DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH", false],
    ["NO_SUPPORTED_PATH", true],
  ] as const)(
    "offers employment on a paid visit only when %s permits reassessment",
    (code, offered) => {
      const base = outcomeFor("NO_SUPPORTED_PATH");
      if (base.state !== "NO_SUPPORTED_PATH")
        throw new Error("wrong fixture state");
      renderSheet(base.state, "en", {
        outcome: {
          ...base,
          noPathReasons: [{ ...reason, code }],
          alternatives: [],
        },
        facts: {
          category: "business",
          business_activity: "meetings",
          work_indonesia_compensation: "yes",
          stay_days: "200",
        },
        onSelectCategory: vi.fn(),
      });
      expect(
        Boolean(screen.queryByRole("button", { name: "Work & employment" })),
      ).toBe(offered);
    },
  );

  it("keeps an ordinary, unpaid business meeting on the visit assessment", () => {
    renderSheet("SUPPORTED_CANDIDATES", "en", {
      facts: {
        category: "business",
        business_activity: "meetings",
        work_indonesia_compensation: "no",
      },
      onSelectCategory: vi.fn(),
    });
    expect(
      screen.queryByRole("button", { name: "Work & employment" }),
    ).toBeNull();
  });

  it.each<Language>(["en", "id"])(
    "asks for the work sponsor once while keeping unrelated missing questions in %s",
    (language) => {
      const base = outcomeFor("NEEDS_INPUT");
      if (base.state !== "NEEDS_INPUT") throw new Error("wrong fixture state");
      renderSheet(base.state, language, {
        outcome: {
          ...base,
          missingInputs: [
            {
              ...reason,
              code: "missing.sponsor",
              questionId: "sponsor_category",
              message: text("Generic sponsor prompt"),
            },
            {
              ...reason,
              code: "missing.stay",
              questionId: "stay_days",
              message: text("Other unanswered fact"),
            },
          ],
        },
        facts: {
          category: "business",
          business_activity: "meetings",
          work_indonesia_compensation: "yes",
        },
      });
      expect(
        screen.getAllByText(translate(language, "q.sponsor_category.work")),
      ).toHaveLength(1);
      expect(screen.queryByText("Generic sponsor prompt")).toBeNull();
      expect(screen.getByText("Other unanswered fact")).toBeVisible();
    },
  );

  it.each<Language>(["en", "id"])(
    "asks only for the unresolved date before adding a sponsor in %s",
    async (language) => {
      const response = makeVisaOracleResponse("NEEDS_INPUT");
      response.decision.missing_facts = [
        "family.sponsor_confirmed",
        "person.birth_date",
      ];
      const facts = { category: "tourism", birth_date: "unsure" };
      const outcome = buildEngineOutcome(response, {
        facts,
        editableQuestionIds: ["birth_date", "category"],
      });
      const onEditMissingInput = vi.fn(),
        onAskMissingInput = vi.fn();
      const { container } = renderSheet("NEEDS_INPUT", language, {
        outcome,
        facts,
        onEditMissingInput,
        onAskMissingInput,
      });
      expect(
        container.querySelectorAll(".oracle-action-list > li"),
      ).toHaveLength(1);
      expect(
        screen.getByText(translate(language, "q.birth_date")),
      ).toBeVisible();
      expect(
        screen.getByText(translate(language, "why.birth_date")),
      ).toBeVisible();
      if (outcome.state !== "NEEDS_INPUT")
        throw new Error("expected missing inputs");
      expect(outcome.missingInputs[0].questionId).toBe(
        "family_sponsor_confirmed",
      );
      const copy = vi.mocked(navigator.clipboard.writeText);
      copy.mockClear();
      fireEvent.click(
        screen.getByRole("button", {
          name: language === "id" ? /salin ringkasan/i : "Copy summary",
        }),
      );
      await waitFor(() => expect(copy).toHaveBeenCalledOnce());
      expect(copy.mock.calls[0][0]).not.toContain(
        outcome.missingInputs[0].message[language],
      );
      expect(copy.mock.calls[0][0]).not.toContain(
        translate(language, "q.birth_date"),
      );
      expect(
        screen.queryByText(translate(language, "outcome.answer_missing_input")),
      ).toBeNull();
      fireEvent.click(
        screen.getByRole("button", {
          name: translate(language, "confirmation.edit"),
        }),
      );
      expect(onEditMissingInput).toHaveBeenCalledWith("birth_date");
      expect(onAskMissingInput).not.toHaveBeenCalled();
    },
  );

  it("NEEDS_INPUT exposes the mapped edit action", () => {
    const onEditMissingInput = vi.fn();
    renderSheet("NEEDS_INPUT", "en", { onEditMissingInput });
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(onEditMissingInput).toHaveBeenCalledWith("stay_days");
  });

  it.each<Language>(["en", "id"])(
    "shows repeated unroutable details only once in %s without an Edit action",
    (language) => {
      const message = text("Additional detail needed", "Perlu detail tambahan");
      const outcome: OutcomeViewModel = {
        ...common(),
        state: "NEEDS_INPUT",
        candidates: [],
        missingInputs: [
          { code: "missing.a", message, sourceIds: [] },
          { code: "missing.b", message, sourceIds: [] },
        ],
      };
      const { container } = renderSheet("NEEDS_INPUT", language, {
        outcome,
        onEditMissingInput: vi.fn(),
      });
      expect(screen.getAllByText(message[language])).toHaveLength(1);
      expect(
        container.querySelectorAll(".oracle-action-list > li"),
      ).toHaveLength(1);
      expect(
        screen.queryByRole("button", { name: /edit|ubah/i }),
      ).not.toBeInTheDocument();
      expect(outcome.missingInputs.map((input) => input.code)).toEqual([
        "missing.a",
        "missing.b",
      ]);
    },
  );

  it("keeps editable details distinct from identical fallback copy and each other", () => {
    const message = text("Detail needed");
    const onEditMissingInput = vi.fn();
    const outcome: OutcomeViewModel = {
      ...common(),
      state: "NEEDS_INPUT",
      candidates: [],
      missingInputs: [
        { code: "missing.a", message, sourceIds: [] },
        {
          code: "missing.stay",
          message,
          sourceIds: [],
          questionId: "stay_days",
        },
        { code: "missing.b", message, sourceIds: [] },
        {
          code: "missing.entry",
          message,
          sourceIds: [],
          questionId: "entry_pattern",
        },
        { code: "missing.c", message: text("Different detail"), sourceIds: [] },
      ],
    };
    const { container } = renderSheet("NEEDS_INPUT", "en", {
      outcome,
      onEditMissingInput,
    });
    expect(screen.getAllByText("Detail needed")).toHaveLength(3);
    expect(screen.getByText("Different detail")).toBeInTheDocument();
    expect(container.querySelectorAll(".oracle-action-list > li")).toHaveLength(
      4,
    );
    const buttons = screen.getAllByRole("button", { name: "Edit" });
    expect(buttons).toHaveLength(2);
    buttons.forEach((button) => fireEvent.click(button));
    expect(onEditMissingInput.mock.calls).toEqual([
      ["stay_days"],
      ["entry_pattern"],
    ]);
  });

  it("has no always-on WhatsApp/QR handoff and renders only an explicit slot", () => {
    const first = renderSheet("NEEDS_INPUT");
    expect(first.container.querySelector("[href*='wa.me']")).toBeNull();
    expect(first.container.querySelector("[data-qr-value]")).toBeNull();
    first.unmount();

    renderSheet("NEEDS_INPUT", "en", {
      handoffSlot: <button type="button">Consent-gated handoff</button>,
    });
    expect(
      screen.getByRole("button", { name: "Consent-gated handoff" }),
    ).toBeInTheDocument();
  });

  it("distinguishes a network failure from an engine decision", () => {
    const engineOutcome = outcomeFor("TEMPORARILY_UNAVAILABLE");
    if (engineOutcome.state !== "TEMPORARILY_UNAVAILABLE") {
      throw new Error("test fixture state mismatch");
    }
    const networkOutcome: OutcomeViewModel = {
      ...engineOutcome,
      provenance: "NETWORK_FAILURE",
      assessment: null,
      candidates: [],
    };
    render(
      <OutcomeSheet language="en" outcome={networkOutcome} facts={FACTS} />,
    );
    expect(screen.getAllByText("Decision service unavailable")).toHaveLength(2);
    expect(
      screen.getByText(/couldn’t reach the decision service/i),
    ).toBeInTheDocument();
  });

  it("renders SHADOW as verification-only with no decision receipt or candidates", () => {
    const engineOutcome = outcomeFor("TEMPORARILY_UNAVAILABLE");
    if (engineOutcome.state !== "TEMPORARILY_UNAVAILABLE") {
      throw new Error("test fixture state mismatch");
    }
    const shadowOutcome: OutcomeViewModel = {
      ...engineOutcome,
      provenance: "SHADOW",
      assessment: null,
      candidates: [],
      sources: [],
    };
    render(
      <OutcomeSheet language="en" outcome={shadowOutcome} facts={FACTS} />,
    );

    expect(screen.getByText("Verification mode")).toBeInTheDocument();
    expect(
      screen.getByText(/recorded for verification; no visa path is shown/i),
    ).toBeInTheDocument();
    expect(screen.queryByText("Test path")).not.toBeInTheDocument();
    expect(screen.queryByText(/decision reference/i)).not.toBeInTheDocument();
  });

  it("renders PREVIEW as zero-candidate test scaffolding", () => {
    const engineOutcome = outcomeFor("TEMPORARILY_UNAVAILABLE");
    if (engineOutcome.state !== "TEMPORARILY_UNAVAILABLE") {
      throw new Error("test fixture state mismatch");
    }
    const previewOutcome: OutcomeViewModel = {
      ...engineOutcome,
      provenance: "PREVIEW",
      assessment: null,
      candidates: [],
      sources: [],
    };
    render(
      <OutcomeSheet language="en" outcome={previewOutcome} facts={FACTS} />,
    );

    expect(screen.getByText("Preview data")).toBeInTheDocument();
    expect(
      screen.getByText(/only for testing and is not a recommendation/i),
    ).toBeInTheDocument();
    expect(screen.queryByText("Test path")).not.toBeInTheDocument();
    expect(screen.queryByText("Fixture document")).not.toBeInTheDocument();
    expect(screen.queryByText(/IDR/)).not.toBeInTheDocument();
  });

  it("hides empty document and availability cards", () => {
    const engineOutcome = outcomeFor("SUPPORTED_CANDIDATES");
    if (engineOutcome.state !== "SUPPORTED_CANDIDATES") {
      throw new Error("test fixture state mismatch");
    }
    const unavailableCandidate: OutcomeCandidate = {
      ...CANDIDATE,
      timeline: { status: "UNAVAILABLE" },
      operational: { status: "UNKNOWN", reasons: [] },
      service: { status: "UNKNOWN", reasons: [] },
      documents: [],
    };
    const unavailableOutcome: OutcomeViewModel = {
      ...engineOutcome,
      candidates: [unavailableCandidate],
    };
    render(
      <OutcomeSheet language="en" outcome={unavailableOutcome} facts={FACTS} />,
    );

    expect(
      screen.getByText(
        /Bali Zero has no confirmed processing time for this visa yet/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Timeline unavailable/i)).not.toBeInTheDocument();
    expect(document.querySelector(".oracle-unverified")).toBeNull();
    expect(
      screen.queryByRole("heading", { name: "Documents you’ll want ready" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Current availability")).not.toBeInTheDocument();
    expect(screen.queryByText("Bali Zero service")).not.toBeInTheDocument();
    expect(screen.queryByText(/26 July 2026/)).not.toBeInTheDocument();
  });

  it("renders the required documents card when the product has documents", () => {
    renderSheet("SUPPORTED_CANDIDATES");

    expect(
      screen.getByRole("heading", { name: "Documents you’ll want ready" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Fixture document")).toBeInTheDocument();
  });

  it.each(["en", "id"] as const)(
    "shows the filing source for each visa and qualifies C12 extensions in %s",
    (language) => {
      const supported: OutcomeViewModel = {
        ...common(),
        state: "SUPPORTED_CANDIDATES",
        candidates: [
          { ...CANDIDATE, id: "C12", code: "C12" },
          { ...CANDIDATE, id: "D12", code: "D12", rank: 2 },
        ],
      };
      renderSheet("SUPPORTED_CANDIDATES", language, { outcome: supported });
      const [c12, d12] = screen.getAllByRole("article");
      const source =
        language === "en"
          ? "Read the document requirements on the Immigration website"
          : "Lihat persyaratan dokumen di situs Imigrasi";
      for (const [card, code] of [
        [c12, "C12"],
        [d12, "D12"],
      ] as const) {
        expect(
          within(card).getByRole("link", { name: source }),
        ).toHaveAttribute(
          "href",
          `https://www.imigrasi.go.id/wna/daftar-visa-indonesia/${code}`,
        );
      }
      expect(c12).toHaveTextContent(
        language === "en" ? "a further 180 days" : "180 hari lagi",
      );
      expect(c12).toHaveTextContent(
        language === "en"
          ? "confirm the available extension period"
          : "konfirmasikan jangka waktu perpanjangan",
      );
      expect(within(d12).queryByRole("link", { name: /Palembang/ })).toBeNull();
    },
  );

  it("keeps print/copy/share controls and print anatomy on abstention", () => {
    const { container } = renderSheet("NEEDS_INPUT");
    expect(container.querySelector(".oracle-print-only")).not.toBeNull();
    expect(
      screen.getByRole("button", { name: /print \/ save as pdf/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /share summary/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /copy summary/i }),
    ).toBeInTheDocument();
    expect(container.querySelector(".oracle-outcome-actions")).toHaveClass(
      "oracle-no-print",
    );
  });
});

describe("OutcomeSheet — general sponsor result copy", () => {
  it.each([
    ["NO_SUPPORTED_PATH", "MINOR_SPONSOR_NOT_CONFIRMED"],
    ["HUMAN_REVIEW_REQUIRED", "DISCLOSED_AMBIGUOUS_SPONSOR_REVIEW"],
  ] as const)(
    "renders and prints the neutral %s sponsor reason in EN and ID",
    (state, code) => {
      for (const language of ["en", "id"] as const) {
        const base = outcomeFor(state);
        if (
          base.state !== "NO_SUPPORTED_PATH" &&
          base.state !== "HUMAN_REVIEW_REQUIRED"
        ) {
          throw new Error("unexpected fixture state");
        }
        const message = GENERAL_SPONSOR_CONTEXT_COPY[code];
        const outcome: OutcomeViewModel =
          base.state === "NO_SUPPORTED_PATH"
            ? {
                ...base,
                noPathReasons: [{ code, message, sourceIds: [source.id] }],
              }
            : {
                ...base,
                reviewReasons: [{ code, message, sourceIds: [source.id] }],
              };
        const { container, unmount } = renderSheet(state, language, {
          outcome,
          facts: { category: "other" },
        });
        expect(screen.getByText(message[language])).toBeInTheDocument();
        // Reasons are ordinary outcome content (and therefore part of the
        // browser print tree); `.oracle-print-only` carries only the compact
        // answer recap, not a duplicate reason list.
        expect(container).toHaveTextContent(message[language]);
        unmount();
      }
    },
  );
});

// PR-O4 / Δ2 (spec §3): a held visitor must read a DEMONSTRATED cause, and a
// hold that is ours must not be worded — or grouped — as something they did.
describe("OutcomeSheet — Bali Zero typical processing time", () => {
  function renderTimeline(
    timeline: OutcomeCandidate["timeline"],
    language: Language = "en",
  ) {
    const base = outcomeFor("SUPPORTED_CANDIDATES");
    if (base.state !== "SUPPORTED_CANDIDATES") {
      throw new Error("test fixture state mismatch");
    }
    render(
      <OutcomeSheet
        language={language}
        outcome={{ ...base, candidates: [{ ...CANDIDATE, timeline }] }}
        facts={FACTS}
      />,
    );
  }
  const WINDOW = {
    status: "AVAILABLE",
    basisDateIso: "2026-10-09",
    earliestDateIso: "2026-10-20",
    latestDateIso: "2026-10-23",
  } as const;

  it("renders a range with the dated window and the indicative hint (EN)", () => {
    renderTimeline({ ...WINDOW, workingDaysMin: 7, workingDaysMax: 10 });
    expect(screen.getByText("Typically 7–10 working days")).toBeInTheDocument();
    expect(
      screen.getByText(
        "If your documents are complete today: around 20 Oct 2026 – 23 Oct 2026.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        /^Indicative Bali Zero timing in Indonesian working days/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Calculated from the assessment/)).toBeNull();
  });

  it("renders the Indonesian range", () => {
    renderTimeline({ ...WINDOW, workingDaysMin: 20, workingDaysMax: 30 }, "id");
    expect(screen.getByText("Biasanya 20–30 hari kerja")).toBeInTheDocument();
    expect(
      screen.getByText(
        /^Perkiraan waktu proses Bali Zero dalam hari kerja Indonesia/,
      ),
    ).toBeInTheDocument();
  });

  it("renders an exact day count", () => {
    renderTimeline({ ...WINDOW, workingDaysMin: 5, workingDaysMax: 5 });
    expect(screen.getByText("Typically 5 working days")).toBeInTheDocument();
  });

  it("renders within one working day for an e-VOA window", () => {
    renderTimeline({ ...WINDOW, workingDaysMin: 0, workingDaysMax: 1 });
    expect(
      screen.getByText("Typically within 1 working day"),
    ).toBeInTheDocument();
  });

  it("renders nothing but the border sentence for an instant product", () => {
    renderTimeline({
      ...WINDOW,
      earliestDateIso: "2026-10-09",
      latestDateIso: "2026-10-09",
      workingDaysMin: 0,
      workingDaysMax: 0,
    });
    expect(
      screen.getByText(
        "Nothing to process in advance — entry is granted at the border.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/If your documents are complete/)).toBeNull();
    expect(screen.queryByText(/Indicative Bali Zero timing/)).toBeNull();
  });

  it("collapses an identical start and end to one date", () => {
    renderTimeline({
      ...WINDOW,
      earliestDateIso: "2026-10-20",
      latestDateIso: "2026-10-20",
      workingDaysMin: 7,
      workingDaysMax: 7,
    });
    expect(
      screen.getByText(
        "If your documents are complete today: around 20 Oct 2026.",
      ),
    ).toBeInTheDocument();
  });

  it("an older backend without a window shows only the dated line and the hint", () => {
    renderTimeline({ ...WINDOW });
    expect(screen.queryByText(/Typically/)).toBeNull();
    expect(
      screen.getByText(/If your documents are complete today/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Indicative Bali Zero timing/)).toBeInTheDocument();
  });

  it("UNKNOWN keeps the pending paragraph unchanged", () => {
    renderTimeline({ status: "UNAVAILABLE" });
    expect(
      screen.getByText(
        /Bali Zero has no confirmed processing time for this visa yet/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Typically/)).toBeNull();
    expect(screen.queryByText(/Indicative Bali Zero timing/)).toBeNull();
  });
});

describe("OutcomeSheet — PR-O4 review causes", () => {
  const reviewReasonFor = (code: string): OutcomeReason => ({
    code,
    message: text(`Copy for ${code}`, `Salinan untuk ${code}`),
    sourceIds: [],
  });

  const reviewOutcome = (
    codes: readonly [string, ...string[]],
  ): HumanReviewOutcome => ({
    ...common(),
    state: "HUMAN_REVIEW_REQUIRED",
    candidates: [],
    reviewReasons: [
      reviewReasonFor(codes[0]),
      ...codes.slice(1).map(reviewReasonFor),
    ],
  });

  function renderReview(
    codes: readonly [string, ...string[]],
    facts: Record<string, string>,
    props: Partial<ComponentProps<typeof OutcomeSheet>> = {},
    language: Language = "en",
  ) {
    return render(
      <OutcomeSheet
        language={language}
        outcome={reviewOutcome(codes)}
        facts={facts}
        {...props}
      />,
    );
  }

  it.each([
    [
      "en",
      [
        "Why this is paused",
        "What the reviewer checks",
        "What to prepare",
        "How this is handled",
      ],
      [
        "This result is paused because you disclosed a criminal record or an ongoing case. A Bali Zero advisor can review it with you before any path is confirmed.",
        "A Bali Zero advisor can read what you disclosed against the immigration record requirements for the route you asked about, and assess whether it can be submitted as it stands.",
        "Have the dates and the issuing authority of any court or police record ready, together with any document showing the case is closed. Send nothing here — a Bali Zero advisor can tell you where each document goes.",
        "A Bali Zero advisor can review this before a path is confirmed, and can tell you the timing for your case.",
      ],
    ],
    [
      "id",
      [
        "Mengapa hasil ini ditunda",
        "Apa yang diperiksa peninjau",
        "Apa yang perlu disiapkan",
        "Bagaimana hal ini ditangani",
      ],
      [
        "Hasil ini ditunda karena Anda mengungkapkan catatan kriminal atau perkara yang masih berjalan. Konsultan Bali Zero dapat meninjaunya bersama Anda sebelum jalur mana pun dikonfirmasi.",
        "Konsultan Bali Zero dapat membaca apa yang Anda ungkapkan terhadap persyaratan catatan keimigrasian untuk jalur yang Anda tanyakan, lalu menilai apakah berkas tersebut dapat diajukan apa adanya.",
        "Siapkan tanggal dan instansi penerbit dari setiap catatan pengadilan atau kepolisian, beserta dokumen apa pun yang menunjukkan perkara telah ditutup. Jangan kirimkan apa pun di sini — konsultan Bali Zero dapat memberi tahu ke mana setiap dokumen harus dikirim.",
        "Konsultan Bali Zero dapat meninjau hal ini sebelum jalur dikonfirmasi, dan dapat memberi tahu Anda perkiraan waktu untuk kasus Anda.",
      ],
    ],
  ] as const)(
    "renders all four criminal review elements in %s",
    (language, labels, texts) => {
      renderReview(["DISCLOSED_CRIMINAL_RECORD_REVIEW"], {}, {}, language);
      labels.forEach((label) =>
        expect(screen.getByText(label)).toBeInTheDocument(),
      );
      texts.forEach((value) =>
        expect(screen.getByText(value)).toBeInTheDocument(),
      );
      expect(
        document.querySelectorAll(".oracle-review-elements dt"),
      ).toHaveLength(4);
      expect(
        document.querySelectorAll(".oracle-review-elements dd"),
      ).toHaveLength(4);
    },
  );

  it("renders no review elements for the activity-boundary hold", () => {
    const { container } = renderReview(
      ["DISCLOSED_ACTIVITY_BOUNDARY_REVIEW"],
      {},
    );
    expect(
      screen.getByText("Copy for DISCLOSED_ACTIVITY_BOUNDARY_REVIEW"),
    ).toBeInTheDocument();
    expect(
      container.querySelectorAll(".oracle-review-elements dt"),
    ).toHaveLength(0);
    expect(
      container.querySelectorAll(".oracle-review-elements dd"),
    ).toHaveLength(0);
  });

  it("names the question the visitor answered “Not sure” and edits back to it", () => {
    const onEditMissingInput = vi.fn();
    const { container } = renderReview(
      ["DISCLOSED_UNCERTAINTY_REVIEW"],
      { category: "business", trip_scope: "unsure" },
      { onEditMissingInput },
    );

    expect(
      screen.getByText(
        "You answered “Not sure” to: Is this your only purpose for the trip?",
      ),
    ).toBeInTheDocument();
    expect(container.querySelectorAll("[data-review-cause]")).toHaveLength(1);

    fireEvent.click(
      screen.getByRole("button", {
        name: "Edit your answer to: Is this your only purpose for the trip?",
      }),
    );
    expect(onEditMissingInput).toHaveBeenCalledWith("trip_scope");
  });

  it("names the same cause in Indonesian", () => {
    renderReview(
      ["DISCLOSED_UNCERTAINTY_REVIEW"],
      { trip_scope: "unsure" },
      {},
      "id",
    );
    expect(
      screen.getByText(
        "Anda menjawab “Tidak yakin” pada: Apakah ini satu-satunya tujuan perjalanan Anda?",
      ),
    ).toBeInTheDocument();
  });

  it("quotes the answer itself when the hold is an undecidable activity", () => {
    renderReview(["DISCLOSED_ACTIVITY_BOUNDARY_REVIEW"], {
      category: "business",
      business_activity: "training",
    });
    expect(
      screen.getByText(
        "You answered “Giving or receiving training” to: What will you mainly do on the business trip?",
      ),
    ).toBeInTheDocument();
  });

  it("attributes a disclosure hold to the review gate the visitor ticked", () => {
    const { container } = renderReview(["DISCLOSED_HEALTH_CONCERN_REVIEW"], {
      review_gate: "health_flag",
    });
    expect(
      container.querySelector('[data-review-cause="review_gate"]'),
    ).not.toBeNull();
  });

  it("attributes nothing when no answer of this walk demonstrates the code", () => {
    const { container } = renderReview(
      ["DISCLOSED_MULTI_PURPOSE_TRIP_REVIEW"],
      {
        category: "business",
        trip_scope: "single",
      },
    );
    expect(container.querySelectorAll("[data-review-cause]")).toHaveLength(0);
    expect(
      screen.getByText("Copy for DISCLOSED_MULTI_PURPOSE_TRIP_REVIEW"),
    ).toBeInTheDocument();
  });

  it("groups a source hold as ours and never attributes it to an answer", () => {
    const { container } = renderReview(["DECISIVE_SOURCE_STALE"], {
      category: "business",
      trip_scope: "unsure",
    });
    expect(
      screen.getByRole("heading", {
        name: "Checks on our side, not on your answers",
      }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", {
        name: "What a Bali Zero advisor will check about your case",
      }),
    ).toBeNull();
    expect(container.querySelectorAll("[data-review-cause]")).toHaveLength(0);
  });

  it("renders both groups under their own headings when both are held", () => {
    renderReview(
      ["DISCLOSED_UNCERTAINTY_REVIEW", "SAFETY_CRITICAL_SOURCE_STALE"],
      { trip_scope: "unsure" },
    );
    expect(
      screen.getByRole("heading", {
        name: "What a Bali Zero advisor will check about your case",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", {
        name: "Checks on our side, not on your answers",
      }),
    ).toBeInTheDocument();
  });

  // Guard, not decoration: a new source/system code added to the copy map
  // would otherwise render silently under "about your case" — the exact
  // mis-attribution PR-O4 exists to remove.
  it("classifies every source/system code the copy map knows", () => {
    const unclassified = Object.keys(REVIEW_REASON_COPY).filter(
      (code) =>
        /^(DECISIVE_|SAFETY_CRITICAL_|MINOR_GUARDIAN_PRIVACY)/.test(code) &&
        !SYSTEM_REVIEW_REASON_CODES.has(code),
    );
    expect(unclassified).toEqual([]);
  });

  // The attribution mirrors `mapDisclosedReviewFlags`; if either side drifts,
  // this goes red rather than showing a cause the engine never held on.
  it.each<[string, string, Record<string, string>]>([
    ["DISCLOSED_UNCERTAINTY_REVIEW", "NOT_CERTAIN", { trip_scope: "unsure" }],
    [
      "DISCLOSED_ACTIVITY_BOUNDARY_REVIEW",
      "ACTIVITY_BOUNDARY",
      { business_activity: "training" },
    ],
    [
      "DISCLOSED_MULTI_PURPOSE_TRIP_REVIEW",
      "MULTI_PURPOSE_TRIP",
      { trip_scope: "multiple" },
    ],
    [
      "DISCLOSED_CRIMINAL_RECORD_REVIEW",
      "CRIMINAL_RECORD",
      { review_gate: "criminal_record" },
    ],
  ])(
    "only attributes %s when the mapper really raises %s",
    (code, flag, facts) => {
      expect(demonstratedReviewCauses(code, facts).length).toBeGreaterThan(0);
      expect(mapDisclosedReviewFlags(facts)).toContain(flag);
      expect(demonstratedReviewCauses(code, {})).toEqual([]);
    },
  );

  it.each(["other", "invest"])(
    "localizes uncertain sponsorship in the %s interview and result",
    (category) => {
      for (const language of ["en", "id"] as const) {
        const prompt = translate(
          language,
          "q.family_sponsor_confirmed.general",
        );
        const expected = translate(language, "assumption.generic", {
          question: prompt,
        });
        const facts = { category, family_sponsor_confirmed: "unsure" };
        const assumptions = [
          {
            id: "sponsor-uncertain",
            questionId: "family_sponsor_confirmed",
            editable: true,
          },
        ];
        const result = render(
          <OutcomeSheet
            language={language}
            facts={facts}
            outcome={{
              ...reviewOutcome(["DISCLOSED_UNCERTAINTY_REVIEW"]),
              assumptions,
            }}
          />,
        );
        expect(screen.getByText(expected)).toBeInTheDocument();
        result.unmount();
        expect(
          assumptionDisplay(language, "family_sponsor_confirmed", facts),
        ).toBe(expected);
      }
    },
  );

  it("names the question in the assumptions receipt instead of a raw key", () => {
    render(
      <OutcomeSheet
        language="en"
        outcome={{
          ...reviewOutcome(["DISCLOSED_UNCERTAINTY_REVIEW"]),
          assumptions: [
            {
              id: "assumption-1",
              questionId: "trip_scope",
              editable: true,
            },
          ],
        }}
        facts={{ trip_scope: "unsure" }}
      />,
    );
    expect(
      screen.getByText(
        "You marked “Not sure” for “Is this your only purpose for the trip?”; no value was inferred.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("assumption.trip_scope")).toBeNull();
  });

  // Slice A6-2 delta A6-4b (RATIFIED 2026-09-21T15:20:33Z, gate H-1): the
  // seven declared-conservative questions reach the wire as "0"/"no", but
  // before this delta the receipt still rendered the generic "no value was
  // inferred" sentence for them — now FALSE, since a value WAS inferred.
  // `assumptionDisplay` must resolve their own `assumption.<id>` key
  // instead of falling through to `assumption.generic`, in both languages.
  // Slice A6-bis adds two more: `diaspora_documents` ("no") and
  // `retirement_basis` ("undecided"); NC-08 adds `secondhome_property_title`,
  // ten in total here (`retirement_penjamin_confirmed` tested separately).
  const TEN_DECLARED_CONSERVATIVE_QUESTIONS = [
    "secondhome_deposit_usd",
    "secondhome_property_title",
    "secondhome_property_value_usd",
    "secondhome_passive_income_usd",
    "secondhome_state_bank",
    "secondhome_own_name",
    "study_admission_confirmed",
    "study_sponsor_confirmed",
    "diaspora_documents",
    "retirement_basis",
  ] as const;

  it.each(TEN_DECLARED_CONSERVATIVE_QUESTIONS)(
    "assumptionDisplay names the value assumed for %s instead of falling through to the generic sentence (A6-4b)",
    (questionId) => {
      for (const language of ["en", "id"] as const) {
        const question = QUESTIONS[questionId];
        const generic = translate(language, "assumption.generic", {
          question: question
            ? translate(language, question.i18nKey as I18nKey)
            : questionId,
        });
        const text = assumptionDisplay(language, questionId, {});
        expect(text).not.toBe(generic);
        expect(text).toBe(
          translate(language, `assumption.${questionId}` as I18nKey),
        );
      }
    },
  );

  it("the OutcomeSheet receipt renders the specific assumption string, not the generic fallback, for a declared-conservative question", () => {
    render(
      <OutcomeSheet
        language="en"
        outcome={{
          ...reviewOutcome(["DISCLOSED_UNCERTAINTY_REVIEW"]),
          assumptions: [
            {
              id: "assumption-1",
              questionId: "secondhome_deposit_usd",
              editable: true,
            },
          ],
        }}
        facts={{ secondhome_deposit_usd: "0" }}
      />,
    );
    expect(
      screen.getByText(
        translate("en", "assumption.secondhome_deposit_usd" as I18nKey),
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(
        "You marked “Not sure” for “What bank deposit can you document?”; no value was inferred.",
      ),
    ).toBeNull();
  });

  // flow.ts's EDIT resets the whole interview when its target is absent from
  // history, and `facts` is pruned to history — so a cause is only ever
  // offered for a question this walk actually asked.
  it("never attributes a question this walk did not answer", () => {
    expect(
      demonstratedReviewCauses("DISCLOSED_MULTI_PURPOSE_TRIP_REVIEW", {
        category: "business",
      }),
    ).toEqual([]);
    expect(
      demonstratedReviewCauses("DISCLOSED_UNCERTAINTY_REVIEW", {
        not_a_question: "unsure",
      }),
    ).toEqual([]);
  });
});

// Slice A3-M, M7-bis (routed from a conductor ruling on the builder's own
// finding): the doc comment above `REVIEW_GATE_CAUSE_ITEM`
// (OutcomeSheet.tsx:183-190) claims the file "re-derives every row through
// mapDisclosedReviewFlags" — the `it.each` above only exercises 4 curated
// examples, not every row. `REVIEW_GATE_CAUSE_ITEM` itself is module-private
// by design (mirrored, never imported, per that same comment), so this
// suite proves coverage INDIRECTLY through the exported
// `demonstratedReviewCauses`, never by touching production code. Shared
// with M7-ter below (same derivation), so the two helpers live at module
// scope rather than duplicated per describe block.
const M7_HERE = path.dirname(fileURLToPath(import.meta.url));
const M7_EVALUATE_PATH = path.resolve(
  M7_HERE,
  "../../../../../../..",
  "apps/backend-rag/backend/services/visa_engine/evaluate_path.py",
);

/**
 * Derives the DisclosedReviewFlag -> REVIEW code map straight from the
 * backend's own `_DISCLOSED_REVIEW_REASON_CODES`
 * (evaluate_path.py:1132-1150) — never hand-typed, so a rename on either
 * side turns this red instead of silently drifting. Handles both the
 * single-line and the one parenthesised multi-line entry
 * (CONFLICTING_IMMIGRATION_STATUS) the same way A5's own extractor does.
 */
function reviewCodeByFlag(): Record<string, string> {
  const text = fs.readFileSync(M7_EVALUATE_PATH, "utf-8");
  const marker =
    "_DISCLOSED_REVIEW_REASON_CODES: MappingProxyType[DisclosedReviewFlag, str] = MappingProxyType(";
  const start = text.indexOf(marker);
  if (start === -1) {
    throw new Error(
      `_DISCLOSED_REVIEW_REASON_CODES not found in ${M7_EVALUATE_PATH} — evaluate_path.py renamed or moved the map`,
    );
  }
  const end = text.indexOf("\n)\n", start);
  const block = text.slice(start, end);
  const pattern = /DisclosedReviewFlag\.(\w+):\s*\(?\s*"([A-Z_]+)"/g;
  const map: Record<string, string> = {};
  let match: RegExpExecArray | null;
  // eslint-disable-next-line no-cond-assign
  while ((match = pattern.exec(block)) !== null) {
    map[match[1]] = match[2];
  }
  return map;
}

// Independently-sourced list of the real checklist items — never
// hand-typed alongside REVIEW_GATE_CAUSE_ITEM's own rows.
const REAL_REVIEW_GATE_ITEMS = REVIEW_GATE_ITEMS.filter(
  (item) => item !== "none",
);

describe("OutcomeSheet — REVIEW_GATE_CAUSE_ITEM row coverage (M7-bis)", () => {
  it("derives: every review_gate item's flag demonstrably attributes back through REVIEW_GATE_CAUSE_ITEM", () => {
    const flagToReviewCode = reviewCodeByFlag();
    const badFlagCount: string[] = [];
    const unmappedFlag: string[] = [];
    const missing: string[] = [];
    for (const item of REAL_REVIEW_GATE_ITEMS) {
      const flags = mapDisclosedReviewFlags({ review_gate: item });
      if (flags.length !== 1) {
        badFlagCount.push(`${item} raised ${flags.length} flags, expected 1`);
        continue;
      }
      const [flag] = flags;
      const code = flagToReviewCode[flag];
      if (!code) {
        unmappedFlag.push(
          `${flag} (from ${item}) has no REVIEW code in evaluate_path.py`,
        );
        continue;
      }
      const causes = demonstratedReviewCauses(code, { review_gate: item });
      if (causes.length === 0) missing.push(`${item} (${code})`);
    }
    expect(badFlagCount).toEqual([]);
    expect(unmappedFlag).toEqual([]);
    expect(missing).toEqual([]);
  });

  // A literal pin of the row-key SET, observed indirectly through
  // `demonstratedReviewCauses` since `REVIEW_GATE_CAUSE_ITEM` stays
  // module-private by design. Twelve entries verified against the source
  // on this base (the nine pre-A3-M rows plus M1's three) — not fourteen:
  // `CONFLICTING_IMMIGRATION_STATUS` and `MULTI_PURPOSE_TRIP` are two of
  // the fourteen DisclosedReviewFlag members that are NOT review_gate
  // checklist items (PLAN §1.5 / M7's own note), so they are correctly
  // absent here.
  const EXPECTED_REVIEW_GATE_CODES = [
    "DISCLOSED_CRIMINAL_RECORD_REVIEW",
    "DISCLOSED_HEALTH_CONCERN_REVIEW",
    "DISCLOSED_PRIOR_VISA_REFUSAL_REVIEW",
    "DISCLOSED_PEP_OR_SANCTIONS_REVIEW",
    "DISCLOSED_SOURCE_OF_FUNDS_REVIEW",
    "DISCLOSED_DIPLOMATIC_PASSPORT_REVIEW",
    "DISCLOSED_AMBIGUOUS_SPONSOR_REVIEW",
    "DISCLOSED_UNCERTAINTY_REVIEW",
    "DISCLOSED_ACTIVITY_BOUNDARY_REVIEW",
    "DISCLOSED_PAST_OVERSTAY_REVIEW",
    "DISCLOSED_BLACKLIST_ENTRY_REVIEW",
    "DISCLOSED_IMMIGRATION_INVESTIGATION_REVIEW",
  ].sort();

  it("pins the row-key set: exactly twelve codes attribute a review_gate cause", () => {
    const flagToReviewCode = reviewCodeByFlag();
    const attributing = REAL_REVIEW_GATE_ITEMS.map((item) => {
      const [flag] = mapDisclosedReviewFlags({ review_gate: item });
      return flagToReviewCode[flag];
    }).sort();
    expect(attributing).toEqual(EXPECTED_REVIEW_GATE_CODES);
    const noItemFound: string[] = [];
    const noCauseFound: string[] = [];
    for (const code of EXPECTED_REVIEW_GATE_CODES) {
      const item = REAL_REVIEW_GATE_ITEMS.find((candidate) => {
        const [flag] = mapDisclosedReviewFlags({ review_gate: candidate });
        return flagToReviewCode[flag] === code;
      });
      if (item === undefined) {
        noItemFound.push(code);
        continue;
      }
      if (demonstratedReviewCauses(code, { review_gate: item }).length === 0) {
        noCauseFound.push(code);
      }
    }
    expect(noItemFound).toEqual([]);
    expect(noCauseFound).toEqual([]);
  });
});

// Slice A3-M, M7-ter (conductor ruling R-REWORK-A3M, OBS-A3M-2): M7-bis's
// row-key pin cannot go RED in the ADD direction — `demonstratedReviewCauses`
// has no way to observe a row that no disclosed flag ever triggers, so an
// extra `BOGUS_GATE_PROBE_REVIEW: "criminal_record"` row stays invisible to
// it. This suite closes that gap with a TEST-ONLY change: it enumerates
// `REVIEW_GATE_CAUSE_ITEM`'s declared KEYS straight from OutcomeSheet.tsx's
// own source text — the same technique `reviewCodeByFlag` above already
// applies to evaluate_path.py — so both an added and a dropped row are
// visible without exporting the module-private map.
describe("OutcomeSheet — REVIEW_GATE_CAUSE_ITEM keys enumerated from source text (M7-ter)", () => {
  const OWN_PATH = path.resolve(M7_HERE, "OutcomeSheet.tsx");

  function sourceDeclaredKeys(): string[] {
    const text = fs.readFileSync(OWN_PATH, "utf-8");
    const marker = "const REVIEW_GATE_CAUSE_ITEM";
    const start = text.indexOf(marker);
    if (start === -1) {
      throw new Error(
        `${marker} not found in ${OWN_PATH} — REVIEW_GATE_CAUSE_ITEM renamed or moved`,
      );
    }
    const end = text.indexOf("\n};", start);
    if (end === -1) {
      throw new Error(
        `no closing "\\n};" found for REVIEW_GATE_CAUSE_ITEM in ${OWN_PATH}`,
      );
    }
    const block = text.slice(start, end);
    const pattern = /^\s*([A-Z_]+):\s*"/gm;
    const keys: string[] = [];
    let match: RegExpExecArray | null;
    // eslint-disable-next-line no-cond-assign
    while ((match = pattern.exec(block)) !== null) {
      keys.push(match[1]);
    }
    return keys;
  }

  it("declares REVIEW_GATE_CAUSE_ITEM with no duplicate key", () => {
    const keys = sourceDeclaredKeys();
    const duplicates = keys.filter((key, i) => keys.indexOf(key) !== i);
    expect(duplicates).toEqual([]);
  });

  // A3'-M (M4) named exception: DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH is a
  // NO_SUPPORTED_PATH code, never a DisclosedReviewFlag one —
  // `_DISCLOSED_REVIEW_REASON_CODES` (evaluate_path.py) never carries it, so
  // `reviewCodeByFlag`/`mapDisclosedReviewFlags` cannot derive it the way
  // every other row here is derived. It is named and excluded from the
  // derived-set comparison below rather than silently failing it — an
  // ADDITION beyond this one exception still goes red.
  const NO_PATH_ONLY_KEYS = ["DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH"];

  it("declares exactly the key set REVIEW_GATE_ITEMS derives, plus A3'-M's one declared NO_PATH exception — an extra or a missing row is named", () => {
    const flagToReviewCode = reviewCodeByFlag();
    const derived = REAL_REVIEW_GATE_ITEMS.map((item) => {
      const [flag] = mapDisclosedReviewFlags({ review_gate: item });
      return flagToReviewCode[flag];
    }).sort();
    const declared = sourceDeclaredKeys()
      .filter((key) => !NO_PATH_ONLY_KEYS.includes(key))
      .sort();
    expect(declared).toEqual(derived);
    for (const key of NO_PATH_ONLY_KEYS) {
      expect(sourceDeclaredKeys()).toContain(key);
    }
  });

  it("declares exactly as many rows as REVIEW_GATE_ITEMS has real checklist items, plus one for A3'-M's declared NO_PATH exception (derived, not typed)", () => {
    expect(sourceDeclaredKeys().length).toEqual(
      REAL_REVIEW_GATE_ITEMS.length + NO_PATH_ONLY_KEYS.length,
    );
  });
});

// Slice A3'-M (M4): the sourceless dead end names its cause exactly like
// `DISCLOSED_ACTIVITY_BOUNDARY_REVIEW` does — same table
// (`ACTIVITY_BOUNDARY_DECIDABLE_ANSWERS`), same undecidable-answer branch,
// different destination state. This suite ENUMERATES every undecidable
// answer (tree.ts's own option lists, plus "unsure", minus the decidable
// table) rather than a curated few, so a question added to the table later
// without a matching tree.ts option — or a tree.ts option added without
// updating the table — cannot silently go untested.
describe("OutcomeSheet — DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH names the same undecidable causes as the _REVIEW hold (A3'-M M4)", () => {
  const CODE = "DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH";

  interface UndecidableCase {
    questionId: string;
    answer: string;
  }

  function undecidableCases(): UndecidableCase[] {
    const cases: UndecidableCase[] = [];
    for (const [questionId, decidable] of Object.entries(
      ACTIVITY_BOUNDARY_DECIDABLE_ANSWERS,
    ) as [string, readonly string[]][]) {
      const question = QUESTIONS[questionId];
      if (!question) {
        throw new Error(
          `${questionId} (ACTIVITY_BOUNDARY_DECIDABLE_ANSWERS) is no longer a question in tree.ts`,
        );
      }
      const optionKeys = question.options.map((option) => option.key);
      const undecidable = [...optionKeys, "unsure"].filter(
        (key) => !decidable.includes(key),
      );
      for (const answer of undecidable) {
        cases.push({ questionId, answer });
      }
    }
    return cases;
  }

  const CASES = undecidableCases();

  it("guards the guard: the enumeration is non-empty", () => {
    expect(CASES.length).toBeGreaterThan(0);
  });

  it.each(CASES)(
    "names $questionId as the demonstrated cause for its own undecidable answer $answer (M4)",
    ({ questionId, answer }) => {
      const causes = demonstratedReviewCauses(CODE, { [questionId]: answer });
      expect(causes.length).toBeGreaterThan(0);
      expect(causes.some((cause) => cause.questionId === questionId)).toBe(
        true,
      );
    },
  );

  it("attributes the review-gate item to activity_boundary (M4, REVIEW_GATE_CAUSE_ITEM)", () => {
    expect(
      demonstratedReviewCauses(CODE, { review_gate: "activity_boundary" }),
    ).toEqual([{ questionId: "review_gate", value: "activity_boundary" }]);
  });

  it("innocence: a DECIDABLE answer names no cause", () => {
    expect(
      demonstratedReviewCauses(CODE, { business_activity: "meetings" }),
    ).toEqual([]);
  });

  it("innocence: no answer at all names no cause", () => {
    expect(demonstratedReviewCauses(CODE, {})).toEqual([]);
  });

  it("renders [data-review-cause] and the Edit button on a NO_SUPPORTED_PATH sheet, and the button reopens the right question (M4 wiring, FIX-3)", () => {
    const onEditMissingInput = vi.fn();
    const { container } = render(
      <OutcomeSheet
        language="en"
        outcome={{
          ...(outcomeFor("NO_SUPPORTED_PATH") as NoSupportedPathOutcome),
          noPathReasons: [{ ...reason, code: CODE }],
          alternatives: [],
        }}
        facts={{ category: "business", business_activity: "training" }}
        onEditMissingInput={onEditMissingInput}
      />,
    );
    expect(container.querySelectorAll("[data-review-cause]")).toHaveLength(1);
    expect(screen.getByText(/bring the invitation or agenda/i)).toBeVisible();
    fireEvent.click(
      screen.getByRole("button", { name: /^Edit your answer to:/ }),
    );
    expect(onEditMissingInput).toHaveBeenCalledWith("business_activity");
  });
});

describe("No-path next steps", () => {
  const noPath = {
    ...(outcomeFor("NO_SUPPORTED_PATH") as NoSupportedPathOutcome),
    alternatives: [],
  };
  const transition = {
    category: "other",
    other_purpose: "permit_transition",
    in_indonesia: "yes",
    holds_stay_permit: "yes",
    stay_permit_code: "E23",
    wants_onshore_conversion: "yes",
    application_channel: "ONSHORE_CONVERSION",
    bridge_destination: "E28A",
    bridge_filing_receipt: "yes",
    stay_days: "121",
    permit_expiry: "2099-12-31",
  };

  it.each([
    [
      "en",
      /Which procedure is shown on your filing receipt/i,
      /Review your answer:/i,
    ],
    ["id", /Prosedur mana yang tercantum/i, /Periksa jawaban Anda:/i],
  ] as const)(
    "reopens the conflicting channel in %s",
    (language, prompt, editLabel) => {
      const edit = vi.fn();
      render(
        <OutcomeSheet
          language={language}
          outcome={noPath}
          facts={transition}
          onEditMissingInput={edit}
        />,
      );
      expect(screen.getByText(prompt)).toBeVisible();
      fireEvent.click(screen.getByRole("button", { name: editLabel }));
      expect(edit).toHaveBeenCalledWith("application_channel");
    },
  );

  it.each([
    ["yes", "stay_permit_code"],
    ["no", "current_status_code"],
    ["unsure", "holds_stay_permit"],
  ])(
    "reopens the origin answer for a %s permit response",
    (holds, question) => {
      const edit = vi.fn();
      render(
        <OutcomeSheet
          language="en"
          outcome={noPath}
          facts={{
            ...transition,
            application_channel: "STATUS_BRIDGING",
            holds_stay_permit: holds,
            stay_permit_code: "unsure",
            current_status_code: holds === "unsure" ? "B1" : "C1",
          }}
          onEditMissingInput={edit}
        />,
      );
      fireEvent.click(
        screen.getByRole("button", { name: /Review your answer:/i }),
      );
      expect(edit).toHaveBeenCalledWith(question);
    },
  );

  it("shows the duration check after the channel agrees", () => {
    const edit = vi.fn();
    render(
      <OutcomeSheet
        language="en"
        outcome={noPath}
        facts={{ ...transition, application_channel: "STATUS_BRIDGING" }}
        onEditMissingInput={edit}
      />,
    );
    expect(screen.getByText(/cannot be extended/i)).toBeVisible();
    fireEvent.click(
      screen.getByRole("button", { name: /Review your answer:/i }),
    );
    expect(edit).toHaveBeenCalledWith("stay_days");
  });
});

describe("OutcomeSheet — D23 Second Home Studio", () => {
  const reviewReasonFor = (code: string): OutcomeReason => ({
    code,
    message: text(`Copy for ${code}`, `Salinan untuk ${code}`),
    sourceIds: [],
  });

  const reviewOutcome = (
    codes: readonly [string, ...string[]],
  ): HumanReviewOutcome => ({
    ...common(),
    state: "HUMAN_REVIEW_REQUIRED",
    candidates: [],
    reviewReasons: [
      reviewReasonFor(codes[0]),
      ...codes.slice(1).map(reviewReasonFor),
    ],
  });

  function renderReview(
    codes: readonly [string, ...string[]],
    language: Language = "en",
  ) {
    return render(
      <OutcomeSheet
        language={language}
        outcome={reviewOutcome(codes)}
        facts={FACTS}
      />,
    );
  }

  // GUILT: the only review reason is the Studio code — this hold must never
  // read as "a person will check", and the self-serve link must be present.
  it("links to the Second Home Studio and drops the consultant wording when it is the only hold", () => {
    renderReview([SECOND_HOME_STUDIO_REVIEW_REASON_CODE]);

    const link = screen.getByRole("link", {
      name: "Open the Second Home Studio",
    });
    expect(link).toHaveAttribute("href", SECOND_HOME_STUDIO_URL);

    expect(
      screen.queryByText(
        "Your case needs a Bali Zero advisor’s review — nothing was guessed on your behalf.",
      ),
    ).toBeNull();
    expect(
      screen.queryByRole("heading", {
        name: "What a Bali Zero advisor will check about your case",
      }),
    ).toBeNull();
    expect(
      screen.queryByRole("heading", {
        name: "Checks on our side, not on your answers",
      }),
    ).toBeNull();
    expect(
      screen.getByText(`Copy for ${SECOND_HOME_STUDIO_REVIEW_REASON_CODE}`),
    ).toBeInTheDocument();
  });

  it("shows the Studio link's ID label and drops the ID consultant wording", () => {
    renderReview([SECOND_HOME_STUDIO_REVIEW_REASON_CODE], "id");

    expect(
      screen.getByRole("link", { name: "Buka Second Home Studio" }),
    ).toHaveAttribute("href", SECOND_HOME_STUDIO_URL);
    expect(
      screen.queryByText(
        "Kasus Anda butuh penilaian manusia — tidak ada yang ditebak atas nama Anda.",
      ),
    ).toBeNull();
  });

  // INNOCENCE: any other review code renders exactly as before — generic
  // body, normal case-review heading, and no Studio link anywhere.
  it("leaves an unrelated review reason unchanged, with no Studio link", () => {
    renderReview(["DISCLOSED_UNCERTAINTY_REVIEW"]);

    expect(
      screen.getByText(
        "Your case needs a Bali Zero advisor’s review — nothing was guessed on your behalf.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", {
        name: "What a Bali Zero advisor will check about your case",
      }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Open the Second Home Studio" }),
    ).toBeNull();
  });

  // A case that ALSO carries a different hold keeps the generic body and the
  // normal groups — the override is scoped to "Studio is the ONLY reason".
  it("keeps the generic body, and still links the Studio, when the Studio code shares the hold with another reason", () => {
    renderReview([
      SECOND_HOME_STUDIO_REVIEW_REASON_CODE,
      "DISCLOSED_UNCERTAINTY_REVIEW",
    ]);

    expect(
      screen.getByText(
        "Your case needs a Bali Zero advisor’s review — nothing was guessed on your behalf.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Open the Second Home Studio" }),
    ).toHaveAttribute("href", SECOND_HOME_STUDIO_URL);
  });

  // GUILT: the disclaimer's "always go to a human" line must not appear
  // anywhere on the page when the Studio code is the only hold.
  it("swaps the disclaimer's human line for Studio-specific copy when it is the only hold", () => {
    const { container } = renderReview([SECOND_HOME_STUDIO_REVIEW_REASON_CODE]);
    const disclaimer = container.querySelector(".oracle-disclaimer");
    expect(disclaimer).toHaveTextContent(
      "This result is about a declared guarantee figure below the Second Home (E33) thresholds — the Second Home Studio shows the routes and the numbers for your case.",
    );
    expect(container.textContent).not.toMatch(/\ba human\b/i);
    expect(container.textContent).not.toMatch(/consultant/i);
  });

  // GUILT (ID): "penahanan" reads as detention to an applicant — a decision
  // hold on an immigration page must never be worded that way.
  it("swaps the ID disclaimer line too, without detention or human wording", () => {
    const { container } = renderReview(
      [SECOND_HOME_STUDIO_REVIEW_REASON_CODE],
      "id",
    );
    const disclaimer = container.querySelector(".oracle-disclaimer");
    expect(disclaimer).toHaveTextContent(
      "Hasil ini berkaitan dengan angka jaminan yang Anda nyatakan, yang masih di bawah ambang batas Rumah Kedua (E33)",
    );
    expect(disclaimer?.textContent ?? "").not.toMatch(/penahanan|ditahan/i);
    expect(container.textContent).not.toMatch(/manusia/i);
  });

  // INNOCENCE: a mixed hold (Studio + another reason) keeps the generic
  // disclaimer line.
  it("keeps the generic disclaimer line when the Studio code shares the hold with another reason", () => {
    const { container } = renderReview([
      SECOND_HOME_STUDIO_REVIEW_REASON_CODE,
      "DISCLOSED_UNCERTAINTY_REVIEW",
    ]);
    const disclaimer = container.querySelector(".oracle-disclaimer");
    expect(disclaimer).toHaveTextContent(
      "If you disclosed a criminal record, or gave an answer these rules cannot assess, a Bali Zero advisor reviews your case before any path is confirmed. Any other disclosure appears on your result as a condition we check with you before filing. The decision is always Ditjen Imigrasi’s, never this tool’s.",
    );
  });

  it("removes the old human-review footer in EN and ID", () => {
    const { container: en } = renderReview(["DISCLOSED_UNCERTAINTY_REVIEW"]);
    expect(en.textContent).not.toContain(
      "Complex or flagged cases always go to a human",
    );
    const { container: id } = renderReview(
      ["DISCLOSED_UNCERTAINTY_REVIEW"],
      "id",
    );
    expect(id.textContent).not.toContain("selalu diteruskan ke manusia");
  });

  // GUILT: the share text (built from the same headline VerdictReveal
  // shows, per `engine-adapter.ts`'s `isSecondHomeStudioOnly`) must not
  // carry "needs a human, not an algorithm" for a Studio-only hold.
  it("builds Studio-specific share text with no human/algorithm wording", async () => {
    renderReview([SECOND_HOME_STUDIO_REVIEW_REASON_CODE]);
    const writeText = navigator.clipboard.writeText as ReturnType<typeof vi.fn>;
    writeText.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "Copy summary" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
    const summary = writeText.mock.calls[0]?.[0] as string;
    expect(summary).toContain("Below the Second Home guarantee threshold");
    expect(summary).not.toMatch(/\ba human\b/i);
    expect(summary).not.toMatch(/algorithm/i);
  });

  // INNOCENCE: any other review code keeps the pre-existing share headline.
  it("keeps the generic human-review headline in share text for an unrelated review code", async () => {
    renderReview(["DISCLOSED_UNCERTAINTY_REVIEW"]);
    const writeText = navigator.clipboard.writeText as ReturnType<typeof vi.fn>;
    writeText.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "Copy summary" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
    const summary = writeText.mock.calls[0]?.[0] as string;
    expect(summary).toContain("This needs a human, not an algorithm");
  });
});

// Slice A2 (PLAN VISA-ORACLE-DW-20260919 §1.6, N4-N5): `notices[]` renders
// with the verdict, never behind a disclosure glyph.
describe("OutcomeSheet — conditions on the verdict", () => {
  const CONDITION_ONE: OutcomeReason = {
    code: "DISCLOSED_HEALTH_CONCERN_CONDITION",
    message: text(
      "Health concern condition fixture",
      "Fixture kondisi kesehatan",
    ),
    sourceIds: [],
  };
  const CONDITION_TWO: OutcomeReason = {
    code: "DISCLOSED_PEP_OR_SANCTIONS_CONDITION",
    message: text("PEP condition fixture", "Fixture kondisi PEP"),
    sourceIds: [],
  };

  it.each<Language>(["en", "id"])(
    "renders a single condition with the verdict in %s",
    (language) => {
      const outcome = outcomeFor("SUPPORTED_CANDIDATES", [CONDITION_ONE]);
      renderSheet("SUPPORTED_CANDIDATES", language, { outcome });
      expect(
        screen.getByText(CONDITION_ONE.message[language]),
      ).toBeInTheDocument();
    },
  );

  it("shows the new footer on a supported verdict with a notice", () => {
    const outcome = outcomeFor("SUPPORTED_CANDIDATES", [CONDITION_ONE]);
    const { container } = renderSheet("SUPPORTED_CANDIDATES", "en", {
      outcome,
    });
    expect(container.textContent).toContain(
      "If you disclosed a criminal record, or gave an answer these rules cannot assess, a Bali Zero advisor reviews your case before any path is confirmed. Any other disclosure appears on your result as a condition we check with you before filing. The decision is always Ditjen Imigrasi’s, never this tool’s.",
    );
  });

  it("renders many conditions, in order, on the same outcome", () => {
    const outcome = outcomeFor("SUPPORTED_CANDIDATES", [
      CONDITION_ONE,
      CONDITION_TWO,
    ]);
    const { container } = renderSheet("SUPPORTED_CANDIDATES", "en", {
      outcome,
    });
    const items = container.querySelectorAll(
      ".oracle-outcome__conditions .oracle-reason-list > li",
    );
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent(CONDITION_ONE.message.en);
    expect(items[1]).toHaveTextContent(CONDITION_TWO.message.en);
  });

  it("renders a condition next to a HUMAN_REVIEW_REQUIRED verdict too — notices has no state constraint", () => {
    const outcome = outcomeFor("HUMAN_REVIEW_REQUIRED", [CONDITION_ONE]);
    renderSheet("HUMAN_REVIEW_REQUIRED", "en", { outcome });
    expect(screen.getByText(CONDITION_ONE.message.en)).toBeInTheDocument();
  });

  it.each<Language>(["en", "id"])(
    "renders NEEDS_INPUT with one condition and missing-input UI without a reached-result intro",
    (language) => {
      const outcome = outcomeFor("NEEDS_INPUT", [CONDITION_ONE]);
      expect(outcome.candidates).toHaveLength(0);
      const { container } = renderSheet("NEEDS_INPUT", language, { outcome });
      expect(
        screen.getByText(translate(language, "outcome.needs_input_body")),
      ).toBeInTheDocument();
      const conditions = container.querySelector(".oracle-outcome__conditions");
      expect(conditions).toBeInTheDocument();
      expect(conditions).toHaveTextContent(CONDITION_ONE.message[language]);
      const intro = conditions?.querySelector("p");
      expect(intro).toBeInTheDocument();
      if (language === "en") {
        expect(intro).toHaveTextContent(/following items with you before/i);
      } else {
        expect(intro).toHaveTextContent(/hal-hal berikut bersama Anda/i);
      }
      expect(intro?.textContent ?? "").not.toMatch(
        language === "en" ? /result above/i : /hasil di atas/i,
      );
      expect(
        screen.queryByRole("heading", { name: /test path/i }),
      ).not.toBeInTheDocument();
      expect(container.querySelectorAll(".oracle-candidate-card")).toHaveLength(
        0,
      );
    },
  );

  it("renders no conditions section when there are none", () => {
    const { container } = renderSheet("SUPPORTED_CANDIDATES");
    expect(
      container.querySelector(".oracle-outcome__conditions"),
    ).not.toBeInTheDocument();
  });

  // V6 (GATE-A2B-REPORT-6857.md OBS-A2b-6): S6's `aria-labelledby` was
  // structurally correct but pinned by no test — this asserts the section's
  // `aria-labelledby` actually resolves to the rendered title's own `id`,
  // not just that both attributes are present somewhere in the markup.
  it("names the conditions section via aria-labelledby, resolving to the rendered title's id (S6, V6)", () => {
    const outcome = outcomeFor("SUPPORTED_CANDIDATES", [CONDITION_ONE]);
    const { container } = renderSheet("SUPPORTED_CANDIDATES", "en", {
      outcome,
    });
    const section = container.querySelector(".oracle-outcome__conditions");
    expect(section).toBeInTheDocument();
    const labelledBy = section!.getAttribute("aria-labelledby");
    expect(labelledBy).toBeTruthy();
    const title = container.querySelector(`#${labelledBy}`);
    expect(title).toBeInTheDocument();
    expect(title).toHaveTextContent(
      translate("en", "outcome.conditions.title"),
    );
  });
});

// ENDING-ROUND (Dux, 2026-09-27T11:15Z): the approved prototype ending reads
// as a person talking; production showed an engineering wall ("Rank 1",
// "Verified reason: CODE", per-reason source links, a provenance-stamped
// sources/assumptions wall). These tests pin the friendly surface, not the
// removed jargon.
describe("OutcomeSheet — ENDING-ROUND friendly ending surface (E4/E5/E6/E7/E8)", () => {
  const GENERIC_REASON_A: OutcomeReason = {
    code: "SOME_UNMAPPED_CODE",
    message: text(
      "Verified reason: SOME_UNMAPPED_CODE",
      "Alasan terverifikasi: SOME_UNMAPPED_CODE",
    ),
    sourceIds: [],
  };
  const GENERIC_REASON_B: OutcomeReason = {
    code: "OTHER_UNMAPPED_CODE",
    message: text(
      "Verified reason: OTHER_UNMAPPED_CODE",
      "Alasan terverifikasi: OTHER_UNMAPPED_CODE",
    ),
    sourceIds: [],
  };

  function outcomeWithGenericReasons(): OutcomeViewModel {
    const base = outcomeFor("SUPPORTED_CANDIDATES");
    if (base.state !== "SUPPORTED_CANDIDATES") {
      throw new Error("test fixture state mismatch");
    }
    return {
      ...base,
      candidates: [
        { ...CANDIDATE, decisionReasons: [GENERIC_REASON_A, GENERIC_REASON_B] },
      ],
    };
  }

  // A closed `<details>`'s non-summary children are hidden by the browser's
  // own UA stylesheet, not by React unmounting them — jsdom does not apply
  // that layout rule, so `container.textContent` still includes them. This
  // clone-and-strip is the only way to assert "not visible on screen" here.
  function visibleText(container: HTMLElement): string {
    const clone = container.cloneNode(true) as HTMLElement;
    clone.querySelectorAll(".oracle-print-only").forEach((el) => el.remove());
    return clone.textContent ?? "";
  }

  it("E4: drops the Rank chip, and shows no path counter for a single candidate", () => {
    const { container } = renderSheet("SUPPORTED_CANDIDATES");
    expect(screen.queryByText(/^Rank /)).toBeNull();
    expect(container.querySelector(".oracle-candidate-card__index")).toBeNull();
    expect(screen.queryByText(/^Path \d+ of \d+$/)).toBeNull();
  });

  it('shows "Path 1 of 2" counters only when several candidates are shown', () => {
    const base = outcomeFor("SUPPORTED_CANDIDATES");
    if (base.state !== "SUPPORTED_CANDIDATES") {
      throw new Error("test fixture state mismatch");
    }
    const second: OutcomeCandidate = {
      ...CANDIDATE,
      id: "second",
      code: "TEST-2",
      rank: 2,
    };
    render(
      <OutcomeSheet
        language="en"
        outcome={{
          ...base,
          candidates: [CANDIDATE, second],
          pathsRemaining: 2,
        }}
        facts={FACTS}
      />,
    );
    expect(screen.getByText("Path 1 of 2")).toBeInTheDocument();
    expect(screen.getByText("Path 2 of 2")).toBeInTheDocument();
  });

  it("E4: collapses the axis badges and support reasons behind a closed 'Why this fits' disclosure", () => {
    const { container } = renderSheet("SUPPORTED_CANDIDATES");
    const details = container.querySelector(".oracle-candidate__why");
    expect(details).toBeInTheDocument();
    expect((details as HTMLDetailsElement).open).toBe(false);
    expect(
      within(details as HTMLElement).getByText("Legal eligibility"),
    ).toBeInTheDocument();
    expect(screen.getByText("Why this fits")).toBeInTheDocument();
  });

  it.each<Language>(["en", "id"])(
    "E5: collapses every unmapped raw code into ONE generic sentence, never the code itself, in %s",
    (language) => {
      const { container } = render(
        <OutcomeSheet
          language={language}
          outcome={outcomeWithGenericReasons()}
          facts={FACTS}
        />,
      );
      expect(screen.queryByText(/SOME_UNMAPPED_CODE/)).toBeNull();
      expect(screen.queryByText(/OTHER_UNMAPPED_CODE/)).toBeNull();
      expect(
        screen.queryByText(/Verified reason:|Alasan terverifikasi:/),
      ).toBeNull();
      const generic = translate(language, "outcome.reason_generic" as I18nKey);
      expect(screen.getAllByText(generic)).toHaveLength(1);
      expect(visibleText(container)).not.toMatch(
        /\b[A-Z]{2,}(?:_[A-Z0-9]+)+\b/,
      );
    },
  );

  // Found via a live screenshot of the NO_SUPPORTED_PATH ending, which showed
  // "Verified reason: NO_SUPPORTED_PATH" on screen: `noPathReasons` is built
  // by the SAME `reason()`/`reasonMessage()` fallback as a candidate's
  // support reasons (engine-adapter.ts), so it needs the SAME E5 filter.
  // GUILT/innocence pair (second review round): the SUPPORT-flavoured
  // generic sentence ("The assessment supports this option…") would assert
  // support inside a result that is explicitly NOT supported — NO_SUPPORTED_
  // PATH must use its OWN negative-safe generic sentence, never the positive
  // one meant for a candidate.
  it.each<Language>(["en", "id"])(
    "E5 (extended): filters the raw-code fallback on NO_SUPPORTED_PATH with a NEGATIVE-safe sentence, never the positive support one, in %s",
    (language) => {
      const base = outcomeFor("NO_SUPPORTED_PATH");
      if (base.state !== "NO_SUPPORTED_PATH") {
        throw new Error("test fixture state mismatch");
      }
      const outcome: OutcomeViewModel = {
        ...base,
        noPathReasons: [GENERIC_REASON_A],
      };
      render(
        <OutcomeSheet language={language} outcome={outcome} facts={FACTS} />,
      );
      expect(screen.queryByText(/SOME_UNMAPPED_CODE/)).toBeNull();
      expect(
        screen.queryByText(/Verified reason:|Alasan terverifikasi:/),
      ).toBeNull();
      expect(
        screen.getByText(
          translate(language, "outcome.reason_generic_no_path" as I18nKey),
        ),
      ).toBeInTheDocument();
      // Innocence: the POSITIVE support sentence never appears here.
      expect(
        screen.queryByText(
          translate(language, "outcome.reason_generic" as I18nKey),
        ),
      ).toBeNull();
    },
  );

  it("E6/E7: shows Legal references closed by default, listing the source title, with no duplicate per-reason link", () => {
    const { container } = renderSheet("SUPPORTED_CANDIDATES");
    const details = container.querySelector(".oracle-outcome__legal");
    expect(details).toBeInTheDocument();
    expect((details as HTMLDetailsElement).open).toBe(false);
    expect(
      within(details as HTMLElement).getByText("Primary source fixture"),
    ).toBeInTheDocument();
    expect(screen.getByText("Legal references")).toBeInTheDocument();
    expect(screen.getAllByText("Primary source fixture")).toHaveLength(1);
  });

  it("E7/E8: keeps effective/observed/evaluated dates and the freshness badge ONLY inside .oracle-print-only", () => {
    const { container } = renderSheet("SUPPORTED_CANDIDATES");
    const printOnlyText = Array.from(
      container.querySelectorAll(".oracle-print-only"),
    )
      .map((el) => el.textContent)
      .join(" ");
    expect(printOnlyText).toMatch(/last checked/i);
    expect(printOnlyText).toMatch(/Checked on .+ against the sources above\./);
    const visible = visibleText(container);
    expect(visible).not.toMatch(/last checked/i);
    expect(visible).not.toMatch(/Checked on/);
  });

  it("prints a plain 'Checked on' line when there is no source list", () => {
    const base = outcomeFor("SUPPORTED_CANDIDATES");
    const { container } = render(
      <OutcomeSheet
        language="en"
        outcome={{ ...base, sources: [] }}
        facts={FACTS}
      />,
    );
    const printOnly = Array.from(
      container.querySelectorAll(".oracle-print-only"),
    )
      .map((el) => el.textContent)
      .join(" ");
    expect(printOnly).toMatch(/Checked on [^.]+\./);
    expect(printOnly).not.toMatch(/against the sources above/);
  });

  it("E1/E4/E5/E7/E8: never shows 'deterministic engine', 'Rank ', or a raw code on the SUPPORTED_CANDIDATES screen", () => {
    const { container } = renderSheet("SUPPORTED_CANDIDATES");
    const visible = visibleText(container);
    expect(visible).not.toMatch(/deterministic engine/i);
    expect(visible).not.toMatch(/Rank /);
  });

  it("keeps the Studio-only / mixed-review / consent / disclaimer surfaces intact (unchanged by the ending cleanup)", () => {
    renderSheet("HUMAN_REVIEW_REQUIRED");
    for (const line of DISCLAIMER_EN) {
      expect(document.querySelector(".oracle-disclaimer")).toHaveTextContent(
        line,
      );
    }
  });
});

// F1 fix (ORACLE-PROD-20260927 delta, gate finding 1): closed
// `.oracle-candidate__why` / `.oracle-outcome__legal` disclosures used to
// lose their content in print/PDF because a closed `<details>` hides
// content through the browser's own UA slot, not through each child's
// `display`. OutcomeSheet now opens both around a REAL print
// (beforeprint/afterprint, fired by `window.print()`) and closes only the
// ones it opened itself.
describe("OutcomeSheet — print reveals closed disclosures (F1)", () => {
  function detailsIn(container: HTMLElement) {
    return {
      why: container.querySelector(
        "details.oracle-candidate__why",
      ) as HTMLDetailsElement,
      legal: container.querySelector(
        "details.oracle-outcome__legal",
      ) as HTMLDetailsElement,
    };
  }

  it("opens both closed disclosures on beforeprint and closes them again on afterprint", () => {
    const { container } = renderSheet("SUPPORTED_CANDIDATES");
    const { why, legal } = detailsIn(container);
    expect(why.open).toBe(false);
    expect(legal.open).toBe(false);

    window.dispatchEvent(new Event("beforeprint"));
    expect(why.open).toBe(true);
    expect(legal.open).toBe(true);

    window.dispatchEvent(new Event("afterprint"));
    expect(why.open).toBe(false);
    expect(legal.open).toBe(false);
  });

  it("leaves a disclosure the visitor already opened open after afterprint, closing only the one it opened itself", () => {
    const { container } = renderSheet("SUPPORTED_CANDIDATES");
    const { why, legal } = detailsIn(container);
    // The visitor opened "Legal references" before printing.
    legal.open = true;

    window.dispatchEvent(new Event("beforeprint"));
    expect(why.open).toBe(true);
    expect(legal.open).toBe(true);

    window.dispatchEvent(new Event("afterprint"));
    expect(legal.open).toBe(true);
    expect(why.open).toBe(false);
  });

  it("removes its beforeprint/afterprint listeners on unmount", () => {
    const addSpy = vi.spyOn(window, "addEventListener");
    const removeSpy = vi.spyOn(window, "removeEventListener");
    try {
      const { unmount } = renderSheet("SUPPORTED_CANDIDATES");
      unmount();

      const added = addSpy.mock.calls
        .filter(([type]) => type === "beforeprint" || type === "afterprint")
        .map(([type]) => type);
      const removed = removeSpy.mock.calls
        .filter(([type]) => type === "beforeprint" || type === "afterprint")
        .map(([type]) => type);
      expect(added.sort()).toEqual(["afterprint", "beforeprint"]);
      expect(removed.sort()).toEqual(added.sort());

      // No listener left behind — a stray event after unmount is a no-op,
      // never a throw.
      expect(() =>
        window.dispatchEvent(new Event("beforeprint")),
      ).not.toThrow();
    } finally {
      addSpy.mockRestore();
      removeSpy.mockRestore();
    }
  });
});

describe("OutcomeSheet — typical processing time in the share summary", () => {
  const WINDOW = {
    status: "AVAILABLE",
    basisDateIso: "2026-10-09",
    earliestDateIso: "2026-10-20",
    latestDateIso: "2026-10-23",
  } as const;

  async function summaryFor(
    timeline: OutcomeCandidate["timeline"],
    language: Language = "en",
  ): Promise<string> {
    const base = outcomeFor("SUPPORTED_CANDIDATES");
    if (base.state !== "SUPPORTED_CANDIDATES") {
      throw new Error("test fixture state mismatch");
    }
    render(
      <OutcomeSheet
        language={language}
        outcome={{
          ...base,
          candidates: [
            {
              ...CANDIDATE,
              duration: {
                selectedDays: 730,
                options: [],
                extensionRequired: false,
              },
              timeline,
            } as OutcomeCandidate,
          ],
        }}
        facts={FACTS}
      />,
    );
    const writeText = navigator.clipboard.writeText as ReturnType<typeof vi.fn>;
    writeText.mockClear();
    fireEvent.click(
      screen.getByRole("button", {
        name: language === "id" ? /salin ringkasan/i : "Copy summary",
      }),
    );
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
    return writeText.mock.calls[0]?.[0] as string;
  }

  const CASES: Array<[string, number, number, string, string]> = [
    [
      "range",
      7,
      10,
      "Typically 7–10 working days (indicative)",
      "Biasanya 7–10 hari kerja (perkiraan)",
    ],
    [
      "within one",
      0,
      1,
      "Typically within 1 working day (indicative)",
      "Biasanya dalam 1 hari kerja (perkiraan)",
    ],
    [
      "exact",
      5,
      5,
      "Typically 5 working days (indicative)",
      "Biasanya 5 hari kerja (perkiraan)",
    ],
  ];

  for (const [label, min, max, en, id] of CASES) {
    it(`appends the ${label} timing, with no dates (EN and ID)`, async () => {
      const w = { ...WINDOW, workingDaysMin: min, workingDaysMax: max };
      const summary = await summaryFor(w);
      expect(summary).toMatch(
        /TEST-1 — Test path: IDR\s1,000,000 · Government fees and Bali Zero service included\. · 2-year stay permit · /,
      );
      expect(summary).toContain(` · ${en}`);
      expect(summary).not.toMatch(/Oct|2026-10|today/);
      cleanup();
      const summaryId = await summaryFor(w, "id");
      expect(summaryId).toContain(` · ${id}`);
      expect(summaryId).not.toMatch(/Okt|2026-10|hari ini/);
    });
  }

  it("carries only the border sentence for visa-free entry", async () => {
    const summary = await summaryFor({
      ...WINDOW,
      workingDaysMin: 0,
      workingDaysMax: 0,
    });
    expect(summary).toContain(
      "Nothing to process in advance — entry is granted at the border.",
    );
    expect(summary).not.toMatch(/Typically|indicative|Oct/);
  });

  it("carries no timing line for an UNKNOWN / unavailable timeline", async () => {
    const summary = await summaryFor({ status: "UNAVAILABLE" });
    expect(summary).not.toMatch(/Typically|indicative|border|working day/i);
  });

  it("carries no timing line when an old backend sent no working days", async () => {
    const summary = await summaryFor({ ...WINDOW });
    expect(summary).not.toMatch(/Typically|indicative|working day/i);
  });
});

describe("OutcomeSheet — price heading and shared price basis (VN-investor-I-M04)", () => {
  function availablePrice(amount: number): OutcomePrice {
    return {
      status: "AVAILABLE",
      currency: "IDR",
      amount,
      allInclusive: true,
      quotedAtIso: "2026-07-23T00:00:00Z",
    };
  }

  function outcomeWithPrice(price: OutcomePrice): OutcomeViewModel {
    const base = outcomeFor("SUPPORTED_CANDIDATES");
    if (base.state !== "SUPPORTED_CANDIDATES") {
      throw new Error("test fixture state mismatch");
    }
    return { ...base, candidates: [{ ...CANDIDATE, price }] };
  }

  function renderPrice(language: Language, price: OutcomePrice) {
    return render(
      <OutcomeSheet
        language={language}
        outcome={outcomeWithPrice(price)}
        facts={FACTS}
      />,
    );
  }

  async function copySummary(
    language: Language,
    price: OutcomePrice,
  ): Promise<string> {
    renderPrice(language, price);
    const writeText = navigator.clipboard.writeText as ReturnType<typeof vi.fn>;
    writeText.mockClear();
    fireEvent.click(
      screen.getByRole("button", {
        name: language === "id" ? /salin ringkasan/i : "Copy summary",
      }),
    );
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
    return writeText.mock.calls[0]?.[0] as string;
  }

  it.each<Language>(["en", "id"])(
    "renders the sheet's zero price as %s Free/Gratis, with no IDR 0 and no all-inclusive note",
    (language) => {
      const { container } = renderPrice(language, availablePrice(0));
      const value = container.querySelector(".oracle-price__value");
      expect(value).toHaveTextContent(language === "id" ? "Gratis" : "Free");
      expect(value).not.toHaveTextContent(/IDR|Rp/);
      expect(
        screen.getByRole("heading", {
          name:
            language === "id" ? "Harga all-inclusive" : "All-inclusive price",
        }),
      ).toBeInTheDocument();
      expect(
        screen.queryByText(
          language === "id"
            ? "Sudah termasuk biaya pemerintah dan jasa Bali Zero."
            : "Government fees and Bali Zero service included.",
        ),
      ).not.toBeInTheDocument();
    },
  );

  it.each<Language>(["en", "id"])(
    "writes the share summary's zero price as %s Free/Gratis, never IDR 0 / Rp 0",
    async (language) => {
      const summary = await copySummary(language, availablePrice(0));
      expect(summary).toContain(
        language === "id"
          ? "TEST-1 — Jalur uji: Gratis"
          : "TEST-1 — Test path: Free",
      );
      expect(summary).not.toMatch(/IDR|Rp/);
      expect(summary).not.toMatch(/Government fees|biaya pemerintah/);
    },
  );

  it.each<Language>(["en", "id"])(
    "keeps the %s non-zero price heading and carries its all-inclusive basis into the share line",
    async (language) => {
      const { container } = renderPrice(language, availablePrice(1_000_000));
      expect(container.querySelector(".oracle-price__value")).toHaveTextContent(
        language === "id" ? /Rp.*1\.000\.000/ : /IDR.*1,000,000/,
      );
      const label =
        language === "id" ? "Harga all-inclusive" : "All-inclusive price";
      const basis =
        language === "id"
          ? "Sudah termasuk biaya pemerintah dan jasa Bali Zero."
          : "Government fees and Bali Zero service included.";
      expect(screen.getByRole("heading", { name: label })).toBeInTheDocument();
      expect(screen.getByText(basis)).toBeInTheDocument();
      cleanup();
      expect(await copySummary(language, availablePrice(1_000_000))).toContain(
        ` · ${basis}`,
      );
    },
  );

  it.each([
    [
      "CONTACT_REQUIRED",
      "Price on consultation",
      "Harga berdasarkan konsultasi",
    ],
    ["UNAVAILABLE", "Price unavailable", "Harga belum tersedia"],
  ] as const)(
    "%s renders no price heading and shares the localized message in EN and ID",
    async (status, en, id) => {
      const price: OutcomePrice = { status, message: text(en, id) };
      for (const language of ["en", "id"] as const) {
        renderPrice(language, price);
        expect(
          screen.queryByRole("heading", {
            name:
              language === "id" ? "Harga all-inclusive" : "All-inclusive price",
          }),
        ).not.toBeInTheDocument();
        expect(
          screen.getByText(language === "id" ? id : en),
        ).toBeInTheDocument();
        cleanup();
        expect(await copySummary(language, price)).toContain(
          `: ${language === "id" ? id : en}`,
        );
        cleanup();
      }
    },
  );
});

describe("OutcomeSheet — What this permit does not allow (PR-20)", () => {
  const E33_IDENTIFIERS = [
    "overstay",
    "work_inconsistent_with_permit",
    "sale_of_goods_or_services",
    "guarantee_value_below_commitment",
  ] as const;

  function outcomeWithProhibitions(
    productCode: string,
    identifiers: readonly string[] | undefined,
  ): OutcomeViewModel {
    const base = outcomeFor("SUPPORTED_CANDIDATES");
    if (base.state !== "SUPPORTED_CANDIDATES") {
      throw new Error("test fixture state mismatch");
    }
    return {
      ...base,
      candidates: [
        {
          ...CANDIDATE,
          code: productCode,
          prohibitedActivities: prohibitedActivitiesFor(
            productCode,
            identifiers,
          ),
        },
      ],
    };
  }

  it.each<Language>(["en", "id"])(
    "renders the prohibited activities heading and bullets for E33 in %s, including selling goods or services and dual-activity reporting, with no raw codes",
    (language) => {
      expect(translate("en", "outcome.prohibited_title")).toBe(
        "What this permit does not allow",
      );
      expect(translate("id", "outcome.prohibited_title")).toBe(
        "Yang tidak diperbolehkan dengan izin ini",
      );

      const { container } = render(
        <OutcomeSheet
          language={language}
          outcome={outcomeWithProhibitions("E33", E33_IDENTIFIERS)}
          facts={FACTS}
        />,
      );

      expect(
        screen.getByRole("heading", {
          name: translate(language, "outcome.prohibited_title"),
        }),
      ).toBeInTheDocument();

      const items = container.querySelectorAll(
        ".oracle-candidate__prohibited .oracle-reason-list > li",
      );
      expect(items).toHaveLength(4);
      expect(items[0]).toHaveTextContent(
        PROHIBITED_ACTIVITY_COPY.overstay[language],
      );
      expect(items[1]).toHaveTextContent(
        PROHIBITED_ACTIVITY_PRODUCT_COPY.E33.work_inconsistent_with_permit[
          language
        ],
      );
      expect(items[2]).toHaveTextContent(
        PROHIBITED_ACTIVITY_COPY.sale_of_goods_or_services[language],
      );
      expect(items[3]).toHaveTextContent(
        PROHIBITED_ACTIVITY_COPY.guarantee_value_below_commitment[language],
      );

      for (const rawId of E33_IDENTIFIERS) {
        expect(container.innerHTML).not.toContain(rawId);
      }
    },
  );

  it.each<Language>(["en", "id"])(
    "omits the prohibited activities section when prohibited_activities is absent, empty, or contains only prototype keys, and renders duplicate identifiers once in %s",
    (language) => {
      for (const identifiers of [
        undefined,
        [] as const,
        ["constructor", "toString"] as const,
      ]) {
        const { container, unmount } = render(
          <OutcomeSheet
            language={language}
            outcome={outcomeWithProhibitions("E33", identifiers)}
            facts={FACTS}
          />,
        );

        expect(
          screen.queryByRole("heading", {
            name: translate(language, "outcome.prohibited_title"),
          }),
        ).toBeNull();
        expect(
          container.querySelector(".oracle-candidate__prohibited"),
        ).toBeNull();
        unmount();
      }

      const { container } = render(
        <OutcomeSheet
          language={language}
          outcome={outcomeWithProhibitions("E33", [
            "overstay",
            "overstay",
            "constructor",
          ])}
          facts={FACTS}
        />,
      );
      const items = container.querySelectorAll(
        ".oracle-candidate__prohibited .oracle-reason-list > li",
      );
      expect(items).toHaveLength(1);
      expect(items[0]).toHaveTextContent(
        PROHIBITED_ACTIVITY_COPY.overstay[language],
      );
    },
  );
});

describe("OutcomeSheet — fixed-days stay-permit length, verified renewal, and longer-stay continuation (PR-7)", () => {
  function outcomeWithDuration(
    duration: OutcomeCandidate["duration"],
    amount = 14_000_000,
  ): OutcomeViewModel {
    const base = outcomeFor("SUPPORTED_CANDIDATES");
    if (base.state !== "SUPPORTED_CANDIDATES") {
      throw new Error("test fixture state mismatch");
    }
    return {
      ...base,
      candidates: [
        {
          ...CANDIDATE,
          code: "E33F",
          name: text("Retirement KITAS", "KITAS Pensiun"),
          price: {
            status: "AVAILABLE",
            currency: "IDR",
            amount,
            allInclusive: true,
            quotedAtIso: "2026-10-14T00:00:00Z",
          },
          ...(duration ? { duration } : {}),
        },
      ],
    };
  }

  it.each<Language>(["en", "id"])(
    "renders E33F 1-year permit length, verified renewal line, and longer-stay renewal note in %s and carries the length into the share summary",
    async (language) => {
      const outcome = outcomeWithDuration({
        selectedDays: 365,
        options: [],
        extensionRequired: false,
        renewal: text(
          "This permit is renewable 1 year at a time, up to 5 times.",
          "Izin tinggal ini dapat diperpanjang hingga 5 kali, masing-masing 1 tahun.",
        ),
        longerStay: text(
          "For a longer stay, you can request an extension. Immigration decides whether to approve it.",
          "Untuk tinggal lebih lama, Anda dapat mengajukan perpanjangan. Imigrasi menentukan apakah permohonan disetujui.",
        ),
      });
      const { container } = render(
        <OutcomeSheet
          language={language}
          outcome={outcome}
          facts={{ ...FACTS, stay_days: "400" }}
        />,
      );

      const expectedLength =
        language === "id" ? "Izin tinggal 1 tahun" : "1-year stay permit";
      const expectedRenewal =
        language === "id"
          ? "Izin tinggal ini dapat diperpanjang hingga 5 kali, masing-masing 1 tahun."
          : "This permit is renewable 1 year at a time, up to 5 times.";
      const expectedLongerStay =
        language === "id"
          ? "Untuk tinggal lebih lama, Anda dapat mengajukan perpanjangan. Imigrasi menentukan apakah permohonan disetujui."
          : "For a longer stay, you can request an extension. Immigration decides whether to approve it.";

      expect(
        container.querySelector(".oracle-price__duration"),
      ).toHaveTextContent(expectedLength);
      const renewalEl = screen.getByText(expectedRenewal);
      expect(renewalEl).toBeInTheDocument();
      expect(renewalEl).toHaveClass("oracle-question__hint");
      expect(renewalEl).not.toHaveClass("oracle-price__note");
      const priceNote = container.querySelector(".oracle-price__note");
      expect(priceNote).not.toBeNull();
      expect(
        priceNote!.compareDocumentPosition(renewalEl) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
      const longerStayEl = screen.getByText(expectedLongerStay);
      expect(longerStayEl).toBeInTheDocument();
      expect(longerStayEl).toHaveClass("oracle-question__hint");
      expect(container.textContent).not.toMatch(
        /not extendable|tidak dapat diperpanjang/i,
      );

      const writeText = navigator.clipboard.writeText as ReturnType<
        typeof vi.fn
      >;
      writeText.mockClear();
      fireEvent.click(
        screen.getByRole("button", {
          name: language === "id" ? /salin ringkasan/i : "Copy summary",
        }),
      );
      await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
      const summary = writeText.mock.calls[0]?.[0] as string;
      expect(summary).toContain(expectedLength);
    },
  );

  it.each<Language>(["en", "id"])(
    "renders E33 5-year permit length with no renewal sentence and advisor longer-stay note when stay exceeds 5 years in %s",
    (language) => {
      const outcome = outcomeWithDuration(
        {
          selectedDays: 1825,
          options: [],
          extensionRequired: false,
          longerStay: text(
            "Your plan exceeds the initial stay. Check your options before you travel.",
            "Rencana Anda melebihi masa tinggal awal. Periksa pilihan Anda sebelum bepergian.",
          ),
        },
        19_000_000,
      );
      const { container } = render(
        <OutcomeSheet
          language={language}
          outcome={outcome}
          facts={{ ...FACTS, stay_days: "2000" }}
        />,
      );

      expect(
        container.querySelector(".oracle-price__duration"),
      ).toHaveTextContent(
        language === "id" ? "Izin tinggal 5 tahun" : "5-year stay permit",
      );
      expect(container.textContent).not.toMatch(
        /renewable 1 year at a time|dapat diperpanjang hingga 5 kali|not extendable|tidak dapat diperpanjang/i,
      );
      expect(
        screen.getByText(
          language === "id"
            ? "Rencana Anda melebihi masa tinggal awal. Periksa pilihan Anda sebelum bepergian."
            : "Your plan exceeds the initial stay. Check your options before you travel.",
        ),
      ).toBeInTheDocument();
    },
  );
});

describe("OutcomeSheet · PR-10 E33F-only retirement deposit note and branch-switch affordance", () => {
  function makeRetirementResponse(codes: readonly string[]) {
    const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
    const firstDec = response.decision.candidates[0];
    const firstDisp = response.display.candidates[0];
    response.decision.candidates = codes.map((code, index) => ({
      ...firstDec,
      rank: index + 1,
      product_code: code,
      product_version_id: `${code.toLowerCase()}-version-id`,
    }));
    response.display.candidates = codes.map((code, index) => ({
      ...firstDisp,
      rank: index + 1,
      product_code: code,
      product_version_id: `${code.toLowerCase()}-version-id`,
    }));
    return response;
  }

  it("renders the E33F_E33E_DEPOSIT_NOTE sentence in EN and ID inside the E33F candidate card (never in .oracle-outcome__conditions) and wires the retirement_basis branch-switch affordance on E33F-only non-deposit bases", () => {
    const facts: OracleFacts = {
      category: "retirement",
      retirement_basis: "passive_income",
    };
    const outcome = buildEngineOutcome(makeRetirementResponse(["E33F"]), {
      facts,
    });

    for (const language of ["en", "id"] as const) {
      const onEditMissingInput = vi.fn();
      const { container } = render(
        <OutcomeSheet
          outcome={outcome}
          language={language}
          facts={facts}
          onEditMissingInput={onEditMissingInput}
        />,
      );
      expect(container.querySelector(".oracle-outcome__conditions")).toBeNull();

      const card = container.querySelector(".oracle-candidate-card");
      expect(card).not.toBeNull();
      const notesBox = (card as HTMLElement).querySelector(
        ".oracle-candidate-card__notes",
      );
      expect(notesBox).not.toBeNull();
      expect(card!.textContent).toContain(
        SUPPORT_REASON_COPY.E33F_E33E_DEPOSIT_NOTE[language],
      );
      expect(card!.textContent).toContain(
        translate(language, "q.retirement_basis.opt.bank_deposit"),
      );
      expect(card!.textContent).toContain(
        translate(language, "q.retirement_basis.opt.passive_income"),
      );

      const editButton = within(card as HTMLElement).getByRole("button");
      fireEvent.click(editButton);
      expect(onEditMissingInput).toHaveBeenCalledWith("retirement_basis");
      cleanup();
    }
  });

  it("attributes retirement_basis in demonstratedReviewCauses only when depositBasisDecisivelyNotChosen holds", () => {
    const nonDepositFactCases: OracleFacts[] = [
      { category: "retirement", retirement_basis: "passive_income" },
      { category: "retirement", retirement_basis: "family_sponsor" },
      { category: "retirement", retirement_basis: "property" },
      {
        category: "retirement",
        retirement_basis: "undecided",
        retirement_undecided_basis: "family_sponsor",
      },
    ];
    for (const nonDepositFacts of nonDepositFactCases) {
      expect(
        demonstratedReviewCauses(E33F_E33E_DEPOSIT_NOTE_CODE, nonDepositFacts),
      ).toEqual([
        {
          questionId: "retirement_basis",
          value: nonDepositFacts.retirement_basis,
        },
      ]);
    }
    const depositFactCases: OracleFacts[] = [
      { category: "retirement", retirement_basis: "bank_deposit" },
      {
        category: "retirement",
        retirement_basis: "undecided",
        retirement_undecided_basis: "deposit_or_income",
      },
    ];
    for (const depositFacts of depositFactCases) {
      expect(
        demonstratedReviewCauses(E33F_E33E_DEPOSIT_NOTE_CODE, depositFacts),
      ).toEqual([]);
    }
  });

  it("does not render the E33F_E33E_DEPOSIT_NOTE sentence when E33E+E33F are both supported, and renders it only on the E33F card when paired with a non-E33E sibling", () => {
    const facts: OracleFacts = {
      category: "retirement",
      retirement_basis: "passive_income",
    };
    const bothSupported = buildEngineOutcome(
      makeRetirementResponse(["E33E", "E33F"]),
      { facts },
    );

    for (const language of ["en", "id"] as const) {
      const { container } = render(
        <OutcomeSheet
          outcome={bothSupported}
          language={language}
          facts={facts}
        />,
      );
      expect(container.textContent).not.toContain(
        SUPPORT_REASON_COPY.E33F_E33E_DEPOSIT_NOTE[language],
      );
      expect(
        container.querySelector(".oracle-candidate-card__notes"),
      ).toBeNull();
      expect(container.querySelector(".oracle-outcome__conditions")).toBeNull();
      cleanup();
    }

    const withSibling = buildEngineOutcome(
      makeRetirementResponse(["E33F", "C1"]),
      { facts },
    );
    for (const language of ["en", "id"] as const) {
      const { container } = render(
        <OutcomeSheet
          outcome={withSibling}
          language={language}
          facts={facts}
        />,
      );
      const cards = container.querySelectorAll(".oracle-candidate-card");
      expect(cards).toHaveLength(2);
      expect(cards[0].textContent).toContain(
        SUPPORT_REASON_COPY.E33F_E33E_DEPOSIT_NOTE[language],
      );
      expect(
        cards[0].querySelector(".oracle-candidate-card__notes"),
      ).not.toBeNull();
      expect(cards[1].textContent).not.toContain(
        SUPPORT_REASON_COPY.E33F_E33E_DEPOSIT_NOTE[language],
      );
      expect(
        cards[1].querySelector(".oracle-candidate-card__notes"),
      ).toBeNull();
      expect(container.querySelector(".oracle-outcome__conditions")).toBeNull();
      cleanup();
    }
  });
});
