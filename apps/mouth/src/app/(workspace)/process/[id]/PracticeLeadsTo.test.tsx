/**
 * The block "What this leads to", in both looks. The test mocks `@/lib/api` (the HTTP calls of
 * the contract) and `sonner`, and keeps the real ApiError. Every name is invented.
 */
import {
  act,
  cleanup,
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

vi.mock("@/lib/api", () => ({ api: apiMock }));
vi.mock("sonner", () => ({
  toast: Object.assign(toastMock.base, {
    dismiss: vi.fn(),
    success: toastMock.success,
    error: toastMock.error,
  }),
}));

import { PracticeLeadsTo } from "./PracticeLeadsTo";
import styles from "./PracticeLeadsTo.module.css";

const URL = "/api/crm/practices/10/leads-to";
const PUT_URL = "/api/crm/practices/10/situation/zz_company";
const NOT_SAVED = "The answer was not saved. Try again.";
const CLOSED = "This practice is closed.";
const LIST = { detail: [{ loc: ["body", "value"], msg: "Field required" }] };
const FORBIDDEN = { detail: { code: "x", message: "Not yours." } };
const DECREE = "After the decree";
const NO = { applies: "no" };
const TITLE = "What this leads to";
const TWO_KEYS = ["zz_person", "zz_company"];

const YES_NO = [
  { value: "yes", label: "Yes" },
  { value: "no", label: "No" },
];

interface QuestionFixture {
  key: string;
  question: string;
  fact_of: string;
  answers: { value: string; label: string }[];
  value: string | null;
  source: string | null;
}

const question = (
  key: string,
  text: string,
  fact: string,
  value: string | null = null,
  source: string | null = null,
): QuestionFixture => ({
  key,
  question: text,
  fact_of: fact,
  answers: YES_NO,
  value,
  source,
});

const link = (id: number, label: string, overrides: object = {}) => ({
  id,
  to: {
    key: `zz_group_${id}`,
    label,
    types: [{ id: 100 + id, code: `zz_type_${id}`, name: `Zz type ${id}` }],
  },
  one_per: "case",
  period: null,
  earliest: null,
  needs_document_type: null,
  reason: `Reason ${id}.`,
  source: "house",
  applies: "yes",
  waits_for: [] as string[],
  ...overrides,
});

const COMPANY_Q = question("zz_company", "Zz company question?", "company");
const PERSON_Q = question("zz_person", "Zz person question?", "person");
const PRACTICE_Q = question("zz_practice", "Zz practice question?", "practice");

const readOf = (questions: QuestionFixture[], links: object[]) => ({
  questions,
  links,
});
const WAITS = { applies: "unknown", waits_for: ["zz_company"] };
const SIMPLE = readOf(
  [COMPANY_Q],
  [link(1, "Zz first"), link(2, "Zz second", WAITS)],
);
const FIRST = () => [link(1, "Zz first")];
const stored = (value: string, source: string) => ({
  ...COMPANY_Q,
  value,
  source,
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const conflict = (message?: string) =>
  new ApiError("Conflict", 409, {
    detail: message === undefined ? { code: "x" } : { code: "x", message },
  });

const block = () => screen.queryByTestId("practice-leads-to");
const getsOf = () => apiMock.get.mock.calls.length;
const answerButton = (name: string) =>
  screen.getByRole("button", { name }) as HTMLButtonElement;

function mount(
  props: { canEdit?: boolean; cockpit?: boolean; strict?: boolean } = {},
) {
  const element = (
    <>
      <PracticeLeadsTo
        practiceId={10}
        canEdit={props.canEdit ?? true}
        cockpit={props.cockpit ?? false}
      />
      <button type="button">Elsewhere</button>
    </>
  );
  return render(props.strict ? <StrictMode>{element}</StrictMode> : element);
}

async function shown(read: unknown, props?: Parameters<typeof mount>[0]) {
  apiMock.get.mockResolvedValue(read);
  const view = mount(props);
  await screen.findByTestId("practice-leads-to");
  return view;
}

async function settled() {
  await act(async () => {});
}

beforeEach(() => {
  vi.clearAllMocks();
  apiMock.get.mockReset();
  apiMock.put.mockReset();
});

afterEach(() => {
  cleanup();
});

describe("nothing is drawn", () => {
  it("while the first read is in flight", async () => {
    apiMock.get.mockReturnValue(new Promise(() => {}));
    mount();
    await settled();
    expect(block()).toBeNull();
    expect(apiMock.get).toHaveBeenCalledWith(URL);
  });

  it("when the read fails", async () => {
    apiMock.get.mockRejectedValue(new Error("offline"));
    mount();
    await settled();
    expect(block()).toBeNull();
  });

  it.each([
    ["null", null],
    ["a string", "x"],
    ["a wrong field", { questions: [], links: [{ id: "1" }] }],
    ["an unknown applies", readOf([], [link(1, "Zz", { applies: "maybe" })])],
  ])("when the body is not the shape: %s", async (_name, body) => {
    apiMock.get.mockResolvedValue(body);
    mount();
    await settled();
    expect(block()).toBeNull();
  });

  it("when links is empty, even with questions", async () => {
    apiMock.get.mockResolvedValue(readOf([COMPANY_Q], []));
    mount();
    await settled();
    expect(block()).toBeNull();
  });
});

describe("the questions", () => {
  it("get a heading per fact_of, only when it has a question", async () => {
    await shown(readOf([PRACTICE_Q, COMPANY_Q], [link(1, "Zz first")]));
    expect(screen.getByText("About this company")).toBeTruthy();
    expect(screen.getByText("For this practice only")).toBeTruthy();
    expect(screen.queryByText("About this practice")).toBeNull();
    expect(screen.queryByText("About the permit holder")).toBeNull();
    cleanup();
    await shown(readOf([PERSON_Q], [link(1, "Zz first")]));
    expect(screen.getByText("About the permit holder")).toBeTruthy();
    expect(screen.queryByText("About this company")).toBeNull();
  });

  it("draw no heading when there is no question", async () => {
    await shown(readOf([], [link(1, "Zz first")]));
    expect(screen.queryByText(/^About /)).toBeNull();
  });

  it("are a group named by the question, in order", async () => {
    await shown(SIMPLE);
    const group = screen.getByRole("group", { name: "Zz company question?" });
    const buttons = within(group).getAllByRole("button");
    expect(buttons.map((b) => b.textContent)).toEqual(["Yes", "No"]);
    const types = buttons.map((b) => b.getAttribute("type"));
    expect(types).toEqual(["button", "button"]);
  });

  it("press only the confirmed answer", async () => {
    await shown(readOf([stored("no", "confirmed")], FIRST()));
    expect(answerButton("No").getAttribute("aria-pressed")).toBe("true");
    expect(answerButton("Yes").getAttribute("aria-pressed")).toBe("false");
    expect(screen.queryByText(/^Suggested: /)).toBeNull();
  });

  it("show another source as a suggestion, not pressed", async () => {
    await shown(readOf([stored("yes", "proposed")], FIRST()));
    expect(screen.getByText("Suggested: Yes")).toBeTruthy();
    expect(answerButton("Yes").getAttribute("aria-pressed")).toBe("false");
    expect(answerButton("No").getAttribute("aria-pressed")).toBe("false");
  });

  it("show no suggestion for a value that is no answer", async () => {
    await shown(readOf([stored("maybe", "proposed")], FIRST()));
    expect(screen.queryByText(/^Suggested: /)).toBeNull();
  });

  it("pressing a suggested answer confirms it", async () => {
    apiMock.put.mockResolvedValue({});
    await shown(readOf([stored("yes", "proposed")], FIRST()));
    await userEvent.click(answerButton("Yes"));
    expect(apiMock.put).toHaveBeenCalledWith(PUT_URL, { value: "yes" });
  });
});

describe("answering", () => {
  it("sends one PUT, then one GET, and draws the new map", async () => {
    apiMock.put.mockResolvedValue({});
    await shown(SIMPLE);
    expect(screen.getByText("Depends on an answer")).toBeTruthy();
    const both = [link(1, "Zz first"), link(2, "Zz second")];
    apiMock.get.mockResolvedValue(readOf([stored("yes", "confirmed")], both));
    await userEvent.click(answerButton("Yes"));
    expect(apiMock.put).toHaveBeenCalledTimes(1);
    expect(apiMock.put).toHaveBeenCalledWith(PUT_URL, { value: "yes" });
    expect(getsOf()).toBe(2);
    expect(answerButton("Yes").getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByText("Depends on an answer")).toBeNull();
    expect(screen.getByText("Zz second")).toBeTruthy();
    expect(toastMock.error).not.toHaveBeenCalled();
  });

  it("encodes the key in the URL", async () => {
    apiMock.put.mockResolvedValue({});
    await shown(readOf([question("zz key/x", "Zz odd?", "company")], FIRST()));
    await userEvent.click(answerButton("Yes"));
    expect(apiMock.put).toHaveBeenCalledWith(
      "/api/crm/practices/10/situation/zz%20key%2Fx",
      { value: "yes" },
    );
  });

  it("sends nothing when the answer is already confirmed", async () => {
    await shown(readOf([stored("no", "confirmed")], FIRST()));
    await userEvent.click(answerButton("No"));
    expect(apiMock.put).not.toHaveBeenCalled();
    expect(getsOf()).toBe(1);
  });

  it("disables the buttons while it runs, ignores a second press", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(readOf([COMPANY_Q, PERSON_Q], [link(1, "Zz first")]));
    const user = userEvent.setup();
    await user.click(screen.getAllByRole("button", { name: "Yes" })[0]);
    for (const b of screen.getAllByRole("button", { name: /^(Yes|No)$/ })) {
      expect((b as HTMLButtonElement).disabled).toBe(true);
    }
    await user.click(screen.getAllByRole("button", { name: "No" })[1]);
    expect(apiMock.put).toHaveBeenCalledTimes(1);
    await act(async () => write.resolve({}));
    await settled();
    for (const b of screen.getAllByRole("button", { name: /^(Yes|No)$/ })) {
      expect((b as HTMLButtonElement).disabled).toBe(false);
    }
  });

  it("sends one PUT for two presses in the same tick", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(readOf([COMPANY_Q, PERSON_Q], FIRST()));
    const yes = screen.getAllByRole("button", { name: "Yes" })[0];
    const no = screen.getAllByRole("button", { name: "No" })[1];
    await act(async () => {
      yes.click();
      no.click();
    });
    expect(apiMock.put).toHaveBeenCalledTimes(1);
    await act(async () => write.resolve({}));
    await settled();
  });

  it("keeps the buttons disabled while the read runs", async () => {
    apiMock.put.mockResolvedValue({});
    await shown(SIMPLE);
    const again = deferred<unknown>();
    apiMock.get.mockReturnValue(again.promise);
    await userEvent.click(answerButton("Yes"));
    expect(answerButton("No").disabled).toBe(true);
    await act(async () => again.resolve(SIMPLE));
    await settled();
    expect(answerButton("No").disabled).toBe(false);
  });

  it.each([
    ["without a sentence", conflict(), NOT_SAVED],
    ["with a blank sentence", conflict("  "), NOT_SAVED],
    ["with the sentence of the API", conflict(CLOSED), CLOSED],
    [
      "a 422 with a sentence",
      new ApiError("Invalid", 422, FORBIDDEN),
      "Not yours.",
    ],
    [
      "a 422 with the validation list",
      new ApiError("Invalid", 422, LIST),
      NOT_SAVED,
    ],
    ["a 403", new ApiError("Forbidden", 403, { detail: "No." }), NOT_SAVED],
    [
      "a 403 with a sentence",
      new ApiError("Forbidden", 403, FORBIDDEN),
      NOT_SAVED,
    ],
    ["a 404", new ApiError("Not found", 404, { detail: "Gone." }), NOT_SAVED],
    ["a 500", new ApiError("Boom", 500, undefined), NOT_SAVED],
    ["a network error", new Error("offline"), NOT_SAVED],
  ])("a refusal %s shows its sentence", async (_name, error, sentence) => {
    apiMock.put.mockRejectedValue(error);
    await shown(SIMPLE);
    await userEvent.click(answerButton("Yes"));
    expect(toastMock.error).toHaveBeenCalledTimes(1);
    expect(toastMock.error).toHaveBeenCalledWith(sentence);
    expect(getsOf()).toBe(1);
    expect(screen.getByText("Zz first")).toBeTruthy();
    expect(answerButton("Yes").disabled).toBe(false);
  });

  it("keeps the map when the read after the answer fails", async () => {
    apiMock.put.mockResolvedValue({});
    await shown(SIMPLE);
    apiMock.get.mockRejectedValue(new Error("offline"));
    await userEvent.click(answerButton("Yes"));
    expect(getsOf()).toBe(2);
    expect(screen.getByText("Zz first")).toBeTruthy();
    expect(screen.getByText("Depends on an answer")).toBeTruthy();
    expect(toastMock.error).not.toHaveBeenCalled();
  });

  it("keeps the map when the read after the answer is wrong", async () => {
    apiMock.put.mockResolvedValue({});
    await shown(SIMPLE);
    apiMock.get.mockResolvedValue({ nope: true });
    await userEvent.click(answerButton("Yes"));
    expect(screen.getByText("Zz first")).toBeTruthy();
  });

  it("gives the focus back to the pressed button", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(SIMPLE);
    await userEvent.click(answerButton("Yes"));
    // A browser drops the focus of a button that becomes disabled.
    const elsewhere = screen.getByRole("button", { name: "Elsewhere" });
    elsewhere.focus();
    elsewhere.blur();
    expect(document.activeElement).toBe(document.body);
    await act(async () => write.resolve({}));
    await settled();
    expect(document.activeElement).toBe(answerButton("Yes"));
  });

  it("does not take the focus from where the person has gone", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(SIMPLE);
    const user = userEvent.setup();
    await user.click(answerButton("Yes"));
    const elsewhere = screen.getByRole("button", { name: "Elsewhere" });
    elsewhere.focus();
    await act(async () => write.resolve({}));
    await settled();
    expect(document.activeElement).toBe(elsewhere);
  });
});

describe("without the right to edit", () => {
  it("disables the buttons, marks the confirmed answer", async () => {
    const read = readOf([stored("yes", "confirmed")], FIRST());
    await shown(read, { canEdit: false });
    expect(answerButton("Yes").disabled).toBe(true);
    expect(answerButton("No").disabled).toBe(true);
    expect(answerButton("Yes").getAttribute("aria-pressed")).toBe("true");
    await userEvent.click(answerButton("No"));
    expect(apiMock.put).not.toHaveBeenCalled();
  });
});

describe("the map", () => {
  it("draws Suggested links with their lines, in order", async () => {
    await shown(
      readOf(
        [],
        [
          link(1, "Zz first", { source: "official", earliest: DECREE }),
          link(2, "Zz second", { one_per: "person" }),
          link(3, "Zz third", { one_per: "period", period: "year" }),
          link(4, "Zz fourth", { one_per: "period", period: "quarter" }),
          link(5, "Zz fifth", { one_per: "period", period: "month" }),
        ],
      ),
    );
    const group = screen.getByTestId("leads-to-suggested");
    expect(within(group).getByText("Suggested")).toBeTruthy();
    const items = within(group).getAllByRole("listitem");
    expect(items.map((i) => within(i).getByText(/^Zz /).textContent)).toEqual([
      "Zz first",
      "Zz second",
      "Zz third",
      "Zz fourth",
      "Zz fifth",
    ]);
    expect(within(items[0]).getByText("Reason 1.")).toBeTruthy();
    expect(within(items[0]).getByText(`Earliest: ${DECREE}`)).toBeTruthy();
    expect(within(items[0]).getByText("Regulation")).toBeTruthy();
    expect(within(items[1]).getByText("Our practice")).toBeTruthy();
    expect(within(items[1]).getByText("One for each person")).toBeTruthy();
    expect(within(items[2]).getByText("Every year")).toBeTruthy();
    expect(within(items[3]).getByText("Every quarter")).toBeTruthy();
    expect(within(items[4]).getByText("Every month")).toBeTruthy();
    expect(within(items[0]).queryByText(/^Every /)).toBeNull();
    expect(within(items[0]).queryByText("One for each person")).toBeNull();
    expect(within(items[2]).queryByText(/^Earliest/)).toBeNull();
  });

  it("draws the links that depend on an answer", async () => {
    await shown(
      readOf(
        [COMPANY_Q, PERSON_Q],
        [
          link(1, "Zz first", { ...WAITS, waits_for: TWO_KEYS }),
          link(2, "Zz second", { ...WAITS, waits_for: ["zz_missing"] }),
        ],
      ),
    );
    const group = screen.getByTestId("leads-to-waiting");
    expect(within(group).getByText("Depends on an answer")).toBeTruthy();
    expect(within(group).getByText("Answer: Zz person question?")).toBeTruthy();
    expect(within(group).getByText("Answer: zz_missing")).toBeTruthy();
    expect(within(group).queryByText(/Reason/)).toBeNull();
    expect(screen.queryByTestId("leads-to-suggested")).toBeNull();
  });

  it("does not draw a link that does not apply, says how many", async () => {
    await shown(readOf([], [link(1, "Zz first"), link(2, "Zz hidden", NO)]));
    expect(screen.queryByText("Zz hidden")).toBeNull();
    expect(screen.getByTestId("leads-to-not-relevant").textContent).toBe(
      "1 not relevant with these answers",
    );
    cleanup();
    await shown(
      readOf(
        [],
        [
          link(1, "Zz first"),
          link(2, "Zz hidden", NO),
          link(3, "Zz hidden too", NO),
        ],
      ),
    );
    expect(screen.getByTestId("leads-to-not-relevant").textContent).toBe(
      "2 not relevant with these answers",
    );
  });

  it("draws no relevance line when every link applies or waits", async () => {
    await shown(SIMPLE);
    expect(screen.queryByTestId("leads-to-not-relevant")).toBeNull();
  });

  it("shows the questions and the line when no link is relevant", async () => {
    await shown(readOf([COMPANY_Q], [link(1, "Zz hidden", NO)]));
    const group = screen.getByRole("group", { name: COMPANY_Q.question });
    expect(group).toBeTruthy();
    expect(screen.queryByTestId("leads-to-suggested")).toBeNull();
    expect(screen.queryByTestId("leads-to-waiting")).toBeNull();
    expect(screen.getByTestId("leads-to-not-relevant").textContent).toBe(
      "1 not relevant with these answers",
    );
  });

  it("draws no price, no opening button and no link", async () => {
    await shown(SIMPLE);
    const view = screen.getByTestId("practice-leads-to");
    expect(within(view).queryAllByRole("link")).toHaveLength(0);
    expect(view.textContent).not.toMatch(/IDR|Open|\$/);
    const buttons = within(view).getAllByRole("button");
    expect(buttons.map((b) => b.textContent)).toEqual(["Yes", "No"]);
  });
});

describe("the looks", () => {
  it("the cockpit look carries the cockpit class", async () => {
    await shown(SIMPLE, { cockpit: true });
    const view = screen.getByTestId("practice-leads-to");
    expect(view.className).toContain(styles.cockpit);
    const title = within(view).getByRole("heading", { name: TITLE });
    expect(title).toBeTruthy();
    const region = screen.getByRole("region", { name: TITLE });
    expect(region).toBe(view);
    expect(view.getAttribute("aria-label")).toBeNull();
  });

  it("the legacy look does not", async () => {
    await shown(SIMPLE, { cockpit: false });
    const view = screen.getByTestId("practice-leads-to");
    expect(view.className).not.toContain(styles.cockpit);
    expect(view.className).toContain(styles.block);
  });
});

describe("nothing outlives the block", () => {
  it("an unmount with the first read in flight sets nothing", async () => {
    const first = deferred<unknown>();
    apiMock.get.mockReturnValue(first.promise);
    const view = mount();
    view.unmount();
    await act(async () => first.resolve(SIMPLE));
    expect(block()).toBeNull();
  });

  it.each([
    ["resolves", true],
    ["is refused", false],
  ])(
    "an unmount with the PUT in flight that %s: the block is not drawn again",
    async (_n, ok) => {
      const write = deferred<unknown>();
      apiMock.put.mockReturnValue(write.promise);
      const view = await shown(SIMPLE);
      await userEvent.click(answerButton("Yes"));
      view.unmount();
      await act(async () => {
        if (ok) write.resolve({});
        else write.reject(conflict(CLOSED));
      });
      await settled();
      expect(getsOf()).toBe(1);
      expect(toastMock.error).not.toHaveBeenCalled();
      expect(block()).toBeNull();
    },
  );

  it("an unmount with the second read in flight: nothing", async () => {
    apiMock.put.mockResolvedValue({});
    const view = await shown(SIMPLE);
    const again = deferred<unknown>();
    apiMock.get.mockReturnValue(again.promise);
    await userEvent.click(answerButton("Yes"));
    view.unmount();
    await act(async () => again.resolve(readOf([], [link(9, "Zz late")])));
    expect(screen.queryByText("Zz late")).toBeNull();
  });

  it("a block whose practice changed draws nothing until the new read answers, then writes to the new practice", async () => {
    const slow = deferred<unknown>();
    const write = deferred<unknown>();
    apiMock.get.mockResolvedValueOnce(readOf([COMPANY_Q], [link(1, "Zz one")]));
    apiMock.put.mockReturnValue(write.promise);
    const view = render(<PracticeLeadsTo practiceId={10} canEdit cockpit />);
    await screen.findByText("Zz one");
    apiMock.get.mockReturnValueOnce(slow.promise);
    view.rerender(<PracticeLeadsTo practiceId={11} canEdit cockpit />);
    await settled();
    expect(block()).toBeNull();
    const other = readOf([COMPANY_Q], [link(2, "Zz other")]);
    await act(async () => slow.resolve(other));
    expect(screen.getByText("Zz other")).toBeTruthy();
    await userEvent.click(answerButton("Yes"));
    expect(apiMock.put).toHaveBeenCalledWith(
      "/api/crm/practices/11/situation/zz_company",
      { value: "yes" },
    );
    apiMock.get.mockResolvedValue(readOf([COMPANY_Q], [link(3, "Zz three")]));
    await act(async () => write.resolve({}));
    await settled();
    expect(screen.getByText("Zz three")).toBeTruthy();
  });

  it("a read that answers after a newer request is dropped", async () => {
    const older = deferred<unknown>();
    const newer = deferred<unknown>();
    apiMock.get
      .mockReturnValueOnce(older.promise)
      .mockReturnValueOnce(newer.promise);
    render(
      <StrictMode>
        <PracticeLeadsTo practiceId={10} canEdit cockpit={false} />
      </StrictMode>,
    );
    await act(async () => newer.resolve(readOf([], [link(1, "Zz newer")])));
    await act(async () => older.resolve(readOf([], [link(2, "Zz older")])));
    expect(screen.getByText("Zz newer")).toBeTruthy();
    expect(screen.queryByText("Zz older")).toBeNull();
  });

  it("an old read that answers during a write is dropped", async () => {
    const old = deferred<unknown>();
    const write = deferred<unknown>();
    apiMock.get
      .mockReturnValueOnce(old.promise)
      .mockResolvedValueOnce(readOf([COMPANY_Q], [link(1, "Zz current")]));
    apiMock.put.mockReturnValue(write.promise);
    render(
      <StrictMode>
        <PracticeLeadsTo practiceId={10} canEdit cockpit={false} />
      </StrictMode>,
    );
    await screen.findByText("Zz current");
    await userEvent.click(answerButton("Yes"));
    apiMock.get.mockResolvedValue(
      readOf([COMPANY_Q], [link(1, "Zz current"), link(3, "Zz after")]),
    );
    const stale = readOf([COMPANY_Q], [link(2, "Zz stale")]);
    await act(async () => old.resolve(stale));
    expect(screen.queryByText("Zz stale")).toBeNull();
    expect(screen.getByText("Zz current")).toBeTruthy();
    await act(async () => write.resolve({}));
    await settled();
    expect(screen.getByText("Zz after")).toBeTruthy();
    expect(screen.queryByText("Zz stale")).toBeNull();
  });
});

const URL_11 = "/api/crm/practices/11/leads-to";
const PUT_11_PERSON = "/api/crm/practices/11/situation/zz_person";
const MAP_10 = readOf([COMPANY_Q], [link(1, "Zz ten")]);
const MAP_11 = readOf([PERSON_Q], [link(2, "Zz eleven")]);
const statusText = () => screen.getByRole("status").textContent;
const getUrls = () => apiMock.get.mock.calls.map((call) => call[0]);

/** Practice 10 is drawn and one answer of it is being written; then the block is given practice 11. */
async function tenWithAWriteInFlightThenEleven() {
  const write = deferred<unknown>();
  apiMock.get.mockResolvedValueOnce(MAP_10);
  apiMock.put.mockReturnValue(write.promise);
  const view = render(<PracticeLeadsTo practiceId={10} canEdit cockpit />);
  await screen.findByText("Zz ten");
  await userEvent.click(answerButton("Yes"));
  expect(apiMock.put).toHaveBeenCalledWith(PUT_URL, { value: "yes" });
  apiMock.get.mockResolvedValueOnce(MAP_11);
  view.rerender(<PracticeLeadsTo practiceId={11} canEdit cockpit />);
  await screen.findByText("Zz eleven");
  return { write, view };
}

async function nextPressWritesToEleven() {
  apiMock.put.mockReset();
  apiMock.put.mockResolvedValue({});
  apiMock.get.mockResolvedValue(
    readOf([stored("yes", "confirmed")], [link(3, "Zz after")]),
  );
  await userEvent.click(answerButton("Yes"));
  expect(apiMock.put).toHaveBeenCalledTimes(1);
  expect(apiMock.put).toHaveBeenCalledWith(PUT_11_PERSON, { value: "yes" });
}

describe("a practiceId that changes on a mounted block", () => {
  it.each([
    ["resolves", true],
    ["is refused", false],
  ])(
    "with a write in flight that %s: nothing of the old practice is drawn, read or said",
    async (_name, ok) => {
      const { write } = await tenWithAWriteInFlightThenEleven();
      expect(screen.queryByText("Zz ten")).toBeNull();
      expect(answerButton("Yes").disabled).toBe(false);
      expect(getUrls()).toEqual([URL, URL_11]);
      await act(async () => {
        if (ok) write.resolve({});
        else write.reject(conflict(CLOSED));
      });
      await settled();
      expect(getUrls()).toEqual([URL, URL_11]);
      expect(screen.getByText("Zz eleven")).toBeTruthy();
      expect(screen.queryByText("Zz ten")).toBeNull();
      expect(toastMock.error).not.toHaveBeenCalled();
      expect(statusText()).toBe("");
      expect(answerButton("Yes").disabled).toBe(false);
      await nextPressWritesToEleven();
      expect(getUrls()).toEqual([URL, URL_11, URL_11]);
    },
  );

  it("the end of the old practice's write does not enable the buttons of the new practice's write", async () => {
    const { write } = await tenWithAWriteInFlightThenEleven();
    const second = deferred<unknown>();
    apiMock.put.mockReset();
    apiMock.put.mockReturnValue(second.promise);
    await userEvent.click(answerButton("Yes"));
    expect(apiMock.put).toHaveBeenCalledWith(PUT_11_PERSON, { value: "yes" });
    expect(answerButton("No").disabled).toBe(true);
    await act(async () => write.resolve({}));
    await settled();
    expect(answerButton("Yes").disabled).toBe(true);
    expect(answerButton("No").disabled).toBe(true);
    apiMock.get.mockResolvedValue(MAP_11);
    await act(async () => second.resolve({}));
    await settled();
    expect(answerButton("Yes").disabled).toBe(false);
    expect(answerButton("No").disabled).toBe(false);
  });

  it("with the first read in flight: the old read is dropped and the new one is drawn", async () => {
    const first = deferred<unknown>();
    apiMock.get.mockReturnValueOnce(first.promise);
    const view = render(<PracticeLeadsTo practiceId={10} canEdit cockpit />);
    apiMock.get.mockResolvedValueOnce(MAP_11);
    view.rerender(<PracticeLeadsTo practiceId={11} canEdit cockpit />);
    await screen.findByText("Zz eleven");
    await act(async () => first.resolve(MAP_10));
    expect(screen.queryByText("Zz ten")).toBeNull();
    expect(screen.getByText("Zz eleven")).toBeTruthy();
    expect(getUrls()).toEqual([URL, URL_11]);
    expect(statusText()).toBe("");
    await nextPressWritesToEleven();
  });

  it("draws nothing for the new practice until its read answers, and is not left busy", async () => {
    const write = deferred<unknown>();
    const second = deferred<unknown>();
    apiMock.get.mockResolvedValueOnce(MAP_10);
    apiMock.put.mockReturnValue(write.promise);
    const view = render(<PracticeLeadsTo practiceId={10} canEdit cockpit />);
    await screen.findByText("Zz ten");
    await userEvent.click(answerButton("Yes"));
    apiMock.get.mockReturnValueOnce(second.promise);
    view.rerender(<PracticeLeadsTo practiceId={11} canEdit cockpit />);
    await settled();
    expect(block()).toBeNull();
    await act(async () => write.resolve({}));
    await settled();
    expect(block()).toBeNull();
    await act(async () => second.resolve(MAP_11));
    expect(answerButton("Yes").disabled).toBe(false);
  });
});

describe("the tick of a pressed answer", () => {
  it("is outside the name of the button and hidden from the accessibility tree", async () => {
    await shown(readOf([stored("no", "confirmed")], FIRST()));
    const pressed = answerButton("No");
    expect(pressed.getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByRole("button", { name: /✓/ })).toBeNull();
    const tick = pressed.querySelector("[aria-hidden='true']");
    expect(tick?.textContent).toBe("✓");
    expect(answerButton("Yes").querySelector("[aria-hidden]")).toBeNull();
  });

  it("comes before the label: it is the first element child of the pressed button", async () => {
    await shown(readOf([stored("no", "confirmed")], FIRST()));
    const pressed = answerButton("No");
    expect(pressed.firstElementChild?.textContent).toBe("✓");
    expect(pressed.lastChild?.textContent).toBe("No");
  });

  it("is drawn for the confirmed answer only, not for a suggested one", async () => {
    await shown(readOf([stored("yes", "proposed")], FIRST()));
    const group = screen.getByRole("group", { name: COMPANY_Q.question });
    expect(group.querySelectorAll("[aria-hidden]")).toHaveLength(0);
    expect(group.textContent).not.toContain("\u2713");
    cleanup();
    await shown(readOf([stored("yes", "confirmed")], FIRST()));
    const confirmed = screen.getByRole("group", { name: COMPANY_Q.question });
    expect(confirmed.querySelectorAll("[aria-hidden='true']")).toHaveLength(1);
    expect(answerButton("Yes").querySelector("[aria-hidden]")).not.toBeNull();
  });
});

describe("the sentence for a screen reader", () => {
  const after = readOf(
    [stored("yes", "confirmed")],
    [link(1, "Zz first"), link(2, "Zz second"), link(3, "Zz hidden", NO)],
  );
  const SENTENCE = "2 suggested, 0 depending on an answer, 1 not relevant.";

  it("is empty when the block is first drawn", async () => {
    await shown(SIMPLE);
    expect(statusText()).toBe("");
  });

  it("carries the counts of the new map after a saved answer", async () => {
    apiMock.put.mockResolvedValue({});
    await shown(SIMPLE);
    apiMock.get.mockResolvedValue(after);
    await userEvent.click(answerButton("Yes"));
    expect(statusText()).toBe(SENTENCE);
  });

  it("is left as it was by a refusal, a failed re-read and a wrong re-read", async () => {
    apiMock.put.mockResolvedValue({});
    await shown(SIMPLE);
    apiMock.get.mockResolvedValue(after);
    await userEvent.click(answerButton("Yes"));
    expect(statusText()).toBe(SENTENCE);

    apiMock.put.mockRejectedValueOnce(conflict(CLOSED));
    await userEvent.click(answerButton("No"));
    expect(statusText()).toBe(SENTENCE);

    apiMock.put.mockResolvedValueOnce({});
    apiMock.get.mockRejectedValueOnce(new Error("offline"));
    await userEvent.click(answerButton("No"));
    expect(statusText()).toBe(SENTENCE);

    apiMock.put.mockResolvedValueOnce({});
    apiMock.get.mockResolvedValueOnce({ nope: true });
    await userEvent.click(answerButton("No"));
    expect(statusText()).toBe(SENTENCE);
  });
});

describe("what the earlier reviews found missing", () => {
  it("a refused write releases the guard: a second answer sends a second PUT and then one GET", async () => {
    apiMock.put
      .mockRejectedValueOnce(conflict(CLOSED))
      .mockResolvedValueOnce({});
    await shown(SIMPLE);
    await userEvent.click(answerButton("Yes"));
    expect(toastMock.error).toHaveBeenCalledWith(CLOSED);
    expect(getsOf()).toBe(1);
    await userEvent.click(answerButton("No"));
    expect(apiMock.put).toHaveBeenCalledTimes(2);
    expect(getsOf()).toBe(2);
  });

  it("draws the three headings in the order company, person, practice", async () => {
    await shown(readOf([PRACTICE_Q, PERSON_Q, COMPANY_Q], FIRST()));
    const headings = screen
      .getAllByRole("heading", { level: 4 })
      .map((h) => h.textContent)
      .filter((text) => /^(About|For this)/.test(text ?? ""));
    expect(headings).toEqual([
      "About this company",
      "About the permit holder",
      "For this practice only",
    ]);
  });
});

// ---- Decisions on a link: "Later", "Not needed", "Bring back" -------------------------------

const decisionUrl = (id: number, practice = 10) =>
  `/api/crm/practices/${practice}/leads-to/${id}/decision`;
const decided = (
  state: string,
  reason: string | null = null,
  at = "2026-12-02T12:00:00+00:00",
) => ({
  state,
  reason,
  decided_by: "zz@example.test",
  decided_at: at,
});
const NOT_DECIDED = "The decision was not saved. Try again.";
const acting = (
  questions: QuestionFixture[],
  links: object[],
  flags: { closed?: boolean; can_act?: boolean } = {},
) => ({ ...readOf(questions, links), closed: false, can_act: true, ...flags });
const ROW_LINKS = () => [link(1, "Zz first"), link(2, "Zz second", WAITS)];
const ACT = () => acting([COMPANY_Q], ROW_LINKS());
const rowOf = (label: string) => screen.getByText(label).closest("li")!;
const inRow = (label: string, name: string) =>
  within(rowOf(label)).getByRole("button", { name }) as HTMLButtonElement;
const firstLater = () =>
  acting(
    [COMPANY_Q],
    [
      link(1, "Zz first", { decision: decided("later") }),
      ...ROW_LINKS().slice(1),
    ],
  );
const refusal = (code: string, message: string) =>
  new ApiError("Conflict", 409, { detail: { code, message } });
const blurAway = () => {
  const elsewhere = screen.getByRole("button", { name: "Elsewhere" });
  elsewhere.focus();
  elsewhere.blur();
};

const asideOf = () => screen.getByTestId("leads-to-set-aside");
const normalized = (html: string) =>
  html.replace(/(:r[0-9a-z]+:|_r_[0-9a-z]+_)/g, "_r_");
const LATER = decided("later");
const drawn = (...links: object[]) => shown(acting([], links));
const drawnQuiet = (...links: object[]) =>
  shown(acting([], links, { can_act: false }));

describe("what was decided, drawn in Set aside", () => {
  it("draws a decided link whose applies is yes or unknown in Set aside only", async () => {
    await drawn(
      link(1, "Zz first", { decision: LATER }),
      link(2, "Zz second", { ...WAITS, decision: LATER }),
    );
    expect(screen.queryByTestId("leads-to-suggested")).toBeNull();
    expect(screen.queryByTestId("leads-to-waiting")).toBeNull();
    expect(within(asideOf()).getAllByRole("listitem")).toHaveLength(2);
    expect(within(asideOf()).getByText("Zz first")).toBeTruthy();
    expect(within(asideOf()).getByText("Zz second")).toBeTruthy();
    expect(screen.getAllByText("Zz first")).toHaveLength(1);
  });

  it("draws a decided link that does not apply in no group and counts it as not relevant", async () => {
    await drawn(
      link(1, "Zz first"),
      link(2, "Zz hidden", { ...NO, decision: LATER }),
    );
    expect(screen.queryByTestId("leads-to-set-aside")).toBeNull();
    expect(screen.queryByText("Zz hidden")).toBeNull();
    expect(screen.getByTestId("leads-to-not-relevant").textContent).toBe(
      "1 not relevant with these answers",
    );
  });

  it("draws Suggested, Depends on an answer, Set aside, then the line of the not relevant", async () => {
    await drawn(
      link(1, "Zz first"),
      link(2, "Zz second", WAITS),
      link(3, "Zz third", { decision: LATER }),
      link(4, "Zz hidden", NO),
    );
    const order = [
      "leads-to-suggested",
      "leads-to-waiting",
      "leads-to-set-aside",
      "leads-to-not-relevant",
    ].map((id) => screen.getByTestId(id));
    for (let i = 0; i < order.length - 1; i += 1) {
      const follows = order[i].compareDocumentPosition(order[i + 1]);
      expect(follows & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
  });

  it("says Later", async () => {
    await drawn(link(1, "Zz first", { decision: LATER }));
    expect(within(asideOf()).getByText("Later")).toBeTruthy();
  });

  it("says Not needed with its reason", async () => {
    const decision = decided("not_needed", "Has one");
    await drawn(link(1, "Zz first", { decision }));
    expect(within(asideOf()).getByText("Not needed: Has one")).toBeTruthy();
  });

  it("says Not needed alone when the reason is empty (the contract refuses a null one)", async () => {
    const decision = decided("not_needed", "");
    await drawn(link(1, "Zz first", { decision }));
    expect(within(asideOf()).getByText("Not needed")).toBeTruthy();
  });

  it("says Later for a later that carries a reason, without the reason", async () => {
    const decision = decided("later", "Next month");
    await drawn(link(1, "Zz first", { decision }));
    expect(within(asideOf()).getByText("Later")).toBeTruthy();
    expect(screen.queryByText(/Next month/)).toBeNull();
  });

  it("names the group with a level 4 heading, Set aside", async () => {
    await drawn(link(1, "Zz first", { decision: LATER }));
    expect(
      within(asideOf()).getByRole("heading", { level: 4, name: "Set aside" }),
    ).toBeTruthy();
  });

  it("draws what was decided with the class of a reason, not of a small line", async () => {
    await drawn(link(1, "Zz first", { decision: LATER }));
    const line = within(asideOf()).getByText("Later");
    expect(line.className).toContain(styles.reason);
    expect(line.className).not.toContain(styles.small);
  });

  it("draws no who line when there is no name and the date cannot be read", async () => {
    const decision = {
      ...decided("later", null, "not a date"),
      decided_by: "",
    };
    await drawnQuiet(link(1, "Zz first", { decision }));
    const row = within(asideOf()).getByText("Zz first").closest("li")!;
    expect(Array.from(row.children).map((c) => c.textContent)).toEqual([
      "Zz first",
      "Later",
    ]);
  });

  it("says who decided and when", async () => {
    await drawn(link(1, "Zz first", { decision: LATER }));
    expect(
      within(asideOf()).getByText("zz@example.test, December 2, 2026"),
    ).toBeTruthy();
  });

  it("says the name alone when the date cannot be read", async () => {
    const decision = decided("later", null, "not a date");
    await drawn(link(1, "Zz first", { decision }));
    expect(within(asideOf()).getByText("zz@example.test")).toBeTruthy();
    expect(screen.queryByText(/not a date/)).toBeNull();
    expect(screen.queryByText(/Invalid/)).toBeNull();
  });

  const FULL = () =>
    link(1, "Zz first", {
      decision: LATER,
      reason: "Zz own reason",
      earliest: "After the decree",
      period: "year",
      one_per: "person",
      source: "official",
    });

  it("draws a row of exactly the label, what was decided and who, when the person cannot act", async () => {
    await drawnQuiet(FULL());
    const row = within(asideOf()).getByText("Zz first").closest("li")!;
    const lines = Array.from(row.children).map((c) => c.textContent);
    expect(lines).toEqual([
      "Zz first",
      "Later",
      "zz@example.test, December 2, 2026",
    ]);
  });

  it("draws the same row with one more element, Bring back, when the person can act", async () => {
    await drawn(FULL());
    const row = within(asideOf()).getByText("Zz first").closest("li")!;
    const lines = Array.from(row.children).map((c) => c.textContent);
    expect(lines).toEqual([
      "Zz first",
      "Later",
      "zz@example.test, December 2, 2026",
      "Bring back",
    ]);
  });
});

describe("a read without decisions", () => {
  it("draws no Set aside and no change, as an older backend sends it", async () => {
    await shown(SIMPLE);
    expect(screen.queryByTestId("leads-to-set-aside")).toBeNull();
    expect(screen.queryByText("Set aside")).toBeNull();
    expect(screen.getByTestId("leads-to-suggested")).toBeTruthy();
    expect(screen.getByTestId("leads-to-waiting")).toBeTruthy();
    expect(statusText()).toBe("");
  });

  it("draws the same with closed, can_act and an empty decision as without them, once nobody may act", async () => {
    const links = [
      link(1, "Zz first"),
      link(2, "Zz second", WAITS),
      link(3, "Zz hidden", NO),
    ];
    const bare = await shown(readOf([COMPANY_Q], links));
    const without = normalized(bare.container.innerHTML);
    cleanup();
    const none = links.map((l) => ({ ...l, decision: null }));
    const flagged = await shown(acting([COMPANY_Q], none, { can_act: false }));
    expect(normalized(flagged.container.innerHTML)).toBe(without);
  });
});

describe("the decision actions are drawn only when they can be used", () => {
  it("draws no action when can_act is false", async () => {
    await shown(acting([COMPANY_Q], ROW_LINKS(), { can_act: false }));
    expect(screen.queryByRole("button", { name: "Later" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Not needed" })).toBeNull();
  });

  it("draws no action and disables the answers when the practice is closed", async () => {
    await shown(acting([COMPANY_Q], ROW_LINKS(), { closed: true }));
    expect(screen.queryByRole("button", { name: "Later" })).toBeNull();
    expect(answerButton("Yes").disabled).toBe(true);
    expect(answerButton("No").disabled).toBe(true);
    expect(screen.getByTestId("leads-to-closed").textContent).toBe(
      "This practice is closed: nothing here can be changed.",
    );
    expect(screen.getByText("Zz first")).toBeTruthy();
    await userEvent.click(answerButton("Yes"));
    expect(apiMock.put).not.toHaveBeenCalled();
  });

  it("draws no closed line when the practice is open", async () => {
    await shown(ACT());
    expect(screen.queryByTestId("leads-to-closed")).toBeNull();
    expect(inRow("Zz first", "Later")).toBeTruthy();
    expect(inRow("Zz second", "Not needed")).toBeTruthy();
  });

  it("draws no Bring back without can_act or on a closed practice", async () => {
    const links = [link(1, "Zz first", { decision: decided("later") })];
    await shown(acting([], links, { can_act: false }));
    expect(screen.getByText("Later")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Bring back" })).toBeNull();
    cleanup();
    await shown(acting([], links, { closed: true }));
    expect(screen.getByTestId("leads-to-set-aside")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Bring back" })).toBeNull();
  });

  it("draws no button but the answers, no Set aside, no closed line, no form, no row id and an empty status when there is no decision, can_act is false and the practice is open", async () => {
    await shown(SIMPLE);
    const view = screen.getByTestId("practice-leads-to");
    const buttons = within(view).getAllByRole("button");
    expect(buttons.map((b) => b.textContent)).toEqual(["Yes", "No"]);
    expect(screen.queryByTestId("leads-to-set-aside")).toBeNull();
    expect(screen.queryByText("Set aside")).toBeNull();
    expect(screen.queryByTestId("leads-to-closed")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByLabelText("Why is it not needed?")).toBeNull();
    for (const label of ["Zz first", "Zz second"]) {
      expect(screen.getByText(label).getAttribute("id")).toBeNull();
    }
    expect(view.querySelectorAll("li [id]")).toHaveLength(0);
    expect(view.querySelectorAll("[aria-describedby]")).toHaveLength(0);
    expect(statusText()).toBe("");
    expect(screen.getByRole("heading", { name: TITLE }).tabIndex).toBe(-1);
  });
});

describe("Later", () => {
  it("sends the decision, moves the row to Set aside, says it and moves the focus", async () => {
    apiMock.put.mockResolvedValue(firstLater());
    await shown(ACT());
    await userEvent.click(inRow("Zz first", "Later"));
    expect(apiMock.put).toHaveBeenCalledTimes(1);
    expect(apiMock.put).toHaveBeenCalledWith(decisionUrl(1), {
      state: "later",
    });
    expect(getsOf()).toBe(1);
    expect(screen.queryByTestId("leads-to-suggested")).toBeNull();
    const aside = screen.getByTestId("leads-to-set-aside");
    expect(within(aside).getByText("Set aside")).toBeTruthy();
    expect(within(aside).getByText("Zz first")).toBeTruthy();
    expect(within(aside).getByText("Later")).toBeTruthy();
    expect(
      within(aside).getByText("zz@example.test, December 2, 2026"),
    ).toBeTruthy();
    expect(statusText()).toBe("Zz first set aside for later.");
    expect(document.activeElement).toBe(
      within(aside).getByRole("button", { name: "Bring back" }),
    );
    expect(toastMock.error).not.toHaveBeenCalled();
  });

  it("draws Set aside after Depends on an answer and before the line of the not relevant", async () => {
    await shown(
      acting(
        [],
        [
          link(1, "Zz first", { decision: decided("later") }),
          link(2, "Zz second", WAITS),
          link(3, "Zz hidden", NO),
        ],
      ),
    );
    const order = [
      "leads-to-waiting",
      "leads-to-set-aside",
      "leads-to-not-relevant",
    ].map((id) => screen.getByTestId(id));
    for (let i = 0; i < order.length - 1; i += 1) {
      const follows = order[i].compareDocumentPosition(order[i + 1]);
      expect(follows & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
  });

  it("draws a decided link whose applies is yes or unknown in Set aside only", async () => {
    await shown(
      acting(
        [],
        [
          link(1, "Zz first", { decision: decided("later") }),
          link(2, "Zz second", { ...WAITS, decision: decided("later") }),
        ],
      ),
    );
    expect(screen.queryByTestId("leads-to-suggested")).toBeNull();
    expect(screen.queryByTestId("leads-to-waiting")).toBeNull();
    const aside = screen.getByTestId("leads-to-set-aside");
    expect(within(aside).getAllByRole("listitem")).toHaveLength(2);
  });

  it("keeps a decided link that does not apply in the count of the not relevant", async () => {
    await shown(
      acting(
        [],
        [
          link(1, "Zz first"),
          link(2, "Zz hidden", { ...NO, decision: decided("later") }),
        ],
      ),
    );
    expect(screen.queryByTestId("leads-to-set-aside")).toBeNull();
    expect(screen.queryByText("Zz hidden")).toBeNull();
    expect(screen.getByTestId("leads-to-not-relevant").textContent).toBe(
      "1 not relevant with these answers",
    );
  });
});

describe("Not needed", () => {
  const openForm = async (label = "Zz first") => {
    await userEvent.click(inRow(label, "Not needed"));
    return screen.getByLabelText(
      "Why is it not needed?",
    ) as HTMLTextAreaElement;
  };

  it("opens a form with the focus in the text area, Save disabled until there is text", async () => {
    await shown(ACT());
    const area = await openForm();
    expect(document.activeElement).toBe(area);
    expect(area.maxLength).toBe(500);
    const save = within(rowOf("Zz first")).getByRole("button", {
      name: "Save",
    });
    expect((save as HTMLButtonElement).disabled).toBe(true);
    await userEvent.type(area, "   ");
    expect((save as HTMLButtonElement).disabled).toBe(true);
    await userEvent.type(area, "x");
    expect((save as HTMLButtonElement).disabled).toBe(false);
  });

  it("takes at most 500 characters", async () => {
    await shown(ACT());
    const area = await openForm();
    await userEvent.type(area, "x".repeat(520));
    expect(area.value).toHaveLength(500);
  });

  it("sends the trimmed reason, then shows the row with its reason, says it and moves the focus", async () => {
    const after = acting(
      [COMPANY_Q],
      [
        link(1, "Zz first", { decision: decided("not_needed", "Because.") }),
        ...ROW_LINKS().slice(1),
      ],
    );
    apiMock.put.mockResolvedValue(after);
    await shown(ACT());
    const area = await openForm();
    await userEvent.type(area, "  Because.  ");
    await userEvent.click(
      within(rowOf("Zz first")).getByRole("button", { name: "Save" }),
    );
    expect(apiMock.put).toHaveBeenCalledWith(decisionUrl(1), {
      state: "not_needed",
      reason: "Because.",
    });
    expect(getsOf()).toBe(1);
    const aside = screen.getByTestId("leads-to-set-aside");
    expect(within(aside).getByText("Not needed: Because.")).toBeTruthy();
    expect(screen.queryByLabelText("Why is it not needed?")).toBeNull();
    expect(statusText()).toBe("Zz first set aside as not needed.");
    expect(document.activeElement).toBe(
      within(aside).getByRole("button", { name: "Bring back" }),
    );
  });

  it.each([
    ["Escape in the text area", "escape"],
    ["Cancel", "cancel"],
  ])(
    "%s closes the form, drops nothing else and gives the focus to Not needed",
    async (_n, how) => {
      await shown(ACT());
      const area = await openForm();
      await userEvent.type(area, "abc");
      if (how === "escape") await userEvent.keyboard("{Escape}");
      else
        await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
      expect(screen.queryByLabelText("Why is it not needed?")).toBeNull();
      expect(document.activeElement).toBe(inRow("Zz first", "Not needed"));
      expect(apiMock.put).not.toHaveBeenCalled();
      const again = await openForm();
      expect(again.value).toBe("");
    },
  );

  it("keeps one form at a time and drops the text of the one it closes", async () => {
    await shown(ACT());
    const first = await openForm("Zz first");
    await userEvent.type(first, "abc");
    await userEvent.click(inRow("Zz second", "Not needed"));
    const areas = screen.getAllByLabelText("Why is it not needed?");
    expect(areas).toHaveLength(1);
    expect(
      within(rowOf("Zz second")).getByLabelText("Why is it not needed?"),
    ).toBe(areas[0]);
    expect((areas[0] as HTMLTextAreaElement).value).toBe("");
    await userEvent.click(inRow("Zz first", "Not needed"));
    expect(
      (screen.getByLabelText("Why is it not needed?") as HTMLTextAreaElement)
        .value,
    ).toBe("");
  });

  it("drops a form whose row leaves and comes back, text included", async () => {
    apiMock.put.mockResolvedValue({});
    await shown(ACT());
    const area = await openForm();
    await userEvent.type(area, "abc");
    apiMock.get.mockResolvedValue(
      acting([COMPANY_Q], [link(1, "Zz first", NO), ...ROW_LINKS().slice(1)]),
    );
    await userEvent.click(answerButton("Yes"));
    expect(screen.queryByText("Zz first")).toBeNull();
    expect(screen.queryByLabelText("Why is it not needed?")).toBeNull();
    apiMock.get.mockResolvedValue(ACT());
    await userEvent.click(answerButton("No"));
    expect(screen.getByText("Zz first")).toBeTruthy();
    expect(screen.queryByLabelText("Why is it not needed?")).toBeNull();
  });

  it("keeps the form and its text after a refusal, and gives the focus back to Save", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    const area = await openForm();
    await userEvent.type(area, "Because");
    await userEvent.click(
      within(rowOf("Zz first")).getByRole("button", { name: "Save" }),
    );
    expect(area.disabled).toBe(true);
    blurAway();
    await act(async () =>
      write.reject(refusal("reason_required", "A reason is required.")),
    );
    await settled();
    expect(toastMock.error).toHaveBeenCalledWith("A reason is required.");
    expect(getsOf()).toBe(1);
    const kept = screen.getByLabelText(
      "Why is it not needed?",
    ) as HTMLTextAreaElement;
    expect(kept.value).toBe("Because");
    expect(kept.disabled).toBe(false);
    expect(document.activeElement).toBe(
      within(rowOf("Zz first")).getByRole("button", { name: "Save" }),
    );
  });

  it("keeps the form after a failure of Save", async () => {
    apiMock.put.mockRejectedValue(new ApiError("Boom", 500, undefined));
    await shown(ACT());
    const area = await openForm();
    await userEvent.type(area, "Because");
    await userEvent.click(
      within(rowOf("Zz first")).getByRole("button", { name: "Save" }),
    );
    expect(toastMock.error).toHaveBeenCalledWith(NOT_DECIDED);
    expect(
      (screen.getByLabelText("Why is it not needed?") as HTMLTextAreaElement)
        .value,
    ).toBe("Because");
  });
});

describe("Bring back", () => {
  it("sends the DELETE, draws the row in its group, says it and moves the focus to Later", async () => {
    apiMock.delete.mockResolvedValue(ACT());
    await shown(firstLater());
    await userEvent.click(screen.getByRole("button", { name: "Bring back" }));
    expect(apiMock.delete).toHaveBeenCalledTimes(1);
    expect(apiMock.delete).toHaveBeenCalledWith(decisionUrl(1));
    expect(getsOf()).toBe(1);
    expect(screen.queryByTestId("leads-to-set-aside")).toBeNull();
    expect(
      within(screen.getByTestId("leads-to-suggested")).getByText("Zz first"),
    ).toBeTruthy();
    expect(statusText()).toBe("Zz first brought back.");
    expect(document.activeElement).toBe(inRow("Zz first", "Later"));
  });

  it("moves the focus to the title when the link is not drawn again", async () => {
    const hidden = acting(
      [COMPANY_Q],
      [link(1, "Zz first", NO), ...ROW_LINKS().slice(1)],
    );
    apiMock.delete.mockResolvedValue(hidden);
    await shown(firstLater());
    await userEvent.click(screen.getByRole("button", { name: "Bring back" }));
    expect(screen.queryByText("Zz first")).toBeNull();
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: TITLE }),
    );
  });

  it("moves the focus to the title when the read no longer allows the actions", async () => {
    apiMock.delete.mockResolvedValue(
      acting([COMPANY_Q], ROW_LINKS(), { can_act: false }),
    );
    await shown(firstLater());
    await userEvent.click(screen.getByRole("button", { name: "Bring back" }));
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: TITLE }),
    );
  });

  it("gives the focus back to Bring back after a failure", async () => {
    const write = deferred<unknown>();
    apiMock.delete.mockReturnValue(write.promise);
    await shown(firstLater());
    await userEvent.click(screen.getByRole("button", { name: "Bring back" }));
    blurAway();
    await act(async () => write.reject(new Error("offline")));
    await settled();
    expect(toastMock.error).toHaveBeenCalledWith(NOT_DECIDED);
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Bring back" }),
    );
  });
});

describe("what a write answers, and what refuses it", () => {
  it("reads again once when the body of a decision is not the read", async () => {
    apiMock.put.mockResolvedValue({ nope: true });
    await shown(ACT());
    apiMock.get.mockResolvedValue(firstLater());
    await userEvent.click(inRow("Zz first", "Later"));
    expect(getsOf()).toBe(2);
    expect(screen.getByTestId("leads-to-set-aside")).toBeTruthy();
    expect(toastMock.error).not.toHaveBeenCalled();
  });

  it("keeps what is drawn when the body is wrong and the read again fails", async () => {
    apiMock.put.mockResolvedValue({ nope: true });
    await shown(ACT());
    apiMock.get.mockRejectedValue(new Error("offline"));
    await userEvent.click(inRow("Zz first", "Later"));
    expect(getsOf()).toBe(2);
    expect(screen.getByTestId("leads-to-suggested")).toBeTruthy();
  });

  it.each([
    ["practice_closed", "This practice is closed."],
    ["link_not_available", "This link is no longer offered."],
  ])("a 409 %s shows its sentence and reads again", async (code, message) => {
    apiMock.put.mockRejectedValue(refusal(code, message));
    await shown(ACT());
    apiMock.get.mockResolvedValue(
      acting([COMPANY_Q], ROW_LINKS(), { closed: true }),
    );
    await userEvent.click(inRow("Zz first", "Later"));
    expect(toastMock.error).toHaveBeenCalledTimes(1);
    expect(toastMock.error).toHaveBeenCalledWith(message);
    expect(getsOf()).toBe(2);
    expect(screen.getByTestId("leads-to-closed")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Later" })).toBeNull();
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: TITLE }),
    );
  });

  it.each([
    ["practice_closed", "This practice is closed."],
    ["link_not_available", "This link is no longer offered."],
  ])(
    "a 409 %s whose read again still draws Later gives it the focus",
    async (code, message) => {
      const write = deferred<unknown>();
      apiMock.put.mockReturnValue(write.promise);
      await shown(ACT());
      apiMock.get.mockResolvedValue(ACT());
      await userEvent.click(inRow("Zz first", "Later"));
      blurAway();
      await act(async () => write.reject(refusal(code, message)));
      await settled();
      expect(getsOf()).toBe(2);
      expect(document.activeElement).toBe(inRow("Zz first", "Later"));
    },
  );

  it("a 409 practice_closed after Later, read again as closed, gives the focus to the title", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    apiMock.get.mockResolvedValue(
      acting([COMPANY_Q], ROW_LINKS(), { closed: true }),
    );
    await userEvent.click(inRow("Zz first", "Later"));
    blurAway();
    await act(async () =>
      write.reject(refusal("practice_closed", "This practice is closed.")),
    );
    await settled();
    expect(screen.getByTestId("leads-to-closed")).toBeTruthy();
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: TITLE }),
    );
  });

  it("a 409 link_not_available after Save of Not needed, read again without the link, gives the focus to the title", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    await userEvent.click(inRow("Zz first", "Not needed"));
    await userEvent.type(
      screen.getByLabelText("Why is it not needed?"),
      "Because",
    );
    apiMock.get.mockResolvedValue(
      acting([COMPANY_Q], [link(2, "Zz second", WAITS)]),
    );
    await userEvent.click(
      within(rowOf("Zz first")).getByRole("button", { name: "Save" }),
    );
    blurAway();
    await act(async () =>
      write.reject(
        refusal("link_not_available", "This link is no longer offered."),
      ),
    );
    await settled();
    expect(screen.queryByText("Zz first")).toBeNull();
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: TITLE }),
    );
  });

  it("a decision whose body does not parse, read again as decided, shows the row in Set aside and gives the focus to the title", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    apiMock.get.mockResolvedValue(firstLater());
    await userEvent.click(inRow("Zz first", "Later"));
    blurAway();
    await act(async () => write.resolve({ nope: true }));
    await settled();
    expect(
      within(screen.getByTestId("leads-to-set-aside")).getByText("Zz first"),
    ).toBeTruthy();
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: TITLE }),
    );
  });

  it("a saved Later whose answer says the link no longer applies draws the row nowhere and gives the focus to the title", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    await userEvent.click(inRow("Zz first", "Later"));
    blurAway();
    await act(async () =>
      write.resolve(
        acting(
          [COMPANY_Q],
          [
            link(1, "Zz first", { ...NO, decision: decided("later") }),
            ...ROW_LINKS().slice(1),
          ],
        ),
      ),
    );
    await settled();
    expect(screen.queryByText("Zz first")).toBeNull();
    expect(screen.queryByTestId("leads-to-set-aside")).toBeNull();
    expect(screen.queryByRole("button", { name: "Bring back" })).toBeNull();
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: TITLE }),
    );
  });

  it("an answer whose button is not drawn after the read again gives the focus to the title", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(SIMPLE);
    apiMock.get.mockResolvedValue(readOf([], [link(1, "Zz first")]));
    await userEvent.click(answerButton("Yes"));
    blurAway();
    await act(async () => write.resolve({}));
    await settled();
    expect(screen.queryByRole("button", { name: "Yes" })).toBeNull();
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: TITLE }),
    );
  });

  it("does not take the focus from a button outside the block that was disabled meanwhile", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    apiMock.get.mockResolvedValue(
      acting([COMPANY_Q], ROW_LINKS(), { closed: true }),
    );
    await userEvent.click(inRow("Zz first", "Later"));
    const outside = screen.getByRole("button", {
      name: "Elsewhere",
    }) as HTMLButtonElement;
    outside.focus();
    outside.disabled = true;
    expect(document.activeElement).toBe(outside);
    await act(async () =>
      write.reject(refusal("practice_closed", "This practice is closed.")),
    );
    await settled();
    expect(screen.queryByRole("button", { name: "Later" })).toBeNull();
    expect(document.activeElement).toBe(outside);
    expect(document.activeElement).not.toBe(
      screen.getByRole("heading", { name: TITLE }),
    );
  });

  it("does not move the focus to the title when the person put it elsewhere meanwhile", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    apiMock.get.mockResolvedValue(
      acting([COMPANY_Q], ROW_LINKS(), { closed: true }),
    );
    await userEvent.click(inRow("Zz first", "Later"));
    const elsewhere = screen.getByRole("button", { name: "Elsewhere" });
    elsewhere.focus();
    await act(async () =>
      write.reject(refusal("practice_closed", "This practice is closed.")),
    );
    await settled();
    expect(screen.queryByRole("button", { name: "Later" })).toBeNull();
    expect(document.activeElement).toBe(elsewhere);
  });

  it("a 409 reason_required shows its sentence and does not read again", async () => {
    apiMock.put.mockRejectedValue(
      refusal("reason_required", "A reason is required."),
    );
    await shown(ACT());
    await userEvent.click(inRow("Zz first", "Later"));
    expect(toastMock.error).toHaveBeenCalledWith("A reason is required.");
    expect(getsOf()).toBe(1);
    expect(inRow("Zz first", "Later").disabled).toBe(false);
  });

  it.each([
    ["a 500", new ApiError("Boom", 500, undefined)],
    ["a network error", new Error("offline")],
  ])("%s shows the generic sentence of a decision", async (_name, error) => {
    apiMock.put.mockRejectedValue(error);
    await shown(ACT());
    await userEvent.click(inRow("Zz first", "Later"));
    expect(toastMock.error).toHaveBeenCalledTimes(1);
    expect(toastMock.error).toHaveBeenCalledWith(NOT_DECIDED);
    expect(getsOf()).toBe(1);
  });

  it("gives the focus back to Later after a refusal", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    await userEvent.click(inRow("Zz first", "Later"));
    blurAway();
    await act(async () => write.reject(new Error("offline")));
    await settled();
    expect(document.activeElement).toBe(inRow("Zz first", "Later"));
  });

  it("leaves the focus on the pressed control after a refusal when the focus stayed on it", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    await userEvent.click(inRow("Zz first", "Later"));
    const pressed = inRow("Zz first", "Later");
    expect(document.activeElement).toBe(pressed);
    await act(async () => write.reject(new Error("offline")));
    await settled();
    expect(pressed.disabled).toBe(false);
    expect(document.activeElement).toBe(pressed);
  });
});

describe("the focus after an answer", () => {
  const CLOSED_READ = () => ({ ...SIMPLE, closed: true, can_act: false });
  const answerThenRead = async (read: unknown, blur: boolean) => {
    const put = deferred<unknown>();
    const get = deferred<unknown>();
    apiMock.put.mockReturnValue(put.promise);
    await shown(SIMPLE);
    apiMock.get.mockReturnValue(get.promise);
    await userEvent.click(answerButton("Yes"));
    const pressed = answerButton("Yes");
    if (blur) {
      blurAway();
      expect(document.activeElement).toBe(document.body);
    } else {
      expect(document.activeElement).toBe(pressed);
    }
    await act(async () => put.resolve({}));
    await act(async () => get.resolve(read));
    await settled();
    return pressed;
  };

  it("stays on the pressed answer when it is drawn and enabled and the focus was lost", async () => {
    const pressed = await answerThenRead(SIMPLE, true);
    expect(pressed.disabled).toBe(false);
    expect(document.activeElement).toBe(pressed);
  });

  it("is left alone on the pressed answer when it is drawn and enabled and the focus stayed on it", async () => {
    const pressed = await answerThenRead(SIMPLE, false);
    expect(pressed.disabled).toBe(false);
    expect(document.activeElement).toBe(pressed);
  });

  it("goes to the title when the read says closed and the focus was lost: the answer is drawn but disabled", async () => {
    const pressed = await answerThenRead(CLOSED_READ(), true);
    expect(pressed.disabled).toBe(true);
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: TITLE }),
    );
  });

  it("goes to the title when the read says closed and the focus stayed on the answer, now disabled", async () => {
    const pressed = await answerThenRead(CLOSED_READ(), false);
    expect(pressed.disabled).toBe(true);
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: TITLE }),
    );
  });
});

describe("one write at a time, for answers and decisions together", () => {
  it("a decision pressed while an answer is in flight sends nothing", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    await userEvent.click(answerButton("Yes"));
    expect(inRow("Zz first", "Later").disabled).toBe(true);
    expect(inRow("Zz second", "Not needed").disabled).toBe(true);
    await userEvent.click(inRow("Zz first", "Later"));
    expect(apiMock.put).toHaveBeenCalledTimes(1);
    await act(async () => write.resolve({}));
    await settled();
  });

  it("an answer pressed while a decision is in flight sends nothing, the form is disabled too", async () => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    const area = await (async () => {
      await userEvent.click(inRow("Zz second", "Not needed"));
      return screen.getByLabelText(
        "Why is it not needed?",
      ) as HTMLTextAreaElement;
    })();
    await userEvent.type(area, "x");
    await userEvent.click(inRow("Zz first", "Later"));
    expect(answerButton("Yes").disabled).toBe(true);
    expect(area.disabled).toBe(true);
    expect(
      (
        within(rowOf("Zz second")).getByRole("button", {
          name: "Save",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    expect(
      (screen.getByRole("button", { name: "Cancel" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    await userEvent.click(answerButton("Yes"));
    expect(apiMock.put).toHaveBeenCalledTimes(1);
    await act(async () => write.resolve(firstLater()));
    await settled();
  });

  it.each([
    ["a decision then an answer", true],
    ["an answer then a decision", false],
  ])(
    "two presses in the same tick, %s, send one request",
    async (_n, decisionFirst) => {
      const write = deferred<unknown>();
      apiMock.put.mockReturnValue(write.promise);
      await shown(ACT());
      const later = inRow("Zz first", "Later");
      const yes = answerButton("Yes");
      await act(async () => {
        if (decisionFirst) {
          later.click();
          yes.click();
        } else {
          yes.click();
          later.click();
        }
      });
      expect(apiMock.put).toHaveBeenCalledTimes(1);
      await act(async () => write.resolve({}));
      await settled();
    },
  );
});

describe("a practiceId that changes, or an unmount, with a decision write in flight", () => {
  const READ_11 = acting([PERSON_Q], [link(5, "Zz eleven")]);

  async function tenWithADecisionInFlightThenEleven() {
    const write = deferred<unknown>();
    apiMock.get.mockResolvedValueOnce(ACT());
    apiMock.put.mockReturnValue(write.promise);
    const view = render(<PracticeLeadsTo practiceId={10} canEdit cockpit />);
    await screen.findByText("Zz first");
    await userEvent.click(inRow("Zz first", "Later"));
    apiMock.get.mockResolvedValueOnce(READ_11);
    view.rerender(<PracticeLeadsTo practiceId={11} canEdit cockpit />);
    await screen.findByText("Zz eleven");
    return write;
  }

  it.each([
    ["resolves", true],
    ["is refused", false],
  ])(
    "a write that %s after the change draws, reads and says nothing",
    async (_n, ok) => {
      const write = await tenWithADecisionInFlightThenEleven();
      expect(screen.queryByText("Zz first")).toBeNull();
      await act(async () => {
        if (ok) write.resolve(firstLater());
        else write.reject(refusal("practice_closed", CLOSED));
      });
      await settled();
      expect(screen.getByText("Zz eleven")).toBeTruthy();
      expect(screen.queryByText("Zz first")).toBeNull();
      expect(screen.queryByTestId("leads-to-set-aside")).toBeNull();
      expect(getUrls()).toEqual([URL, URL_11]);
      expect(toastMock.error).not.toHaveBeenCalled();
      expect(statusText()).toBe("");
      expect(inRow("Zz eleven", "Later").disabled).toBe(false);
    },
  );

  it("the next press writes to the new practice", async () => {
    await tenWithADecisionInFlightThenEleven();
    apiMock.put.mockReset();
    apiMock.put.mockResolvedValue(READ_11);
    await userEvent.click(inRow("Zz eleven", "Later"));
    expect(apiMock.put).toHaveBeenCalledWith(decisionUrl(5, 11), {
      state: "later",
    });
  });

  it.each([
    ["resolves", true],
    ["is refused", false],
  ])(
    "an unmount with the decision write in flight that %s: nothing",
    async (_n, ok) => {
      const write = deferred<unknown>();
      apiMock.put.mockReturnValue(write.promise);
      const view = await shown(ACT());
      await userEvent.click(inRow("Zz first", "Later"));
      view.unmount();
      await act(async () => {
        if (ok) write.resolve(firstLater());
        else write.reject(refusal("practice_closed", CLOSED));
      });
      await settled();
      expect(getsOf()).toBe(1);
      expect(toastMock.error).not.toHaveBeenCalled();
    },
  );
});

describe("the sentence after an answer, with links set aside", () => {
  it("counts what is drawn and names the links set aside", async () => {
    apiMock.put.mockResolvedValue({});
    await shown(SIMPLE);
    apiMock.get.mockResolvedValue(
      acting(
        [stored("yes", "confirmed")],
        [
          link(1, "Zz first", { decision: decided("later") }),
          link(2, "Zz second", WAITS),
          link(3, "Zz hidden", { ...NO, decision: decided("later") }),
        ],
      ),
    );
    await userEvent.click(answerButton("Yes"));
    expect(statusText()).toBe(
      "0 suggested, 1 depending on an answer, 1 not relevant, 1 set aside.",
    );
  });

  it("counts a link that depends on an answer and has no decision", async () => {
    apiMock.put.mockResolvedValue({});
    await shown(SIMPLE);
    apiMock.get.mockResolvedValue(
      acting(
        [stored("yes", "confirmed")],
        [link(1, "Zz first"), link(2, "Zz second", WAITS)],
      ),
    );
    await userEvent.click(answerButton("Yes"));
    expect(statusText()).toBe(
      "1 suggested, 1 depending on an answer, 0 not relevant.",
    );
  });

  it("keeps the first sentence when nothing is set aside", async () => {
    apiMock.put.mockResolvedValue({});
    await shown(SIMPLE);
    apiMock.get.mockResolvedValue(
      acting([stored("yes", "confirmed")], [link(1, "Zz first")]),
    );
    await userEvent.click(answerButton("Yes"));
    expect(statusText()).toBe(
      "1 suggested, 0 depending on an answer, 0 not relevant.",
    );
  });
});

describe("every control of the block is disabled while a write is in flight", () => {
  const MIXED = () =>
    acting(
      [COMPANY_Q],
      [
        link(1, "Zz first", { decision: decided("later") }),
        link(2, "Zz second", WAITS),
      ],
    );
  const controlsOfBlock = () =>
    within(screen.getByTestId("practice-leads-to")).getAllByRole("button");
  const names = () => controlsOfBlock().map((b) => b.textContent);

  async function withTheFormOpen() {
    await shown(MIXED());
    await userEvent.click(inRow("Zz second", "Not needed"));
    const area = screen.getByLabelText(
      "Why is it not needed?",
    ) as HTMLTextAreaElement;
    await userEvent.type(area, "Because");
    return area;
  }

  function expectEverything(disabled: boolean, area: HTMLTextAreaElement) {
    expect(names()).toEqual(
      expect.arrayContaining([
        "Yes",
        "No",
        "Bring back",
        "Later",
        "Not needed",
        "Save",
        "Cancel",
      ]),
    );
    for (const control of controlsOfBlock()) {
      if (disabled) expect(control).toBeDisabled();
      else expect(control).toBeEnabled();
    }
    if (disabled) expect(area).toBeDisabled();
    else expect(area).toBeEnabled();
  }

  it.each([
    ["an answer", "answer"],
    ["a decision", "decision"],
  ])("with %s in flight, then enabled again when it ends", async (_n, kind) => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    apiMock.delete.mockReturnValue(write.promise);
    const area = await withTheFormOpen();
    expectEverything(false, area);
    if (kind === "answer") await userEvent.click(answerButton("Yes"));
    else
      await userEvent.click(screen.getByRole("button", { name: "Bring back" }));
    expectEverything(true, area);
    apiMock.get.mockResolvedValue(MIXED());
    await act(async () => write.resolve(MIXED()));
    await settled();
    expectEverything(false, area);
  });
});

describe("what a screen reader is told about the actions", () => {
  const TWO = () =>
    acting(
      [COMPANY_Q],
      [
        link(1, "Zz first", { decision: decided("later") }),
        link(2, "Zz second"),
        link(3, "Zz third", WAITS),
      ],
    );

  it("each action is described by the label of its own row", async () => {
    await shown(TWO());
    expect(inRow("Zz first", "Bring back")).toHaveAccessibleDescription(
      "Zz first",
    );
    for (const name of ["Later", "Not needed"]) {
      expect(inRow("Zz second", name)).toHaveAccessibleDescription("Zz second");
      expect(inRow("Zz third", name)).toHaveAccessibleDescription("Zz third");
    }
  });

  it("Not needed says whether its form is open, for its own row only", async () => {
    await shown(TWO());
    const second = () => inRow("Zz second", "Not needed");
    const third = () => inRow("Zz third", "Not needed");
    expect(second()).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(second());
    expect(second()).toHaveAttribute("aria-expanded", "true");
    expect(third()).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(second()).toHaveAttribute("aria-expanded", "false");
    expect(third()).toHaveAttribute("aria-expanded", "false");
  });
});

// ---- The focus model: three triggers and nothing else (rows 16 to 25) -----------------------

describe("who moves the focus: the form of Not needed", () => {
  const DIR = "src/app/(workspace)/process/[id]/";
  const BOTH_WAIT = () =>
    acting(
      [COMPANY_Q],
      [link(1, "Zz first", WAITS), link(2, "Zz second", WAITS)],
    );
  const areaIn = (label: string) =>
    within(rowOf(label)).getByLabelText(
      "Why is it not needed?",
    ) as HTMLTextAreaElement;

  /** Opens the form on "Zz first", types, then watches the text area's focus from here on. */
  const withFormOpen = async (
    run: (spy: ReturnType<typeof vi.spyOn>) => Promise<void>,
  ) => {
    const spy = vi.spyOn(HTMLTextAreaElement.prototype, "focus");
    try {
      await shown(ACT());
      await userEvent.click(inRow("Zz first", "Not needed"));
      await userEvent.type(areaIn("Zz first"), "abc");
      spy.mockClear();
      await run(spy);
    } finally {
      spy.mockRestore();
    }
  };

  /** An answer is pressed with the form open; the read moves the row to the other group. */
  const answerMovingTheRow = async (
    while_: () => void,
    read: unknown = BOTH_WAIT(),
  ) => {
    const put = deferred<unknown>();
    const get = deferred<unknown>();
    apiMock.put.mockReturnValue(put.promise);
    apiMock.get.mockReturnValue(get.promise);
    await userEvent.click(answerButton("Yes"));
    while_();
    await act(async () => put.resolve({}));
    await act(async () => get.resolve(read));
    await settled();
  };

  it.each([
    ["", false],
    [" under StrictMode", true],
  ])(
    "row 16: Not needed on a closed form puts the focus in its text area, once%s",
    async (_name, strict) => {
      const spy = vi.spyOn(HTMLTextAreaElement.prototype, "focus");
      try {
        await shown(ACT(), { strict });
        await userEvent.click(inRow("Zz first", "Not needed"));
        expect(document.activeElement).toBe(areaIn("Zz first"));
        expect(spy).toHaveBeenCalledTimes(1);
      } finally {
        spy.mockRestore();
      }
    },
  );

  it("row 19: a form drawn again in the other group keeps its text and does not take the focus", async () => {
    await withFormOpen(async (spy) => {
      await answerMovingTheRow(() => {});
      const waiting = screen.getByTestId("leads-to-waiting");
      expect(
        within(waiting).getByLabelText("Why is it not needed?"),
      ).toBeTruthy();
      expect(areaIn("Zz first").value).toBe("abc");
      expect(document.activeElement).toBe(answerButton("Yes"));
      expect(spy).not.toHaveBeenCalled();
    });
  });

  it("row 20: it does not take the focus from an enabled element outside the block", async () => {
    await withFormOpen(async (spy) => {
      const elsewhere = screen.getByRole("button", { name: "Elsewhere" });
      await answerMovingTheRow(() => elsewhere.focus());
      expect(areaIn("Zz first").value).toBe("abc");
      expect(document.activeElement).toBe(elsewhere);
      expect(spy).not.toHaveBeenCalled();
    });
  });

  it("row 21: with the focus lost, the pressed answer takes it and not the text area", async () => {
    await withFormOpen(async (spy) => {
      await answerMovingTheRow(() => blurAway());
      expect(areaIn("Zz first").value).toBe("abc");
      expect(document.activeElement).toBe(answerButton("Yes"));
      expect(spy).not.toHaveBeenCalled();
    });
  });

  it("row 22: Later on another row leaves the open form with its text and its focus alone", async () => {
    await withFormOpen(async (spy) => {
      const put = deferred<unknown>();
      apiMock.put.mockReturnValue(put.promise);
      await userEvent.click(inRow("Zz second", "Later"));
      await act(async () =>
        put.resolve(
          acting(
            [COMPANY_Q],
            [
              link(1, "Zz first"),
              link(2, "Zz second", {
                ...WAITS,
                decision: decided("later"),
              }),
            ],
          ),
        ),
      );
      await settled();
      expect(areaIn("Zz first").value).toBe("abc");
      expect(document.activeElement).toBe(
        within(rowOf("Zz second")).getByRole("button", { name: "Bring back" }),
      );
      expect(spy).not.toHaveBeenCalled();
    });
  });

  it("row 23: a read that says closed draws no form and gives the focus to the title", async () => {
    await withFormOpen(async (spy) => {
      await answerMovingTheRow(
        () => {},
        acting([COMPANY_Q], ROW_LINKS(), { closed: true, can_act: false }),
      );
      expect(screen.queryByLabelText("Why is it not needed?")).toBeNull();
      expect(document.activeElement).toBe(
        screen.getByRole("heading", { name: TITLE }),
      );
      expect(spy).not.toHaveBeenCalled();
    });
  });

  it("row 24: Not needed on another row moves the one form there and focuses its text area", async () => {
    await withFormOpen(async () => {
      await userEvent.click(inRow("Zz second", "Not needed"));
      expect(screen.getAllByLabelText("Why is it not needed?")).toHaveLength(1);
      expect(document.activeElement).toBe(areaIn("Zz second"));
    });
  });

  it("row 25: Not needed on a row whose form is open moves nothing", async () => {
    await withFormOpen(async (spy) => {
      const button = inRow("Zz first", "Not needed");
      await userEvent.click(button);
      expect(document.activeElement).toBe(button);
      expect(areaIn("Zz first").value).toBe("abc");
      expect(spy).not.toHaveBeenCalled();
    });
  });

  it("row 25, later: a press on an open form leaves no request behind for a form drawn again", async () => {
    await withFormOpen(async (spy) => {
      await userEvent.click(inRow("Zz first", "Not needed"));
      await answerMovingTheRow(() => blurAway());
      expect(areaIn("Zz first").value).toBe("abc");
      expect(document.activeElement).toBe(answerButton("Yes"));
      expect(spy).not.toHaveBeenCalled();
    });
  });

  it("guard: exactly four places in the two sources call focus", () => {
    const callsOf = (file: string) =>
      readFileSync(`${DIR}${file}`, "utf8")
        .split("\n")
        .filter((line) => line.includes(".focus(")).length;
    expect(callsOf("PracticeLeadsTo.tsx")).toBe(3);
    expect(callsOf("PracticeLeadsToLinks.tsx")).toBe(1);
    expect(readFileSync(`${DIR}PracticeLeadsToLinks.tsx`, "utf8")).toContain(
      "if (asked.current()) area.current?.focus();",
    );
  });

  it("Escape in the text area does not reach the document", async () => {
    const onDocument = vi.fn();
    document.addEventListener("keydown", onDocument);
    try {
      await shown(ACT());
      await userEvent.click(inRow("Zz first", "Not needed"));
      await userEvent.keyboard("{Escape}");
      expect(screen.queryByLabelText("Why is it not needed?")).toBeNull();
      expect(onDocument).not.toHaveBeenCalled();
    } finally {
      document.removeEventListener("keydown", onDocument);
    }
  });
});

describe("the focus after a write, and what outlives a write", () => {
  it("the target of a write is used once: a later render does not take the focus back", async () => {
    apiMock.put.mockResolvedValue({});
    const view = await shown(SIMPLE);
    apiMock.get.mockResolvedValue(SIMPLE);
    await userEvent.click(answerButton("Yes"));
    blurAway();
    expect(document.activeElement).toBe(document.body);
    const again = (cockpit: boolean) => (
      <>
        <PracticeLeadsTo practiceId={10} canEdit cockpit={cockpit} />
        <button type="button">Elsewhere</button>
      </>
    );
    view.rerender(again(true));
    await settled();
    expect(document.activeElement).toBe(document.body);
  });

  it("an older read that answers after a decision is not drawn over it", async () => {
    const g11 = deferred<unknown>();
    const g10 = deferred<unknown>();
    apiMock.get
      .mockResolvedValueOnce(ACT())
      .mockReturnValueOnce(g11.promise)
      .mockReturnValueOnce(g10.promise);
    apiMock.put.mockResolvedValue(firstLater());
    const block10 = (id: number) => (
      <PracticeLeadsTo practiceId={id} canEdit cockpit={false} />
    );
    const view = render(block10(10));
    await screen.findByText("Zz first");
    view.rerender(block10(11));
    view.rerender(block10(10));
    await userEvent.click(inRow("Zz first", "Later"));
    expect(statusText()).toBe("Zz first set aside for later.");
    await act(async () =>
      g11.resolve(acting([PERSON_Q], [link(5, "Zz eleven")])),
    );
    await act(async () => g10.resolve(ACT()));
    await settled();
    expect(screen.queryByText("Zz eleven")).toBeNull();
    expect(
      within(screen.getByTestId("leads-to-set-aside")).getByText("Zz first"),
    ).toBeTruthy();
    expect(screen.queryByTestId("leads-to-suggested")).toBeNull();
    expect(statusText()).toBe("Zz first set aside for later.");
  });

  it("pins the hook that gives the focus back: a layout effect, which runs in the commit and leaves no gap for a press", () => {
    const source = readFileSync(
      "src/app/(workspace)/process/[id]/PracticeLeadsTo.tsx",
      "utf8",
    );
    expect(source).toContain(
      "useLayoutEffect(() => {\n    if (busy || refocus.current === null) return;",
    );
  });

  it("a press in the gap before the effects of the last write have run keeps its own target", async () => {
    const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
    const put1 = deferred<unknown>();
    const put2 = deferred<unknown>();
    apiMock.put
      .mockReturnValueOnce(put1.promise)
      .mockReturnValueOnce(put2.promise);
    await shown(ACT());
    env.IS_REACT_ACT_ENVIRONMENT = false;
    let pressed = false;
    const watcher = new MutationObserver(() => {
      if (pressed || screen.queryByTestId("leads-to-set-aside") === null)
        return;
      pressed = true;
      inRow("Zz second", "Later").click();
    });
    try {
      watcher.observe(document.body, { childList: true, subtree: true });
      inRow("Zz first", "Later").click();
      put1.resolve(firstLater());
      await waitFor(() => expect(apiMock.put).toHaveBeenCalledTimes(2));
      expect(pressed).toBe(true);
      blurAway();
      put2.reject(new ApiError("Boom", 500, undefined));
      await waitFor(() =>
        expect(toastMock.error).toHaveBeenCalledWith(NOT_DECIDED),
      );
      await waitFor(() =>
        expect(document.activeElement).toBe(inRow("Zz second", "Later")),
      );
    } finally {
      watcher.disconnect();
      env.IS_REACT_ACT_ENVIRONMENT = true;
    }
  });
});

describe("a 403 on a decision", () => {
  const FORBIDDEN_SENTENCE = "You cannot make this decision on this practice.";
  const cannotAct = () => acting([COMPANY_Q], ROW_LINKS(), { can_act: false });

  it.each([
    ["Later", "put", () => ACT(), "Later"],
    ["Bring back", "delete", () => firstLater(), "Bring back"],
  ])(
    "after %s says it, reads again, and draws no action when the read says the person cannot act",
    async (_name, verb, first, button) => {
      const write = apiMock[verb as "put" | "delete"];
      write.mockRejectedValue(new ApiError("Forbidden", 403, FORBIDDEN));
      await shown(first());
      apiMock.get.mockResolvedValue(cannotAct());
      await userEvent.click(
        button === "Later"
          ? inRow("Zz first", "Later")
          : screen.getByRole("button", { name: "Bring back" }),
      );
      expect(toastMock.error).toHaveBeenCalledTimes(1);
      expect(toastMock.error).toHaveBeenCalledWith(FORBIDDEN_SENTENCE);
      expect(getsOf()).toBe(2);
      expect(screen.queryByRole("button", { name: "Later" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Bring back" })).toBeNull();
      expect(document.activeElement).toBe(
        screen.getByRole("heading", { name: TITLE }),
      );
    },
  );

  const pressLaterThenRefuse = async (again: () => Promise<unknown>) => {
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    apiMock.get.mockImplementation(again);
    await userEvent.click(inRow("Zz first", "Later"));
    blurAway();
    await act(async () =>
      write.reject(new ApiError("Forbidden", 403, FORBIDDEN)),
    );
    await settled();
  };

  it("after a 403 a read-again that still lets the person act keeps the actions, and the pressed control takes a lost focus", async () => {
    await pressLaterThenRefuse(async () => ACT());
    expect(toastMock.error).toHaveBeenCalledTimes(1);
    expect(toastMock.error).toHaveBeenCalledWith(FORBIDDEN_SENTENCE);
    expect(getsOf()).toBe(2);
    expect(inRow("Zz first", "Later")).toBeTruthy();
    expect(inRow("Zz first", "Not needed")).toBeTruthy();
    expect(document.activeElement).toBe(inRow("Zz first", "Later"));
    expect(statusText()).toBe(
      "1 suggested, 1 depending on an answer, 0 not relevant.",
    );
  });

  it("after a 403 a read-again that fails keeps what is drawn", async () => {
    await pressLaterThenRefuse(async () => {
      throw new Error("offline");
    });
    expect(toastMock.error).toHaveBeenCalledTimes(1);
    expect(toastMock.error).toHaveBeenCalledWith(FORBIDDEN_SENTENCE);
    expect(getsOf()).toBe(2);
    const suggested = within(screen.getByTestId("leads-to-suggested"));
    expect(suggested.getByText("Zz first")).toBeTruthy();
    expect(inRow("Zz first", "Later")).toBeTruthy();
    expect(inRow("Zz first", "Not needed")).toBeTruthy();
    expect(document.activeElement).toBe(inRow("Zz first", "Later"));
  });

  it("an answer refused with a 403 keeps its own sentence and does not read again", async () => {
    apiMock.put.mockRejectedValue(
      new ApiError("Forbidden", 403, { detail: "No." }),
    );
    await shown(SIMPLE);
    await userEvent.click(answerButton("Yes"));
    expect(toastMock.error).toHaveBeenCalledWith(NOT_SAVED);
    expect(getsOf()).toBe(1);
  });
});
