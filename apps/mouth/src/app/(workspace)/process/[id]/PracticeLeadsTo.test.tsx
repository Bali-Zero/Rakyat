/**
 * The block "What this leads to", in both looks. The test mocks `@/lib/api` (the HTTP calls of
 * the contract) and `sonner`, and keeps the real ApiError. Every name is invented.
 */
import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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
  ])("an unmount with the PUT in flight that %s: nothing", async (_n, ok) => {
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
    expect(toastMock.success).not.toHaveBeenCalled();
  });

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

// ---- Decisions on a link, drawn (read only) --------------------------------------------------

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
const acting = (
  questions: QuestionFixture[],
  links: object[],
  flags: { closed?: boolean; can_act?: boolean } = {},
) => ({ ...readOf(questions, links), closed: false, can_act: true, ...flags });
const asideOf = () => screen.getByTestId("leads-to-set-aside");
const normalized = (html: string) =>
  html.replace(/(:r[0-9a-z]+:|_r_[0-9a-z]+_)/g, "_r_");
const LATER = decided("later");
const drawn = (...links: object[]) => shown(acting([], links));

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

  it("draws a row of exactly the label, what was decided and who", async () => {
    const full = link(1, "Zz first", {
      decision: LATER,
      reason: "Zz own reason",
      earliest: "After the decree",
      period: "year",
      one_per: "person",
      source: "official",
    });
    await drawn(full);
    const row = within(asideOf()).getByText("Zz first").closest("li")!;
    const lines = Array.from(row.children).map((c) => c.textContent);
    expect(lines).toEqual([
      "Zz first",
      "Later",
      "zz@example.test, December 2, 2026",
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

  it("draws the same with closed, can_act and an empty decision as without them", async () => {
    const links = [
      link(1, "Zz first"),
      link(2, "Zz second", WAITS),
      link(3, "Zz hidden", NO),
    ];
    const bare = await shown(readOf([COMPANY_Q], links));
    const without = normalized(bare.container.innerHTML);
    cleanup();
    const none = links.map((l) => ({ ...l, decision: null }));
    const flagged = await shown(acting([COMPANY_Q], none));
    expect(normalized(flagged.container.innerHTML)).toBe(without);
  });
});

describe("closed and can_act are not used", () => {
  const links = () => [
    link(1, "Zz first", { decision: LATER }),
    link(2, "Zz second", WAITS),
    link(3, "Zz hidden", NO),
  ];
  const read = (flags: Parameters<typeof acting>[2]) =>
    acting([COMPANY_Q], links(), flags);

  it("a read with closed: true draws what the same read draws without it", async () => {
    const open = await shown(read({}));
    const expected = normalized(open.container.innerHTML);
    cleanup();
    const closed = await shown(read({ closed: true }));
    expect(normalized(closed.container.innerHTML)).toBe(expected);
    expect(answerButton("Yes").disabled).toBe(false);
  });

  it("a read with can_act: false draws what the same read draws without it", async () => {
    const open = await shown(read({}));
    const expected = normalized(open.container.innerHTML);
    cleanup();
    const quiet = await shown(read({ can_act: false }));
    expect(normalized(quiet.container.innerHTML)).toBe(expected);
  });
});

describe("no button but the answers", () => {
  it("is drawn in the block, with and without decisions", async () => {
    const needless = decided("not_needed", "x");
    const aside = [
      link(1, "Zz first", { decision: LATER }),
      link(2, "Zz second", { ...WAITS, decision: needless }),
      link(3, "Zz third"),
    ];
    for (const read of [SIMPLE, acting([COMPANY_Q], aside)]) {
      await shown(read);
      const view = screen.getByTestId("practice-leads-to");
      const buttons = within(view).getAllByRole("button");
      expect(buttons.map((b) => b.textContent)).toEqual(["Yes", "No"]);
      expect(screen.queryByRole("textbox")).toBeNull();
      cleanup();
    }
  });
});

describe("the sentence after an answer, with links set aside", () => {
  const answerThen = async (next: unknown) => {
    apiMock.put.mockResolvedValue({});
    await shown(SIMPLE);
    apiMock.get.mockResolvedValue(next);
    await userEvent.click(answerButton("Yes"));
  };

  it("counts what is drawn and names the links set aside", async () => {
    const links = [
      link(1, "Zz first", { decision: LATER }),
      link(2, "Zz second", WAITS),
      link(3, "Zz hidden", { ...NO, decision: LATER }),
    ];
    await answerThen(acting([stored("yes", "confirmed")], links));
    expect(statusText()).toBe(
      "0 suggested, 1 depending on an answer, 1 not relevant, 1 set aside.",
    );
  });

  it("is the sentence of before when nothing is set aside", async () => {
    const links = [link(1, "Zz first")];
    await answerThen(acting([stored("yes", "confirmed")], links));
    expect(statusText()).toBe(
      "1 suggested, 0 depending on an answer, 0 not relevant.",
    );
  });
});
