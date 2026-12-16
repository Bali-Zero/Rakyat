/**
 * About this case: the closed questions of the practice, one confirmed answer at a time,
 * in both looks. The test mocks `@/lib/api`, not the hook, and keeps the real ApiError.
 */
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";
import type {
  RequiredDocument,
  SituationAddRow,
  SituationQuestion,
} from "@/lib/types/required-documents";

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  patch: vi.fn(),
  delete: vi.fn(),
}));
const toastMock = vi.hoisted(() => ({
  base: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: apiMock };
});

vi.mock("sonner", () => ({
  toast: Object.assign(toastMock.base, {
    dismiss: vi.fn(),
    success: toastMock.success,
    error: toastMock.error,
  }),
}));

const hookOverride = vi.hoisted(() => ({
  withoutAnswer: false,
  questions: null as unknown[] | null,
  received: vi.fn(),
}));

vi.mock("@/lib/hooks/useRequiredDocuments", async (importOriginal) => {
  const original =
    await importOriginal<typeof import("@/lib/hooks/useRequiredDocuments")>();
  return {
    ...original,
    useRequiredDocuments: (
      options: Parameters<typeof original.useRequiredDocuments>[0],
    ) => {
      hookOverride.received(options);
      const hook = original.useRequiredDocuments(options);
      const shown = hookOverride.questions
        ? {
            ...hook,
            situationQuestions:
              hookOverride.questions as typeof hook.situationQuestions,
          }
        : hook;
      return hookOverride.withoutAnswer
        ? { ...shown, answerSituation: undefined }
        : shown;
    },
  };
});

import { RequiredDocumentsCard } from "./RequiredDocumentsCard";
import styles from "./RequiredDocumentsCard.module.css";

const SITUATION_URL = "/api/crm/practices/1324/situation";
const ANSWER_URL = (key: string) => `${SITUATION_URL}/${key}`;

it("passes the answer listener to the hook, including when absent", () => {
  const listener = vi.fn();
  const view = render(
    <RequiredDocumentsCard practiceId={1324} onSituationAnswered={listener} />,
  );
  expect(hookOverride.received.mock.lastCall?.[0].onSituationAnswered).toBe(
    listener,
  );
  view.rerender(<RequiredDocumentsCard practiceId={1324} />);
  expect(
    hookOverride.received.mock.lastCall?.[0].onSituationAnswered,
  ).toBeUndefined();
});

function row(label: string, also: string[] = []): SituationAddRow {
  return {
    document_type: label.toLowerCase().replace(/\s+/g, "_"),
    label,
    also_needs: also,
  };
}

function question(
  n: number,
  over: Partial<SituationQuestion> = {},
): SituationQuestion {
  return {
    key: `q_${n}`,
    question: `Question number ${n}?`,
    fact_of: "applicant",
    answers: [
      { value: "yes", label: `Yes ${n}` },
      { value: "no", label: `No ${n}` },
    ],
    value: null,
    source: null,
    adds: {
      yes: [row(`Paper ${n}A`), row(`Paper ${n}B`), row(`Paper ${n}C`)],
      no: [],
    },
    ...over,
  };
}

function slot(id = 5): RequiredDocument {
  return {
    id,
    practice_id: 1324,
    document_type: "passport",
    document_label: "Passport",
    description: "Valid passport copy",
    is_required: true,
    uploaded_by_client: false,
    uploaded_file_id: null,
    uploaded_at: null,
    client_notes: null,
    team_member_notes: null,
    status: "pending",
    created_at: "2026-11-28T09:30:00Z",
    updated_at: "2026-11-28T09:30:00Z",
  };
}

function serve(
  questions: SituationQuestion[],
  docs: RequiredDocument[] = [slot()],
  available = true,
) {
  apiMock.get.mockImplementation(async (url: string) => {
    if (url.endsWith("/required-documents")) return docs;
    if (url.endsWith("/card-documents"))
      return { available: true, documents: [] };
    if (url.endsWith("/situation")) return { available, questions };
    return [];
  });
}

const reads = (url: string) =>
  apiMock.get.mock.calls.filter(([u]) => u === url).length;

function refusal(status: number, code: string) {
  return new ApiError("refused", status, {
    detail: { code, message: code },
  });
}

function outcome(key: string, value: string, added = 0, gone: string[] = []) {
  return {
    key,
    value,
    added: Array.from({ length: added }, (_, i) => slot(20 + i)),
    no_longer_applies: gone.map((label) => ({
      document_type: label.toLowerCase().replace(/\s+/g, "_"),
      label,
    })),
  };
}

const LOOKS: [string, boolean][] = [
  ["cockpit", true],
  ["legacy", false],
];

describe.each(LOOKS)(
  "RequiredDocumentsCard case questions (%s look)",
  (_n, cockpit) => {
    const mount = ({
      strict = false,
      ...props
    }: { readOnly?: boolean; strict?: boolean } = {}) => {
      const card = (
        <RequiredDocumentsCard practiceId={1324} cockpit={cockpit} {...props} />
      );
      return render(strict ? <StrictMode>{card}</StrictMode> : card);
    };

    const radio = (block: HTMLElement, label: string) =>
      within(block).getByRole("radio", { name: label }) as HTMLInputElement;
    const confirmButton = (block: HTMLElement, n: number, answer?: string) =>
      within(block).getByRole("button", {
        name: answer
          ? `Confirm «${answer}» for: Question number ${n}?`
          : `Confirm for: Question number ${n}?`,
      }) as HTMLButtonElement;
    const toggle = (block: HTMLElement, open: boolean) => {
      (block as HTMLDetailsElement).open = open;
      fireEvent(block, new Event("toggle"));
    };

    const actEnv = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
    let actWas: boolean | undefined;
    beforeEach(() => {
      vi.clearAllMocks();
      hookOverride.withoutAnswer = false;
      hookOverride.questions = null;
      actWas = actEnv.IS_REACT_ACT_ENVIRONMENT;
    });
    afterEach(() => {
      cleanup();
      actEnv.IS_REACT_ACT_ENVIRONMENT = actWas;
    });

    it("shows no block on a read-only card", async () => {
      serve([question(1)]);
      mount({ readOnly: true });
      await screen.findByText("Passport");
      await waitFor(() => expect(reads(SITUATION_URL)).toBe(1));
      expect(screen.queryByTestId("case-questions")).toBeNull();
    });

    it("shows no block when the hook has no answerSituation", async () => {
      hookOverride.withoutAnswer = true;
      serve([question(1)]);
      mount();
      await screen.findByText("Passport");
      await waitFor(() => expect(reads(SITUATION_URL)).toBe(1));
      expect(screen.queryByTestId("case-questions")).toBeNull();
    });

    it("shows no block without a question, when the card is not available, or when the read failed", async () => {
      for (const setup of [
        () => serve([]),
        () => serve([question(1)], [slot()], false),
        () =>
          apiMock.get.mockImplementation(async (url: string) => {
            if (url.endsWith("/required-documents")) return [slot()];
            if (url.endsWith("/situation")) throw new Error("500");
            return [];
          }),
      ]) {
        apiMock.get.mockReset();
        setup();
        mount();
        await screen.findByText("Passport");
        await waitFor(() => expect(reads(SITUATION_URL)).toBe(1));
        expect(screen.queryByTestId("case-questions")).toBeNull();
        cleanup();
      }
    });

    it("still shows the block on a practice with no slot", async () => {
      serve([question(1)], []);
      mount();
      const block = await screen.findByTestId("case-questions");
      expect(
        screen.getByText(
          cockpit ? "No documents asked yet." : "No required documents set",
        ),
      ).toBeTruthy();
      expect(within(block).getByText("Question number 1?")).toBeTruthy();
    });

    it("puts the block above the list of slots", async () => {
      serve([question(1)]);
      mount();
      const block = await screen.findByTestId("case-questions");
      const passport = await screen.findByText("Passport");
      expect(
        block.compareDocumentPosition(passport) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    });

    it("shows the summary, the note, the radios, no tag and a disabled button when nothing is answered", async () => {
      serve([question(1)]);
      mount();
      const block = await screen.findByTestId("case-questions");
      expect(
        within(block).getByText("About this case · 0 of 1 answered"),
      ).toBeTruthy();
      expect(
        within(block).getByText(
          "Answer what you know: each answer adds the documents it calls for. Nothing is removed.",
        ),
      ).toBeTruthy();
      const group = within(block).getByRole("group", {
        name: "Question number 1?",
      });
      expect(group.tagName).toBe("FIELDSET");
      expect(within(group).getAllByRole("radio")).toHaveLength(2);
      expect(radio(block, "Yes 1").checked).toBe(false);
      expect(radio(block, "No 1").checked).toBe(false);
      expect(within(block).queryByTestId("case-tag")).toBeNull();
      expect(confirmButton(block, 1).disabled).toBe(true);
      expect(within(block).getByTestId("case-adds").textContent).toBe("");
    });

    it("says what the selected answer adds, and enables the button", async () => {
      serve([question(1)]);
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      expect(within(block).getByTestId("case-adds").textContent).toBe(
        "Adds 3 documents: Paper 1A, Paper 1B, Paper 1C",
      );
      const button = confirmButton(block, 1, "Yes 1");
      expect(button.disabled).toBe(false);
      expect(button.getAttribute("aria-disabled")).toBeNull();
      expect(
        within(block).getByTestId("case-adds").getAttribute("aria-live"),
      ).toBe("polite");
    });

    it("words a single document in the singular", async () => {
      serve([question(1, { adds: { yes: [row("Only paper")], no: [] } })]);
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      expect(within(block).getByTestId("case-adds").textContent).toBe(
        "Adds 1 document: Only paper",
      );
    });

    it("counts only the rows that wait for nothing, and names the question the others wait for", async () => {
      serve([
        question(1, {
          adds: {
            yes: [
              row("Paper 1A"),
              row("Cheque book", ["q_2"]),
              row("Paper 1B"),
            ],
            no: [],
          },
        }),
        question(2),
      ]);
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      const adds = within(block).getAllByTestId("case-adds")[0];
      expect(
        within(adds).getByText("Adds 2 documents: Paper 1A, Paper 1B"),
      ).toBeTruthy();
      expect(
        within(adds).getByText(
          "Cheque book: once «Question number 2?» is answered too",
        ),
      ).toBeTruthy();
    });

    it("leaves out a row that waits for a question the read does not carry", async () => {
      serve([
        question(1, {
          adds: { yes: [row("Cheque book", ["q_missing"])], no: [] },
        }),
      ]);
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      expect(within(block).getByTestId("case-adds").textContent).toBe(
        "Adds nothing to this practice.",
      );
    });

    it("says an answer with no row adds nothing", async () => {
      serve([question(1)]);
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "No 1"));
      expect(within(block).getByTestId("case-adds").textContent).toBe(
        "Adds nothing to this practice.",
      );
      expect(confirmButton(block, 1, "No 1").disabled).toBe(false);
    });

    it("selects a confirmed answer, tags it Confirmed and has nothing more to confirm", async () => {
      serve([question(1, { value: "no", source: "confirmed" })]);
      mount();
      const block = await screen.findByTestId("case-questions");
      expect(radio(block, "No 1").checked).toBe(true);
      expect(within(block).getByText("Confirmed")).toBeTruthy();
      expect(within(block).queryByText("From the file: confirm it")).toBeNull();
      expect(within(block).getByTestId("case-adds").textContent).toBe(
        "Confirmed. Nothing more to add for this answer.",
      );
      const button = confirmButton(block, 1, "No 1");
      expect(button.getAttribute("aria-disabled")).toBe("true");
      fireEvent.click(button);
      expect(apiMock.put).not.toHaveBeenCalled();
    });

    it("lets a confirmed answer be confirmed again when it would still add a row", async () => {
      serve([
        question(1, {
          value: "yes",
          source: "confirmed",
          adds: { yes: [row("Removed by hand")], no: [] },
        }),
      ]);
      mount();
      const block = await screen.findByTestId("case-questions");
      expect(within(block).getByText("Confirmed")).toBeTruthy();
      expect(within(block).getByTestId("case-adds").textContent).toBe(
        "Adds 1 document: Removed by hand",
      );
      const button = confirmButton(block, 1, "Yes 1");
      expect(button.getAttribute("aria-disabled")).toBeNull();
      expect(button.disabled).toBe(false);
    });

    it("selects a proposed answer with its own tag, counts it as not confirmed and enables the button", async () => {
      serve([question(1, { value: "yes", source: "proposed" })]);
      mount();
      const block = await screen.findByTestId("case-questions");
      expect(radio(block, "Yes 1").checked).toBe(true);
      expect(within(block).getByText("From the file: confirm it")).toBeTruthy();
      expect(within(block).queryByText("Confirmed")).toBeNull();
      expect(
        within(block).getByText("About this case · 0 of 1 answered"),
      ).toBeTruthy();
      const button = confirmButton(block, 1, "Yes 1");
      expect(button.disabled).toBe(false);
      expect(button.getAttribute("aria-disabled")).toBeNull();
    });

    it("renders three questions in the order of the read, each with its own radio group", async () => {
      serve([question(3), question(1), question(2)]);
      mount();
      const block = await screen.findByTestId("case-questions");
      const legends = within(block)
        .getAllByTestId("case-question")
        .map((q) => q.querySelector("legend")?.textContent);
      expect(legends).toEqual([
        "Question number 3?",
        "Question number 1?",
        "Question number 2?",
      ]);
      const names = within(block)
        .getAllByRole("radio")
        .map((r) => (r as HTMLInputElement).name);
      expect(new Set(names).size).toBe(3);
      expect(names.every((name) => name.includes("1324"))).toBe(true);
    });

    it("confirms: sends the answer, says how many documents were added and reads again", async () => {
      serve([question(1)]);
      let release: (value: unknown) => void = () => {};
      apiMock.put.mockReturnValue(
        new Promise((resolve) => {
          release = resolve;
        }),
      );
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      fireEvent.click(confirmButton(block, 1, "Yes 1"));
      expect(apiMock.put).toHaveBeenCalledTimes(1);
      expect(apiMock.put).toHaveBeenCalledWith(ANSWER_URL("q_1"), {
        value: "yes",
      });
      const before = reads(SITUATION_URL);
      serve([
        question(1, {
          value: "yes",
          source: "confirmed",
          adds: { yes: [], no: [] },
        }),
      ]);
      release(outcome("q_1", "yes", 3));
      await waitFor(() =>
        expect(toastMock.success).toHaveBeenCalledWith("3 documents added."),
      );
      await waitFor(() => expect(reads(SITUATION_URL)).toBe(before + 1));
      await waitFor(() =>
        expect(within(block).getByText("Confirmed")).toBeTruthy(),
      );
      expect(
        within(block).getByText("About this case · 1 of 1 answered"),
      ).toBeTruthy();
    });

    it("says one document in the singular and says nothing was added when nothing was", async () => {
      serve([question(1), question(2)]);
      apiMock.put
        .mockResolvedValueOnce(outcome("q_1", "yes", 1))
        .mockResolvedValueOnce(outcome("q_2", "no", 0));
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      fireEvent.click(confirmButton(block, 1, "Yes 1"));
      await waitFor(() =>
        expect(toastMock.success).toHaveBeenCalledWith("1 document added."),
      );
      await waitFor(() => expect(confirmButton(block, 2).disabled).toBe(true));
      fireEvent.click(radio(block, "No 2"));
      fireEvent.click(confirmButton(block, 2, "No 2"));
      await waitFor(() =>
        expect(toastMock.success).toHaveBeenCalledWith(
          "Answer saved. Nothing to add.",
        ),
      );
    });

    it("lists what no longer applies under the question, deletes nothing, and keeps the notice until the next successful answer", async () => {
      serve([question(1), question(2)]);
      apiMock.put
        .mockResolvedValueOnce(
          outcome("q_1", "no", 0, ["Old form", "Old letter"]),
        )
        .mockResolvedValueOnce(outcome("q_2", "no", 0));
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "No 1"));
      fireEvent.click(confirmButton(block, 1, "No 1"));
      const notice = await within(block).findByRole("status");
      expect(notice.textContent).toBe(
        "With this answer these are no longer needed: Old form, Old letter. They are still on the practice: remove them below if you agree.",
      );
      expect(apiMock.delete).not.toHaveBeenCalled();
      expect(toastMock.base).not.toHaveBeenCalled();
      expect(
        within(block).getAllByTestId("case-question")[0].contains(notice),
      ).toBe(true);
      fireEvent.click(radio(block, "No 2"));
      fireEvent.click(confirmButton(block, 2, "No 2"));
      await waitFor(() => expect(toastMock.success).toHaveBeenCalledTimes(2));
      await waitFor(() =>
        expect(within(block).queryByRole("status")).toBeNull(),
      );
      expect(apiMock.delete).not.toHaveBeenCalled();
    });

    it("drops the notice when the practice changes", async () => {
      serve([question(1)]);
      apiMock.put.mockResolvedValue(outcome("q_1", "no", 0, ["Old form"]));
      const view = mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "No 1"));
      fireEvent.click(confirmButton(block, 1, "No 1"));
      await within(block).findByRole("status");
      view.rerender(
        <RequiredDocumentsCard practiceId={1325} cockpit={cockpit} />,
      );
      await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
    });

    const REFUSALS: [string, () => unknown, string, boolean][] = [
      [
        "practice_closed",
        () => refusal(409, "practice_closed"),
        "This practice is closed: no answer can be recorded.",
        true,
      ],
      [
        "no_card",
        () => refusal(409, "no_card"),
        "The card of this service changed. The questions are being refreshed.",
        true,
      ],
      [
        "not_a_question",
        () => refusal(409, "not_a_question"),
        "The card of this service changed. The questions are being refreshed.",
        true,
      ],
      [
        "invalid_answer",
        () => refusal(422, "invalid_answer"),
        "The card of this service changed. The questions are being refreshed.",
        true,
      ],
      [
        "a 403",
        () => new ApiError("forbidden", 403, { detail: "no" }),
        "You cannot answer for this practice.",
        false,
      ],
      [
        "a 404",
        () => new ApiError("missing", 404, { detail: "no" }),
        "This practice is no longer available.",
        false,
      ],
      [
        "a 500",
        () => new ApiError("boom", 500, { detail: "boom" }),
        "The answer was not saved. Try again.",
        false,
      ],
      [
        "the framework's own 422",
        () => new ApiError("invalid", 422, { detail: [{ msg: "x" }] }),
        "The answer was not saved. Try again.",
        false,
      ],
      [
        "a network failure",
        () => new Error("offline"),
        "The answer was not saved. Try again.",
        false,
      ],
    ];

    it.each(REFUSALS)(
      "words %s, keeps the selected radio, and reads again only when the questions moved",
      async (_name, failure, message, rereads) => {
        serve([question(1)]);
        apiMock.put.mockRejectedValue(failure());
        mount();
        const block = await screen.findByTestId("case-questions");
        await waitFor(() => expect(reads(SITUATION_URL)).toBe(1));
        fireEvent.click(radio(block, "Yes 1"));
        fireEvent.click(confirmButton(block, 1, "Yes 1"));
        await waitFor(() =>
          expect(toastMock.error).toHaveBeenCalledWith(message),
        );
        expect(toastMock.success).not.toHaveBeenCalled();
        await waitFor(() => expect(reads(SITUATION_URL)).toBe(rereads ? 2 : 1));
        await waitFor(() =>
          expect(confirmButton(block, 1, "Yes 1").disabled).toBe(false),
        );
        expect(radio(block, "Yes 1").checked).toBe(true);
        expect(toastMock.error).toHaveBeenCalledTimes(1);
        await new Promise((resolve) => setTimeout(resolve, 20));
        expect(reads(SITUATION_URL)).toBe(rereads ? 2 : 1);
      },
    );

    it("keeps the pick of a question the consultant changed while the block was read again", async () => {
      serve([question(1, { value: "no", source: "proposed" })]);
      apiMock.put.mockRejectedValue(refusal(409, "not_a_question"));
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      fireEvent.click(confirmButton(block, 1, "Yes 1"));
      await waitFor(() => expect(reads(SITUATION_URL)).toBe(2));
      await waitFor(() =>
        expect(confirmButton(block, 1, "Yes 1").disabled).toBe(false),
      );
      expect(radio(block, "Yes 1").checked).toBe(true);
      expect(radio(block, "No 1").checked).toBe(false);
    });

    it("does nothing on a second click while one answer is in flight, and disables every control", async () => {
      serve([question(1), question(2)]);
      let release: (value: unknown) => void = () => {};
      apiMock.put.mockReturnValue(
        new Promise((resolve) => {
          release = resolve;
        }),
      );
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      fireEvent.click(radio(block, "Yes 2"));
      const first = confirmButton(block, 1, "Yes 1");
      const second = confirmButton(block, 2, "Yes 2");
      act(() => {
        fireEvent.click(first);
        fireEvent.click(first);
        fireEvent.click(second);
      });
      expect(apiMock.put).toHaveBeenCalledTimes(1);
      await waitFor(() => expect(first.textContent).toBe("Saving…"));
      expect(first.getAttribute("aria-busy")).toBe("true");
      expect(second.textContent).toBe("Confirm");
      expect(second.getAttribute("aria-busy")).toBeNull();
      expect(first.disabled).toBe(true);
      expect(second.disabled).toBe(true);
      for (const input of within(block).getAllByRole("radio"))
        expect((input as HTMLInputElement).disabled).toBe(true);
      fireEvent.click(first);
      fireEvent.click(second);
      expect(apiMock.put).toHaveBeenCalledTimes(1);
      serve([question(1, { value: "yes", source: "confirmed" }), question(2)]);
      release(outcome("q_1", "yes", 3));
      await waitFor(() => expect(toastMock.success).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(first.textContent).toBe("Confirm"));
      expect(first.disabled).toBe(false);
      for (const input of within(block).getAllByRole("radio"))
        expect((input as HTMLInputElement).disabled).toBe(false);
    });

    it("leaves the focus on the question's button after the confirm", async () => {
      serve([question(1)]);
      apiMock.put.mockImplementation(async () => {
        // a browser drops the focus of a control that is disabled while it saves
        (document.activeElement as HTMLElement | null)?.blur();
        return outcome("q_1", "no", 0);
      });
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "No 1"));
      const button = confirmButton(block, 1, "No 1");
      button.focus();
      expect(document.activeElement).toBe(button);
      serve([question(1, { value: "no", source: "confirmed" })]);
      fireEvent.click(button);
      await waitFor(() => expect(toastMock.success).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(button.textContent).toBe("Confirm"));
      await waitFor(() =>
        expect(within(block).getByText("Confirmed")).toBeTruthy(),
      );
      expect(button.disabled).toBe(false);
      expect(document.activeElement).toBe(button);
    });

    it("confirms an answer as usual when React mounts the block twice (StrictMode)", async () => {
      serve([question(1)]);
      apiMock.put.mockImplementation(async () => {
        // a browser drops the focus of a control that is disabled while it saves
        (document.activeElement as HTMLElement | null)?.blur();
        return outcome("q_1", "yes", 3, ["Old form", "Old letter"]);
      });
      mount({ strict: true });
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      const button = confirmButton(block, 1, "Yes 1");
      button.focus();
      serve([
        question(1, {
          value: "yes",
          source: "confirmed",
          adds: { yes: [], no: [] },
        }),
      ]);
      fireEvent.click(button);
      await waitFor(() =>
        expect(toastMock.success).toHaveBeenCalledWith("3 documents added."),
      );
      expect((await within(block).findByRole("status")).textContent).toBe(
        "With this answer these are no longer needed: Old form, Old letter. They are still on the practice: remove them below if you agree.",
      );
      await waitFor(() =>
        expect(within(block).getByText("Confirmed")).toBeTruthy(),
      );
      await waitFor(() => expect(button.textContent).toBe("Confirm"));
      expect(button.disabled).toBe(false);
      expect(document.activeElement).toBe(button);
    });

    it("does not take the focus from where the consultant put it", async () => {
      serve([question(1)]);
      let release: (value: unknown) => void = () => {};
      apiMock.put.mockReturnValue(
        new Promise((resolve) => {
          release = resolve;
        }),
      );
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "No 1"));
      const button = confirmButton(block, 1, "No 1");
      button.focus();
      fireEvent.click(button);
      const elsewhere = screen.getByRole("button", {
        name: cockpit ? "+ Add a document" : /^add$/i,
      });
      elsewhere.focus();
      serve([question(1, { value: "no", source: "confirmed" })]);
      release(outcome("q_1", "no", 0));
      await waitFor(() => expect(toastMock.success).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(button.disabled).toBe(false));
      expect(document.activeElement).toBe(elsewhere);
    });

    it("shows what the server holds once an answer is confirmed, not the old pick", async () => {
      serve([question(1), question(2)]);
      apiMock.put
        .mockResolvedValueOnce(outcome("q_1", "no", 0))
        .mockRejectedValueOnce(refusal(409, "not_a_question"));
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "No 1"));
      serve([question(1, { value: "no", source: "confirmed" }), question(2)]);
      fireEvent.click(confirmButton(block, 1, "No 1"));
      await waitFor(() => expect(toastMock.success).toHaveBeenCalledTimes(1));
      await waitFor(() =>
        expect(within(block).getByText("Confirmed")).toBeTruthy(),
      );
      // another consultant changed the stored answer; a refusal on question 2 reads again
      serve([question(1, { value: "yes", source: "confirmed" }), question(2)]);
      fireEvent.click(radio(block, "Yes 2"));
      fireEvent.click(confirmButton(block, 2, "Yes 2"));
      await waitFor(() => expect(toastMock.error).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(radio(block, "Yes 1").checked).toBe(true));
      expect(radio(block, "No 1").checked).toBe(false);
      const tags = within(block).getAllByTestId("case-tag");
      expect(tags).toHaveLength(1);
      expect(tags[0].textContent).toBe("Confirmed");
      expect(
        within(radio(block, "Yes 1").closest("div") as HTMLElement).getByTestId(
          "case-tag",
        ),
      ).toBeTruthy();
    });

    it("counts a pick or a stored value that is not an answer as nothing selected", async () => {
      serve([question(1)]);
      apiMock.put.mockRejectedValue(refusal(422, "invalid_answer"));
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      fireEvent.click(confirmButton(block, 1, "Yes 1"));
      // the card changed: "yes" is no longer an answer of the question
      serve([
        question(1, {
          answers: [
            { value: "maybe", label: "Maybe 1" },
            { value: "no", label: "No 1" },
          ],
          adds: { maybe: [], no: [] },
        }),
      ]);
      await waitFor(() => expect(toastMock.error).toHaveBeenCalledTimes(1));
      await waitFor(() =>
        expect(
          within(block).getByRole("radio", { name: "Maybe 1" }),
        ).toBeTruthy(),
      );
      for (const input of within(block).getAllByRole("radio"))
        expect((input as HTMLInputElement).checked).toBe(false);
      expect(within(block).getByTestId("case-adds").textContent).toBe("");
      expect(confirmButton(block, 1).disabled).toBe(true);
    });

    it("counts a stored value that is not an answer as nothing selected", async () => {
      serve([question(1, { value: "gone", source: "proposed" })]);
      mount();
      const block = await screen.findByTestId("case-questions");
      for (const input of within(block).getAllByRole("radio"))
        expect((input as HTMLInputElement).checked).toBe(false);
      expect(confirmButton(block, 1).disabled).toBe(true);
    });

    it("leaves out a row that waits for a question already confirmed, and keeps one that waits for a proposed or unanswered one", async () => {
      const waiting = {
        yes: [row("Cheque book", ["q_2"])],
        no: [],
      };
      serve([
        question(1, { adds: waiting }),
        question(2, { value: "no", source: "confirmed" }),
      ]);
      mount();
      let block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      expect(within(block).getAllByTestId("case-adds")[0].textContent).toBe(
        "Adds nothing to this practice.",
      );
      cleanup();
      serve([
        question(1, { adds: waiting }),
        question(2, { value: "no", source: "proposed" }),
      ]);
      mount();
      block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      expect(
        within(block).getByText(
          "Cheque book: once «Question number 2?» is answered too",
        ),
      ).toBeTruthy();
      cleanup();
      serve([question(1, { adds: waiting }), question(2)]);
      mount();
      block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      expect(
        within(block).getByText(
          "Cheque book: once «Question number 2?» is answered too",
        ),
      ).toBeTruthy();
    });

    it("words a row that waits for two questions", async () => {
      serve([
        question(1, {
          adds: { yes: [row("Cheque book", ["q_2", "q_3"])], no: [] },
        }),
        question(2),
        question(3),
      ]);
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      expect(
        within(block).getByText(
          "Cheque book: once «Question number 2?» and «Question number 3?» are answered too",
        ),
      ).toBeTruthy();
    });

    it("keeps the block, its open state, the picks and the notice through a read with no question", async () => {
      serve([question(1), question(2)]);
      apiMock.put.mockResolvedValue(outcome("q_2", "no", 0, ["Old form"]));
      const view = mount();
      let block = (await screen.findByTestId(
        "case-questions",
      )) as HTMLDetailsElement;
      expect(block.open).toBe(true);
      fireEvent.click(radio(block, "Yes 1"));
      fireEvent.click(radio(block, "No 2"));
      serve([question(1), question(2, { value: "no", source: "confirmed" })]);
      fireEvent.click(confirmButton(block, 2, "No 2"));
      await within(block).findByRole("status");
      toggle(block, false);
      const rerender = () =>
        view.rerender(
          <RequiredDocumentsCard practiceId={1324} cockpit={cockpit} />,
        );
      hookOverride.questions = [];
      rerender();
      expect(screen.queryByTestId("case-questions")).toBeNull();
      hookOverride.questions = null;
      rerender();
      block = (await screen.findByTestId(
        "case-questions",
      )) as HTMLDetailsElement;
      expect(block.open).toBe(false);
      expect(radio(block, "Yes 1").checked).toBe(true);
      expect(within(block).getByRole("status")).toBeTruthy();
    });

    it("decides open once, on the first render that has questions", async () => {
      serve([]);
      hookOverride.questions = [];
      const view = mount();
      await screen.findByText("Passport");
      expect(screen.queryByTestId("case-questions")).toBeNull();
      hookOverride.questions = [question(1)];
      view.rerender(
        <RequiredDocumentsCard practiceId={1324} cockpit={cockpit} />,
      );
      const block = (await screen.findByTestId(
        "case-questions",
      )) as HTMLDetailsElement;
      expect(block.open).toBe(true);
    });

    it("describes the radio of the stored answer by its tag, and no other", async () => {
      serve([question(1, { value: "no", source: "confirmed" })]);
      mount();
      const block = await screen.findByTestId("case-questions");
      const stored = radio(block, "No 1");
      const id = stored.getAttribute("aria-describedby");
      expect(id).toBeTruthy();
      expect(document.getElementById(id as string)?.textContent).toBe(
        "Confirmed",
      );
      expect(radio(block, "Yes 1").getAttribute("aria-describedby")).toBeNull();
    });

    it("describes a proposed answer by its own tag", async () => {
      serve([question(1, { value: "yes", source: "proposed" })]);
      mount();
      const block = await screen.findByTestId("case-questions");
      const id = radio(block, "Yes 1").getAttribute("aria-describedby");
      expect(document.getElementById(id as string)?.textContent).toBe(
        "From the file: confirm it",
      );
    });

    it("goes by keyboard through the summary, each radio group and its Confirm", async () => {
      serve([
        question(1, { value: "yes", source: "proposed" }),
        question(2, { value: "no", source: "proposed" }),
      ]);
      mount();
      const block = await screen.findByTestId("case-questions");
      const user = userEvent.setup();
      const seen: Element[] = [];
      for (let i = 0; i < 12; i += 1) {
        await user.tab();
        const active = document.activeElement;
        if (active && block.contains(active)) seen.push(active);
        else if (seen.length > 0) break;
      }
      expect(
        seen.map((el) =>
          el.tagName === "SUMMARY"
            ? "summary"
            : (el.getAttribute("aria-label") ?? (el as HTMLInputElement).value),
        ),
      ).toEqual([
        "summary",
        "yes",
        "Confirm «Yes 1» for: Question number 1?",
        "no",
        "Confirm «No 2» for: Question number 2?",
      ]);
    });

    // What these two tests cannot observe: React does not report a state update on an
    // unmounted component, so "no setter ran after the unmount" is asserted only through
    // what a user would see (no toast, no refresh, no fetch, no console warning).
    it("shows no toast and warns nothing for an answer that resolves after the block is gone", async () => {
      const warn = vi.spyOn(console, "error").mockImplementation(() => {});
      try {
        serve([question(1)]);
        let release: (value: unknown) => void = () => {};
        apiMock.put.mockReturnValue(
          new Promise((resolve) => {
            release = resolve;
          }),
        );
        const view = mount();
        const block = await screen.findByTestId("case-questions");
        fireEvent.click(radio(block, "Yes 1"));
        fireEvent.click(confirmButton(block, 1, "Yes 1"));
        expect(apiMock.put).toHaveBeenCalledTimes(1);
        view.unmount();
        await act(async () => {
          release(outcome("q_1", "yes", 3, ["Old form"]));
          await new Promise((resolve) => setTimeout(resolve, 20));
        });
        expect(toastMock.success).not.toHaveBeenCalled();
        expect(toastMock.error).not.toHaveBeenCalled();
        expect(warn).not.toHaveBeenCalled();
      } finally {
        warn.mockRestore();
      }
    });

    it("does not read again for a refusal that arrives after the block is gone", async () => {
      const warn = vi.spyOn(console, "error").mockImplementation(() => {});
      try {
        serve([question(1)]);
        let fail: (reason: unknown) => void = () => {};
        apiMock.put.mockReturnValue(
          new Promise((_resolve, reject) => {
            fail = reject;
          }),
        );
        const view = mount();
        const block = await screen.findByTestId("case-questions");
        await waitFor(() => expect(reads(SITUATION_URL)).toBe(1));
        fireEvent.click(radio(block, "Yes 1"));
        fireEvent.click(confirmButton(block, 1, "Yes 1"));
        view.unmount();
        const before = apiMock.get.mock.calls.length;
        await act(async () => {
          fail(refusal(409, "not_a_question"));
          await new Promise((resolve) => setTimeout(resolve, 20));
        });
        expect(apiMock.get.mock.calls.length).toBe(before);
        expect(toastMock.error).not.toHaveBeenCalled();
        expect(warn).not.toHaveBeenCalled();
      } finally {
        warn.mockRestore();
      }
    });

    it("keeps the tag on the stored radio while another is picked, and gives the pick none", async () => {
      serve([question(1, { value: "no", source: "confirmed" })]);
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "Yes 1"));
      expect(radio(block, "Yes 1").checked).toBe(true);
      const rowOf = (label: string) =>
        radio(block, label).closest("div") as HTMLElement;
      expect(within(rowOf("No 1")).getByTestId("case-tag").textContent).toBe(
        "Confirmed",
      );
      expect(within(rowOf("Yes 1")).queryByTestId("case-tag")).toBeNull();
      expect(radio(block, "Yes 1").getAttribute("aria-describedby")).toBeNull();
      expect(within(block).getAllByTestId("case-tag")).toHaveLength(1);
    });

    it("counts confirmed answers in the summary and ignores picks", async () => {
      serve([
        question(1, { value: "yes", source: "confirmed" }),
        question(2),
        question(3),
      ]);
      mount();
      const block = await screen.findByTestId("case-questions");
      expect(
        within(block).getByText("About this case · 1 of 3 answered"),
      ).toBeTruthy();
      fireEvent.click(radio(block, "Yes 2"));
      fireEvent.click(radio(block, "No 3"));
      fireEvent.click(radio(block, "No 1"));
      expect(
        within(block).getByText("About this case · 1 of 3 answered"),
      ).toBeTruthy();
    });

    it("does not make the Confirm of an unconfirmed pick that adds nothing inert", async () => {
      serve([question(1)]);
      apiMock.put.mockResolvedValue(outcome("q_1", "no", 0));
      mount();
      const block = await screen.findByTestId("case-questions");
      fireEvent.click(radio(block, "No 1"));
      expect(within(block).getByTestId("case-adds").textContent).toBe(
        "Adds nothing to this practice.",
      );
      const button = confirmButton(block, 1, "No 1");
      expect(button.getAttribute("aria-disabled")).toBeNull();
      expect(button.className).not.toContain(styles.caseInert);
      expect(button.className).not.toMatch(/(^|\s)pointer-events-none/);
      fireEvent.click(button);
      expect(apiMock.put).toHaveBeenCalledTimes(1);
      expect(apiMock.put).toHaveBeenCalledWith(ANSWER_URL("q_1"), {
        value: "no",
      });
    });

    it("makes the Confirm of an answer with nothing left to add look inert", async () => {
      serve([
        question(1, { value: "no", source: "confirmed" }),
        question(2, { value: "yes", source: "confirmed" }),
      ]);
      mount();
      const block = await screen.findByTestId("case-questions");
      const inert = confirmButton(block, 1, "No 1");
      expect(inert.getAttribute("aria-disabled")).toBe("true");
      expect(inert.className).toContain(
        cockpit ? styles.caseInert : "cursor-default",
      );
      const live = confirmButton(block, 2, "Yes 2");
      expect(live.getAttribute("aria-disabled")).toBeNull();
      expect(live.className).not.toContain(styles.caseInert);
      expect(live.className).not.toContain("cursor-default");
      expect(live.className).not.toMatch(/(^|\s)pointer-events-none/);
      if (cockpit) {
        const css = readFileSync(
          "src/app/(workspace)/process/[id]/RequiredDocumentsCard.module.css",
          "utf8",
        );
        const rule = /\.caseInert\s*\{([^}]*)\}/.exec(css)?.[1] ?? "";
        expect(rule).toMatch(/opacity:\s*0\.5\s*;/);
        expect(rule).toMatch(/pointer-events:\s*none/);
        expect(css).not.toMatch(/\.caseInert:hover/);
      } else {
        expect(inert.className).toMatch(/(^|\s)opacity-50/);
        expect(inert.className).toMatch(/(^|\s)pointer-events-none/);
      }
    });

    it("counts the confirmed answers; opens with one unconfirmed and closes with none", async () => {
      serve([
        question(1, { value: "yes", source: "confirmed" }),
        question(2, { value: "no", source: "proposed" }),
        question(3),
      ]);
      mount();
      let block = (await screen.findByTestId(
        "case-questions",
      )) as HTMLDetailsElement;
      expect(
        within(block).getByText("About this case · 1 of 3 answered"),
      ).toBeTruthy();
      expect(block.open).toBe(true);
      cleanup();
      serve([
        question(1, { value: "yes", source: "confirmed" }),
        question(2, { value: "no", source: "confirmed" }),
      ]);
      mount();
      block = (await screen.findByTestId(
        "case-questions",
      )) as HTMLDetailsElement;
      expect(
        within(block).getByText("About this case · 2 of 2 answered"),
      ).toBeTruthy();
      expect(block.open).toBe(false);
    });

    it("does not close under the consultant when the last answer is confirmed", async () => {
      serve([
        question(1, { value: "yes", source: "confirmed" }),
        question(2, { value: "no", source: "proposed" }),
      ]);
      apiMock.put.mockResolvedValue(outcome("q_2", "no", 0));
      mount();
      const block = (await screen.findByTestId(
        "case-questions",
      )) as HTMLDetailsElement;
      expect(block.open).toBe(true);
      serve([
        question(1, { value: "yes", source: "confirmed" }),
        question(2, { value: "no", source: "confirmed" }),
      ]);
      fireEvent.click(confirmButton(block, 2, "No 2"));
      await waitFor(() =>
        expect(
          within(block).getByText("About this case · 2 of 2 answered"),
        ).toBeTruthy(),
      );
      expect(block.open).toBe(true);
    });

    it("keeps closed what the consultant closed, after an answer", async () => {
      serve([question(1), question(2)]);
      apiMock.put.mockResolvedValue(outcome("q_1", "no", 0));
      mount();
      const block = (await screen.findByTestId(
        "case-questions",
      )) as HTMLDetailsElement;
      fireEvent.click(radio(block, "No 1"));
      toggle(block, false);
      expect(block.open).toBe(false);
      serve([question(1, { value: "no", source: "confirmed" }), question(2)]);
      fireEvent.click(confirmButton(block, 1, "No 1"));
      await waitFor(() => expect(toastMock.success).toHaveBeenCalledTimes(1));
      await waitFor(() =>
        expect(
          within(block).getByText("About this case · 1 of 2 answered"),
        ).toBeTruthy(),
      );
      expect(block.open).toBe(false);
    });
  },
);
