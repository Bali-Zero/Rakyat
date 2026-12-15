/**
 * The block "What this leads to", in both looks. The test mocks `@/lib/api` (the HTTP calls of
 * the contract) and `sonner`, and keeps the real ApiError. Every name is invented.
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
  props: {
    canEdit?: boolean;
    cockpit?: boolean;
    strict?: boolean;
    onChanged?: () => void;
  } = {},
) {
  const element = (
    <>
      <PracticeLeadsTo
        practiceId={10}
        canEdit={props.canEdit ?? true}
        cockpit={props.cockpit ?? false}
        onChanged={props.onChanged}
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

  it("guard: exactly five places in the three sources call focus", () => {
    const callsOf = (file: string) =>
      readFileSync(`${DIR}${file}`, "utf8")
        .split("\n")
        .filter((line) => line.includes(".focus(")).length;
    expect(callsOf("PracticeLeadsTo.tsx")).toBe(3);
    expect(callsOf("PracticeLeadsToLinks.tsx")).toBe(1);
    expect(callsOf("PracticeLeadsToOpen.tsx")).toBe(1);
    expect(readFileSync(`${DIR}PracticeLeadsToLinks.tsx`, "utf8")).toContain(
      "if (asked.current()) area.current?.focus();",
    );
    expect(readFileSync(`${DIR}PracticeLeadsToOpen.tsx`, "utf8")).toContain(
      "if (asked.current()) {",
    );
    // An "Open" form can only be mounted by the press that asks for it, so no behaviour tells a
    // one-shot from a constant: the three lines of the one-shot are pinned as written.
    const links = readFileSync(`${DIR}PracticeLeadsToLinks.tsx`, "utf8");
    expect(links).toContain("const mine = openingOpen.current === link.id;");
    expect(links).toContain("if (mine) openingOpen.current = null;");
    expect(links).toContain(
      "if (!isOpening) {\n                  openingOpen.current = link.id;",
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

// ---- "Open": the form of a row, the request, the group "Opened" -----------------------------

const hex12 = (n: number) => n.toString(16).padStart(12, "0");
const UUID_SHAPE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const uuidOf = (n: number) => `00000000-0000-4000-8000-${hex12(n)}` as const;
const openUrlOf = (id: number, practice = 10) =>
  `/api/crm/practices/${practice}/leads-to/${id}/open`;
const OPEN_FAILED =
  'The page does not know whether the service was opened. Press "Open it" again: it is the same request and does not open a second practice.';
const KICKOFF = "Send the client the kickoff message (WhatsApp and email)";
const PORTAL = "The client sees the new practice in the portal at once.";
const CREATED = {
  practice_id: 77,
  already: false,
  case: "none",
  subject: "none",
};
const ALREADY = { ...CREATED, already: true };
const TYPES_AB = [
  { id: 201, code: "zz_a", name: "Zz service A" },
  { id: 202, code: "zz_b", name: "Zz service B" },
];
const entry = (practice: number, over: object = {}) => ({
  practice_id: practice,
  from_practice_id: 10,
  code: "zz_code",
  name: "Zz opened",
  status: "on_process",
  opened_at: "2026-12-02T12:00:00+00:00",
  ...over,
});
const manyTypes = (id: number, label: string, over: object = {}) =>
  link(id, label, {
    to: { key: `zz_group_${id}`, label, types: TYPES_AB },
    ...over,
  });
const OPEN_READ = () => acting([COMPANY_Q], ROW_LINKS());
const OPENED_READ = (practice = 77, over: object = {}) =>
  acting(
    [COMPANY_Q],
    [
      link(1, "Zz first", { opened: [entry(practice, over)] }),
      ...ROW_LINKS().slice(1),
    ],
  );
const rowButtons = (label: string) =>
  within(rowOf(label))
    .getAllByRole("button")
    .map((b) => b.textContent);
const formOf = (label: string) =>
  within(within(rowOf(label)).getByTestId("leads-to-open-form"));
const openIt = (label = "Zz first") =>
  within(rowOf(label)).getByRole("button", { name: "Open it" });
const blockControls = () => {
  const block = within(screen.getByTestId("practice-leads-to"));
  return [
    ...block.getAllByRole("button"),
    ...block.queryAllByRole("combobox"),
    ...block.queryAllByRole("checkbox"),
  ];
};

describe("opening a link", () => {
  let counter = 0;
  let uuid: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    counter = 0;
    apiMock.post.mockReset();
    apiMock.delete.mockReset();
    uuid = vi.spyOn(crypto, "randomUUID").mockImplementation(() => {
      counter += 1;
      return uuidOf(counter);
    });
  });

  afterEach(() => {
    uuid.mockRestore();
  });

  const openForm = async (label = "Zz first") => {
    await userEvent.click(inRow(label, "Open"));
    return formOf(label);
  };

  describe("the action", () => {
    it("is the first of three in Suggested, named and described by its row", async () => {
      await shown(OPEN_READ());
      expect(rowButtons("Zz first")).toEqual(["Open", "Later", "Not needed"]);
      expect(inRow("Zz first", "Open")).toHaveAccessibleDescription("Zz first");
      expect(inRow("Zz first", "Open")).toHaveAttribute(
        "aria-expanded",
        "false",
      );
    });

    it("is not drawn on a link with no type", async () => {
      await shown(
        acting(
          [COMPANY_Q],
          [
            link(1, "Zz first", {
              to: { key: "zz_group_1", label: "Zz first", types: [] },
            }),
            link(2, "Zz second"),
          ],
        ),
      );
      expect(rowButtons("Zz first")).toEqual(["Later", "Not needed"]);
      expect(rowButtons("Zz second")).toEqual(["Open", "Later", "Not needed"]);
    });

    it("is not in Depends on an answer, nor in Set aside", async () => {
      await shown(
        acting(
          [COMPANY_Q],
          [
            link(1, "Zz first", { decision: decided("later") }),
            link(2, "Zz second", WAITS),
          ],
        ),
      );
      expect(rowButtons("Zz second")).toEqual(["Later", "Not needed"]);
      expect(rowButtons("Zz first")).toEqual(["Bring back"]);
    });

    it.each([
      ["can_act is false", { can_act: false }],
      ["the practice is closed", { closed: true }],
    ])("is not drawn when %s", async (_n, flags) => {
      await shown(acting([COMPANY_Q], ROW_LINKS(), flags));
      expect(screen.queryByRole("button", { name: "Open" })).toBeNull();
    });
  });

  describe("the form", () => {
    it("names the only type as text, draws no select, and asks nothing more", async () => {
      await shown(OPEN_READ());
      const form = await openForm();
      expect(form.getByText("Zz type 1")).toBeTruthy();
      expect(form.queryByRole("combobox")).toBeNull();
      expect(form.getByText(PORTAL)).toBeTruthy();
      expect(form.queryByText(/I have read the timing/)).toBeNull();
      expect(form.getByRole("checkbox", { name: KICKOFF })).not.toBeChecked();
      expect(openIt()).toBeEnabled();
      expect(inRow("Zz first", "Open")).toHaveAttribute(
        "aria-expanded",
        "true",
      );
    });

    it("moves the focus to the first checkbox when there is no select", async () => {
      await shown(OPEN_READ());
      const form = await openForm();
      expect(form.getByRole("checkbox", { name: KICKOFF })).toHaveFocus();
    });

    it("asks which service when there are several, none chosen, Open it disabled until one is", async () => {
      await shown(acting([COMPANY_Q], [manyTypes(1, "Zz first")]));
      const form = await openForm();
      const select = form.getByRole("combobox", { name: "Which service?" });
      expect(
        within(select)
          .getAllByRole("option")
          .map((o) => o.textContent),
      ).toEqual(["Choose a service", "Zz service A", "Zz service B"]);
      expect(select).toHaveValue("");
      expect(select).toHaveFocus();
      expect(openIt()).toBeDisabled();
      await userEvent.selectOptions(select, "Zz service B");
      expect(openIt()).toBeEnabled();
      await userEvent.selectOptions(select, "Choose a service");
      expect(openIt()).toBeDisabled();
    });

    it("draws the timing checkbox only with an earliest text, and requires it", async () => {
      await shown(
        acting([COMPANY_Q], [link(1, "Zz first", { earliest: DECREE })]),
      );
      const form = await openForm();
      const timing = form.getByRole("checkbox", {
        name: `I have read the timing: ${DECREE}`,
      });
      expect(timing).not.toBeChecked();
      expect(timing).toHaveFocus();
      expect(openIt()).toBeDisabled();
      await userEvent.click(timing);
      expect(openIt()).toBeEnabled();
      await userEvent.click(timing);
      expect(openIt()).toBeDisabled();
    });

    it("needs both the choice and the timing tick when there are both", async () => {
      await shown(
        acting([COMPANY_Q], [manyTypes(1, "Zz first", { earliest: DECREE })]),
      );
      const form = await openForm();
      const select = form.getByRole("combobox", { name: "Which service?" });
      expect(select).toHaveFocus();
      await userEvent.selectOptions(select, "Zz service A");
      expect(openIt()).toBeDisabled();
      await userEvent.click(form.getByRole("checkbox", { name: /timing/ }));
      expect(openIt()).toBeEnabled();
    });

    it.each([
      ["Escape", "escape"],
      ["Cancel", "cancel"],
    ])("%s closes the form and gives the focus to Open", async (_n, how) => {
      await shown(OPEN_READ());
      const form = await openForm();
      await userEvent.click(form.getByRole("checkbox", { name: KICKOFF }));
      if (how === "escape") await userEvent.keyboard("{Escape}");
      else await userEvent.click(form.getByRole("button", { name: "Cancel" }));
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      expect(inRow("Zz first", "Open")).toHaveFocus();
      expect(apiMock.post).not.toHaveBeenCalled();
      const again = await openForm();
      expect(again.getByRole("checkbox", { name: KICKOFF })).not.toBeChecked();
    });

    it("Escape in the form does not reach the document", async () => {
      const onDocument = vi.fn();
      document.addEventListener("keydown", onDocument);
      try {
        await shown(OPEN_READ());
        await openForm();
        await userEvent.keyboard("{Escape}");
        expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
        expect(onDocument).not.toHaveBeenCalled();
      } finally {
        document.removeEventListener("keydown", onDocument);
      }
    });

    it("keeps one form at a time across Open and Not needed, dropping the other's state", async () => {
      await shown(OPEN_READ());
      const form = await openForm();
      await userEvent.click(form.getByRole("checkbox", { name: KICKOFF }));
      await userEvent.click(inRow("Zz first", "Not needed"));
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      expect(screen.getAllByLabelText("Why is it not needed?")).toHaveLength(1);
      expect(inRow("Zz first", "Open")).toHaveAttribute(
        "aria-expanded",
        "false",
      );
      await userEvent.click(inRow("Zz first", "Open"));
      expect(screen.queryByLabelText("Why is it not needed?")).toBeNull();
      expect(
        formOf("Zz first").getByRole("checkbox", { name: KICKOFF }),
      ).not.toBeChecked();
    });

    it("names its controls", async () => {
      await shown(
        acting([COMPANY_Q], [manyTypes(1, "Zz first", { earliest: DECREE })]),
      );
      const form = await openForm();
      for (const name of ["Open it", "Cancel"]) {
        expect(form.getByRole("button", { name })).toBeTruthy();
      }
      expect(form.getByRole("checkbox", { name: KICKOFF })).toBeTruthy();
      expect(
        form.getByRole("combobox", { name: "Which service?" }),
      ).toBeTruthy();
    });
  });

  describe("the request", () => {
    it.each([
      [
        "the only type, nothing ticked",
        () => link(1, "Zz first"),
        [],
        { practice_type_id: 101, notify_client: false },
      ],
      [
        "the only type, kickoff ticked",
        () => link(1, "Zz first"),
        [KICKOFF],
        { practice_type_id: 101, notify_client: true },
      ],
      [
        "the chosen type, timing and kickoff ticked",
        () => manyTypes(1, "Zz first", { earliest: DECREE }),
        ["Zz service B", `I have read the timing: ${DECREE}`, KICKOFF],
        {
          practice_type_id: 202,
          acknowledged: true,
          notify_client: true,
        },
      ],
      [
        "a timing text with the timing ticked, no kickoff",
        () => link(1, "Zz first", { earliest: DECREE }),
        [`I have read the timing: ${DECREE}`],
        { practice_type_id: 101, acknowledged: true, notify_client: false },
      ],
    ])("sends %s", async (_n, make, ticks, body) => {
      apiMock.post.mockResolvedValue(CREATED);
      apiMock.get.mockResolvedValue(acting([COMPANY_Q], [make()]));
      await shown(acting([COMPANY_Q], [make()]));
      const form = await openForm();
      for (const name of ticks) {
        if (name.startsWith("Zz service")) {
          await userEvent.selectOptions(
            form.getByRole("combobox", { name: "Which service?" }),
            name,
          );
        } else {
          await userEvent.click(form.getByRole("checkbox", { name }));
        }
      }
      await userEvent.click(openIt());
      expect(apiMock.post).toHaveBeenCalledTimes(1);
      expect(apiMock.post).toHaveBeenCalledWith(openUrlOf(1), {
        ...body,
        request_id: uuidOf(1),
      });
      const sent = apiMock.post.mock.calls[0][1] as { request_id: string };
      expect(sent.request_id).toMatch(UUID_SHAPE);
    });

    it("sends the same request_id on a second press in the same form after a failure", async () => {
      apiMock.post
        .mockRejectedValueOnce(new Error("offline"))
        .mockResolvedValueOnce(CREATED);
      apiMock.get.mockResolvedValue(OPENED_READ());
      await shown(OPEN_READ());
      await openForm();
      await userEvent.click(openIt());
      expect(toastMock.error).toHaveBeenCalledWith(OPEN_FAILED);
      await userEvent.click(openIt());
      expect(apiMock.post).toHaveBeenCalledTimes(2);
      const ids = apiMock.post.mock.calls.map(
        (call) => (call[1] as { request_id: string }).request_id,
      );
      expect(ids).toEqual([uuidOf(1), uuidOf(1)]);
      expect(uuid).toHaveBeenCalledTimes(1);
    });

    it("makes a new request_id when the form is closed and opened again", async () => {
      apiMock.post.mockRejectedValue(new Error("offline"));
      await shown(OPEN_READ());
      await openForm();
      await userEvent.click(openIt());
      await userEvent.click(
        within(rowOf("Zz first")).getByRole("button", { name: "Cancel" }),
      );
      await openForm();
      await userEvent.click(openIt());
      const ids = apiMock.post.mock.calls.map(
        (call) => (call[1] as { request_id: string }).request_id,
      );
      expect(ids).toEqual([uuidOf(1), uuidOf(2)]);
    });
  });

  describe("after the POST answers", () => {
    it("201: closes the form, reads once, draws the row in Opened, says it, focuses the link", async () => {
      apiMock.post.mockResolvedValue(CREATED);
      await shown(OPEN_READ());
      apiMock.get.mockResolvedValue(OPENED_READ());
      await openForm();
      await userEvent.click(openIt());
      expect(getsOf()).toBe(2);
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      const group = screen.getByTestId("leads-to-opened");
      expect(within(group).getByText("Opened")).toBeTruthy();
      expect(within(group).getByText("Zz first")).toBeTruthy();
      const opened = within(group).getByRole("link", { name: "Zz opened" });
      expect(opened).toHaveAttribute("href", "/process/77");
      expect(
        within(group).getByText("On Process, December 2, 2026"),
      ).toBeTruthy();
      expect(statusText()).toBe("Zz first opened.");
      expect(opened).toHaveFocus();
      expect(toastMock.error).not.toHaveBeenCalled();
    });

    it("a Not needed form opened after a saved opening keeps its text while the person types", async () => {
      apiMock.post.mockResolvedValue(CREATED);
      await shown(OPEN_READ());
      apiMock.get.mockResolvedValue(OPEN_READ());
      await openForm();
      await userEvent.click(openIt());
      await userEvent.click(inRow("Zz first", "Not needed"));
      const text = screen.getByLabelText("Why is it not needed?");
      await userEvent.type(text, "abc");
      expect(screen.getByLabelText("Why is it not needed?")).toHaveValue("abc");
    });

    it("200 already: says it was already opened", async () => {
      apiMock.post.mockResolvedValue(ALREADY);
      await shown(OPEN_READ());
      apiMock.get.mockResolvedValue(OPENED_READ());
      await openForm();
      await userEvent.click(openIt());
      expect(statusText()).toBe("Zz first was already opened.");
      expect(getsOf()).toBe(2);
    });

    it("200 already on a link that stays in Suggested: the form is closed", async () => {
      apiMock.post.mockResolvedValue(ALREADY);
      const person = (opened: object[]) =>
        acting(
          [COMPANY_Q],
          [link(1, "Zz first", { one_per: "person", opened })],
        );
      await shown(person([]));
      apiMock.get.mockResolvedValue(person([entry(77)]));
      await openForm();
      await userEvent.click(openIt());
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      const row = within(screen.getByTestId("leads-to-suggested"))
        .getByText("Zz first")
        .closest("li")!;
      expect(within(row).getByRole("button", { name: "Open" })).toBeTruthy();
      expect(statusText()).toBe("Zz first was already opened.");
    });

    it("focuses the title when the practice of the answer is not in the read", async () => {
      apiMock.post.mockResolvedValue({ ...CREATED, practice_id: 99 });
      await shown(OPEN_READ());
      apiMock.get.mockResolvedValue(OPENED_READ());
      await openForm();
      await userEvent.click(openIt());
      expect(screen.getByRole("heading", { name: TITLE })).toHaveFocus();
      expect(toastMock.success).toHaveBeenCalledTimes(1);
      expect(toastMock.success).toHaveBeenCalledWith(
        "Zz first opened. Reload the page to see it in the list.",
      );
    });

    it("says the sentence anyway and focuses the title when the read again fails, the form closed", async () => {
      apiMock.post.mockResolvedValue(CREATED);
      await shown(OPEN_READ());
      apiMock.get.mockRejectedValue(new Error("offline"));
      await openForm();
      await userEvent.click(openIt());
      expect(getsOf()).toBe(2);
      expect(statusText()).toBe("Zz first opened.");
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      expect(screen.getByTestId("leads-to-suggested")).toBeTruthy();
      expect(screen.getByRole("heading", { name: TITLE })).toHaveFocus();
      expect(toastMock.success).toHaveBeenCalledTimes(1);
      expect(toastMock.success).toHaveBeenCalledWith(
        "Zz first opened. Reload the page to see it in the list.",
      );
    });

    it("shows the toast and focuses the title when the answer has no practice_id", async () => {
      apiMock.post.mockResolvedValue({ already: false });
      await shown(OPEN_READ());
      apiMock.get.mockResolvedValue(OPENED_READ());
      await openForm();
      await userEvent.click(openIt());
      expect(screen.getByRole("heading", { name: TITLE })).toHaveFocus();
      expect(toastMock.success).toHaveBeenCalledTimes(1);
      expect(toastMock.success).toHaveBeenCalledWith(
        "Zz first opened. Reload the page to see it in the list.",
      );
    });

    it("shows the already opened toast when the read again fails", async () => {
      apiMock.post.mockResolvedValue(ALREADY);
      await shown(OPEN_READ());
      apiMock.get.mockRejectedValue(new Error("offline"));
      await openForm();
      await userEvent.click(openIt());
      expect(toastMock.success).toHaveBeenCalledTimes(1);
      expect(toastMock.success).toHaveBeenCalledWith(
        "Zz first was already opened. Reload the page to see it in the list.",
      );
    });

    it("closes the form of a link that stays in Suggested", async () => {
      apiMock.post.mockResolvedValue(CREATED);
      const person = (opened: object[]) =>
        acting(
          [COMPANY_Q],
          [link(1, "Zz first", { one_per: "person", opened })],
        );
      await shown(person([]));
      apiMock.get.mockResolvedValue(person([entry(77)]));
      await openForm();
      await userEvent.click(openIt());
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      const row = within(screen.getByTestId("leads-to-suggested"))
        .getByText("Zz first")
        .closest("li")!;
      expect(
        within(row)
          .getAllByRole("button")
          .map((b) => b.textContent),
      ).toEqual(["Open", "Later", "Not needed"]);
    });
  });

  describe("the group Opened", () => {
    const MIXED = () =>
      acting(
        [COMPANY_Q],
        [
          link(1, "Zz case", {
            opened: [entry(31), entry(32, { name: null })],
          }),
          link(2, "Zz person", { one_per: "person", opened: [entry(33)] }),
          link(3, "Zz waits", WAITS),
          link(4, "Zz aside", { decision: decided("later") }),
          link(5, "Zz hidden", { ...NO, opened: [entry(34)] }),
        ],
      );

    it("draws one row per entry across the links, in the read's order, with a link each", async () => {
      await shown(MIXED());
      const group = screen.getByTestId("leads-to-opened");
      const rows = within(group).getAllByRole("listitem");
      expect(rows).toHaveLength(4);
      const hrefs = within(group)
        .getAllByRole("link")
        .map((a) => a.getAttribute("href"));
      expect(hrefs).toEqual([
        "/process/31",
        "/process/32",
        "/process/33",
        "/process/34",
      ]);
    });

    it("uses the label of the link when the name is null", async () => {
      await shown(MIXED());
      const second = within(screen.getByTestId("leads-to-opened")).getAllByRole(
        "listitem",
      )[1];
      expect(within(second).getByRole("link")).toHaveTextContent("Zz case");
    });

    it("is drawn after Depends on an answer and before Set aside", async () => {
      await shown(MIXED());
      const order = [
        "leads-to-waiting",
        "leads-to-opened",
        "leads-to-set-aside",
      ].map((id) => screen.getByTestId(id));
      for (let i = 0; i < order.length - 1; i += 1) {
        const follows = order[i].compareDocumentPosition(order[i + 1]);
        expect(follows & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      }
    });

    it("draws a link that is one per case with an entry there only, and does not count it as not relevant", async () => {
      await shown(MIXED());
      const suggested = within(screen.getByTestId("leads-to-suggested"));
      expect(suggested.queryByText("Zz case")).toBeNull();
      expect(suggested.getByText("Zz person")).toBeTruthy();
      expect(screen.queryByTestId("leads-to-not-relevant")).toBeNull();
      expect(
        within(screen.getByTestId("leads-to-set-aside")).queryByText("Zz case"),
      ).toBeNull();
    });

    it.each(["person", "period"])(
      "keeps a link that is one per %s with an entry in Suggested with its three actions",
      async (onePer) => {
        await shown(
          acting(
            [COMPANY_Q],
            [link(2, "Zz person", { one_per: onePer, opened: [entry(33)] })],
          ),
        );
        const suggested = within(screen.getByTestId("leads-to-suggested"));
        const row = suggested.getByText("Zz person").closest("li")!;
        expect(
          within(row)
            .getAllByRole("button")
            .map((b) => b.textContent),
        ).toEqual(["Open", "Later", "Not needed"]);
        const group = within(screen.getByTestId("leads-to-opened"));
        expect(group.getByText("Zz person")).toBeTruthy();
      },
    );

    it("leaves out a date that does not parse", async () => {
      await shown(OPENED_READ(77, { opened_at: "not a date" }));
      const row = within(screen.getByTestId("leads-to-opened")).getByRole(
        "listitem",
      );
      expect(row.querySelector(`.${styles.small}`)).toHaveTextContent(
        /^On Process$/,
      );
      expect(screen.queryByText(/Invalid Date|not a date/)).toBeNull();
    });

    it("is not drawn when no link has an entry, and shows an unknown status as stored", async () => {
      await shown(OPEN_READ());
      expect(screen.queryByTestId("leads-to-opened")).toBeNull();
      cleanup();
      await shown(OPENED_READ(77, { status: "zz_odd" }));
      expect(screen.getByText("zz_odd, December 2, 2026")).toBeTruthy();
    });
  });

  describe("refusals and failures", () => {
    const refuse = async (error: unknown) => {
      apiMock.post.mockRejectedValue(error);
      await shown(OPEN_READ());
      const form = await openForm();
      await userEvent.click(form.getByRole("checkbox", { name: KICKOFF }));
      await userEvent.click(openIt());
    };
    const formKept = () =>
      expect(
        formOf("Zz first").getByRole("checkbox", { name: KICKOFF }),
      ).toBeChecked();

    it.each([
      "practice_closed",
      "link_not_available",
      "link_does_not_apply",
      "type_not_in_group",
      "link_already_opened",
      "case_changed",
    ])("a 409 %s shows its sentence and reads again", async (code) => {
      apiMock.get.mockResolvedValue(OPEN_READ());
      await refuse(refusal(code, `Zz says ${code}.`));
      expect(toastMock.error).toHaveBeenCalledTimes(1);
      expect(toastMock.error).toHaveBeenCalledWith(`Zz says ${code}.`);
      expect(getsOf()).toBe(2);
      formKept();
    });

    it("a 404 on an opening shows the sentence of a failure, does not read again and keeps the form", async () => {
      await refuse(new ApiError("Not found", 404, { detail: "Not Found" }));
      expect(toastMock.error).toHaveBeenCalledTimes(1);
      expect(toastMock.error).toHaveBeenCalledWith(OPEN_FAILED);
      expect(getsOf()).toBe(1);
      expect(screen.getByTestId("leads-to-open-form")).toBeTruthy();
    });

    it("drops the form when the read again no longer draws its row with the actions", async () => {
      await refuse(refusal("practice_closed", CLOSED));
      apiMock.get.mockResolvedValue(
        acting([COMPANY_Q], ROW_LINKS(), { closed: true }),
      );
      cleanup();
      apiMock.post.mockRejectedValue(refusal("practice_closed", CLOSED));
      apiMock.get.mockReset();
      apiMock.get.mockResolvedValueOnce(OPEN_READ());
      render(<PracticeLeadsTo practiceId={10} canEdit cockpit />);
      await screen.findByText("Zz first");
      apiMock.get.mockResolvedValue(
        acting([COMPANY_Q], ROW_LINKS(), { closed: true }),
      );
      await userEvent.click(inRow("Zz first", "Open"));
      await userEvent.click(openIt());
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      expect(screen.getByTestId("leads-to-closed")).toBeTruthy();
    });

    it.each(["client_busy", "request_id_reused"])(
      "a 409 %s shows its sentence, does not read again and keeps the form",
      async (code) => {
        await refuse(refusal(code, `Zz says ${code}.`));
        expect(toastMock.error).toHaveBeenCalledWith(`Zz says ${code}.`);
        expect(getsOf()).toBe(1);
        formKept();
      },
    );

    it("a 409 acknowledgement_required shows its sentence, reads again, and the timing box gates the next press", async () => {
      apiMock.post.mockRejectedValueOnce(
        refusal(
          "acknowledgement_required",
          "Zz says acknowledgement_required.",
        ),
      );
      await shown(OPEN_READ());
      const form = await openForm();
      expect(
        form.queryByRole("checkbox", { name: /I have read the timing/ }),
      ).toBeNull();
      await userEvent.click(form.getByRole("checkbox", { name: KICKOFF }));
      apiMock.get.mockResolvedValue(
        acting(
          [COMPANY_Q],
          [
            link(1, "Zz first", { earliest: DECREE }),
            link(2, "Zz second", WAITS),
          ],
        ),
      );
      await userEvent.click(openIt());

      expect(toastMock.error).toHaveBeenCalledWith(
        "Zz says acknowledgement_required.",
      );
      expect(getsOf()).toBe(2);
      // The form stays, with the person's choice, and the read again draws the timing box.
      const kept = formOf("Zz first");
      expect(kept.getByRole("checkbox", { name: KICKOFF })).toBeChecked();
      const timing = kept.getByRole("checkbox", {
        name: `I have read the timing: ${DECREE}`,
      });
      expect(timing).not.toBeChecked();
      expect(openIt()).toBeDisabled();
      expect(apiMock.post).toHaveBeenCalledTimes(1);

      // Only after the person ticks it does the next press send, with the acknowledgement.
      apiMock.post.mockResolvedValue(CREATED);
      apiMock.get.mockResolvedValue(OPENED_READ());
      await userEvent.click(timing);
      await userEvent.click(openIt());
      expect(apiMock.post).toHaveBeenCalledTimes(2);
      const [first, second] = apiMock.post.mock.calls;
      expect(second[0]).toBe(openUrlOf(1));
      expect(second[1]).toEqual({
        practice_type_id: 101,
        request_id: first[1].request_id,
        acknowledged: true,
        notify_client: true,
      });
    });

    it.each([
      ["a 500", new ApiError("Boom", 500, undefined)],
      ["a network error", new Error("offline")],
    ])(
      "%s shows the generic sentence and keeps the form",
      async (_n, error) => {
        await refuse(error);
        expect(toastMock.error).toHaveBeenCalledTimes(1);
        expect(toastMock.error).toHaveBeenCalledWith(OPEN_FAILED);
        expect(getsOf()).toBe(1);
        formKept();
      },
    );

    it("moves the focus to the title when a stale refusal's read again no longer draws the row with its actions", async () => {
      const write = deferred<unknown>();
      apiMock.post.mockReturnValue(write.promise);
      await shown(OPEN_READ());
      await openForm();
      await userEvent.click(openIt());
      blurAway();
      apiMock.get.mockResolvedValue(
        acting([COMPANY_Q], ROW_LINKS(), { closed: true }),
      );
      await act(async () => write.reject(refusal("practice_closed", CLOSED)));
      await settled();
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      expect(screen.getByRole("heading", { name: TITLE })).toHaveFocus();
    });

    it("gives the focus back to Open it after a refusal", async () => {
      const write = deferred<unknown>();
      apiMock.post.mockReturnValue(write.promise);
      await shown(OPEN_READ());
      await openForm();
      await userEvent.click(openIt());
      blurAway();
      await act(async () => write.reject(new Error("offline")));
      await settled();
      expect(openIt()).toHaveFocus();
    });
  });

  describe("one write at a time", () => {
    it("with an answer in flight every control of the form is disabled, and enabled again after", async () => {
      const write = deferred<unknown>();
      apiMock.put.mockReturnValue(write.promise);
      await shown(
        acting([COMPANY_Q], [manyTypes(1, "Zz first", { earliest: DECREE })]),
      );
      await openForm();
      await userEvent.click(answerButton("Yes"));
      expect(blockControls().map((c) => c.tagName)).toEqual(
        expect.arrayContaining(["BUTTON", "SELECT", "INPUT"]),
      );
      for (const control of blockControls()) expect(control).toBeDisabled();
      apiMock.get.mockResolvedValue(OPEN_READ());
      await act(async () => write.resolve({}));
      await settled();
    });

    it("with an opening in flight every control of the block is disabled, and enabled again after", async () => {
      const write = deferred<unknown>();
      apiMock.post.mockReturnValue(write.promise);
      await shown(
        acting(
          [COMPANY_Q],
          [manyTypes(1, "Zz first"), link(2, "Zz second", WAITS)],
        ),
      );
      const form = await openForm();
      await userEvent.selectOptions(
        form.getByRole("combobox", { name: "Which service?" }),
        "Zz service A",
      );
      await userEvent.click(openIt());
      for (const control of blockControls()) expect(control).toBeDisabled();
      await act(async () => write.reject(new Error("offline")));
      await settled();
      for (const control of blockControls()) expect(control).toBeEnabled();
    });

    it("Escape while an opening is in flight does not close the form: after a failure Open it sends the same request_id", async () => {
      const write = deferred<unknown>();
      apiMock.post.mockReturnValueOnce(write.promise);
      apiMock.post.mockResolvedValue(CREATED);
      apiMock.get.mockResolvedValue(OPENED_READ());
      const onDocument = vi.fn();
      document.addEventListener("keydown", onDocument);
      try {
        await shown(OPEN_READ());
        await openForm();
        await userEvent.click(openIt());
        fireEvent.keyDown(screen.getByTestId("leads-to-open-form"), {
          key: "Escape",
        });
        expect(screen.getByTestId("leads-to-open-form")).toBeInTheDocument();
        expect(onDocument).not.toHaveBeenCalled();
        await act(async () => write.reject(new Error("offline")));
        await settled();
        expect(screen.getByTestId("leads-to-open-form")).toBeInTheDocument();
        expect(toastMock.error).toHaveBeenCalledWith(OPEN_FAILED);
        await userEvent.click(openIt());
        const ids = apiMock.post.mock.calls.map(
          (call) => (call[1] as { request_id: string }).request_id,
        );
        expect(ids).toEqual([uuidOf(1), uuidOf(1)]);
      } finally {
        document.removeEventListener("keydown", onDocument);
      }
    });

    it.each([
      ["an opening then an answer", true],
      ["an answer then an opening", false],
    ])(
      "two presses in the same tick, %s, send one request",
      async (_n, openFirst) => {
        const write = deferred<unknown>();
        apiMock.post.mockReturnValue(write.promise);
        apiMock.put.mockReturnValue(write.promise);
        await shown(OPEN_READ());
        await openForm();
        const open = openIt();
        const yes = answerButton("Yes");
        await act(async () => {
          if (openFirst) {
            open.click();
            yes.click();
          } else {
            yes.click();
            open.click();
          }
        });
        expect(
          apiMock.post.mock.calls.length + apiMock.put.mock.calls.length,
        ).toBe(1);
        await act(async () => write.resolve({}));
        await settled();
      },
    );
  });

  describe("a practiceId that changes, or an unmount, with an opening in flight", () => {
    const READ_11 = acting([PERSON_Q], [link(5, "Zz eleven")]);

    async function tenWithAnOpeningInFlightThenEleven() {
      const write = deferred<unknown>();
      apiMock.get.mockResolvedValueOnce(OPEN_READ());
      apiMock.post.mockReturnValue(write.promise);
      const view = render(<PracticeLeadsTo practiceId={10} canEdit cockpit />);
      await screen.findByText("Zz first");
      await openForm();
      await userEvent.click(openIt());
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
        const write = await tenWithAnOpeningInFlightThenEleven();
        await act(async () => {
          if (ok) write.resolve(CREATED);
          else write.reject(refusal("practice_closed", CLOSED));
        });
        await settled();
        expect(screen.getByText("Zz eleven")).toBeTruthy();
        expect(screen.queryByTestId("leads-to-opened")).toBeNull();
        expect(getUrls()).toEqual([URL, URL_11]);
        expect(toastMock.error).not.toHaveBeenCalled();
        expect(toastMock.success).not.toHaveBeenCalled();
        expect(statusText()).toBe("");
        expect(inRow("Zz eleven", "Open")).toBeEnabled();
      },
    );

    it.each([
      ["fails", false],
      ["does not list the practice", true],
    ])(
      "an unmount while the read again of a saved opening is in flight: no toast when it %s",
      async (_n, resolves) => {
        const read = deferred<unknown>();
        apiMock.post.mockResolvedValue(CREATED);
        const view = await shown(OPEN_READ());
        apiMock.get.mockReturnValueOnce(read.promise);
        await openForm();
        await userEvent.click(openIt());
        await waitFor(() => expect(getsOf()).toBe(2));
        view.unmount();
        await act(async () => {
          if (resolves) read.resolve(OPEN_READ());
          else read.reject(new Error("offline"));
        });
        await settled();
        expect(toastMock.success).not.toHaveBeenCalled();
        expect(toastMock.error).not.toHaveBeenCalled();
      },
    );

    it.each([
      ["fails", false],
      ["does not list the practice", true],
    ])(
      "the practice id changes while the read again of a saved opening is in flight: no toast when it %s",
      async (_n, resolves) => {
        const read = deferred<unknown>();
        apiMock.post.mockResolvedValue(CREATED);
        const view = await shown(OPEN_READ());
        apiMock.get.mockReturnValueOnce(read.promise);
        await openForm();
        await userEvent.click(openIt());
        await waitFor(() => expect(getsOf()).toBe(2));
        apiMock.get.mockResolvedValueOnce(READ_11);
        view.rerender(<PracticeLeadsTo practiceId={11} canEdit cockpit />);
        await screen.findByText("Zz eleven");
        await act(async () => {
          if (resolves) read.resolve(OPEN_READ());
          else read.reject(new Error("offline"));
        });
        await settled();
        expect(toastMock.success).not.toHaveBeenCalled();
      },
    );

    it("the next press writes to the new practice", async () => {
      await tenWithAnOpeningInFlightThenEleven();
      apiMock.post.mockReset();
      apiMock.post.mockResolvedValue(CREATED);
      apiMock.get.mockResolvedValue(READ_11);
      await openForm("Zz eleven");
      await userEvent.click(openIt("Zz eleven"));
      expect(apiMock.post).toHaveBeenCalledWith(
        openUrlOf(5, 11),
        expect.objectContaining({ practice_type_id: 105 }),
      );
    });

    it.each([
      ["resolves", true],
      ["is refused", false],
    ])(
      "an unmount with the opening in flight that %s: nothing",
      async (_n, ok) => {
        const write = deferred<unknown>();
        apiMock.post.mockReturnValue(write.promise);
        const view = await shown(OPEN_READ());
        await openForm();
        await userEvent.click(openIt());
        view.unmount();
        await act(async () => {
          if (ok) write.resolve(CREATED);
          else write.reject(refusal("practice_closed", CLOSED));
        });
        await settled();
        expect(getsOf()).toBe(1);
        expect(toastMock.error).not.toHaveBeenCalled();
        expect(toastMock.success).not.toHaveBeenCalled();
      },
    );
  });

  describe("the sentence of the counts", () => {
    it("names the rows of Opened after the set aside part", async () => {
      apiMock.put.mockResolvedValue({});
      await shown(SIMPLE);
      apiMock.get.mockResolvedValue(
        acting(
          [stored("yes", "confirmed")],
          [
            link(1, "Zz first", { decision: decided("later") }),
            link(2, "Zz second", {
              ...WAITS,
              one_per: "person",
              opened: [entry(31), entry(32)],
            }),
            link(3, "Zz third", { one_per: "person", opened: [entry(33)] }),
            link(4, "Zz hidden", NO),
          ],
        ),
      );
      await userEvent.click(answerButton("Yes"));
      expect(statusText()).toBe(
        "1 suggested, 1 depending on an answer, 1 not relevant, 1 set aside, 3 opened.",
      );
    });

    it("names Opened alone, and says nothing of it without rows", async () => {
      apiMock.put.mockResolvedValue({});
      await shown(SIMPLE);
      apiMock.get.mockResolvedValue(
        acting(
          [stored("yes", "confirmed")],
          [link(1, "Zz first", { opened: [entry(31)] })],
        ),
      );
      await userEvent.click(answerButton("Yes"));
      expect(statusText()).toBe(
        "0 suggested, 0 depending on an answer, 0 not relevant, 1 opened.",
      );
      apiMock.get.mockResolvedValue(
        acting([stored("yes", "confirmed")], [link(1, "Zz first")]),
      );
      await userEvent.click(answerButton("No"));
      expect(statusText()).toBe(
        "1 suggested, 0 depending on an answer, 0 not relevant.",
      );
    });
  });

  describe("the focus of Open (rows 26 to 42, 46 and 47)", () => {
    const TWO_SUGGESTED = () =>
      acting([COMPANY_Q], [link(1, "Zz first"), link(2, "Zz second")]);
    const kickoffOf = (label: string) =>
      formOf(label).getByRole("checkbox", { name: KICKOFF });
    const focusedIn = (
      spy: { mock: { contexts: unknown[] } },
      root: HTMLElement,
    ) =>
      spy.mock.contexts.some(
        (context) => context instanceof Node && root.contains(context),
      );
    /** An opening whose answer is held back: the pressed button is gone or disabled, the focus lost. */
    const heldOpening = async (read: unknown = OPEN_READ()) => {
      const write = deferred<unknown>();
      apiMock.post.mockReturnValue(write.promise);
      await shown(read);
      await openForm();
      await userEvent.click(openIt());
      blurAway();
      return write;
    };

    it("row 26: Open puts the focus in the select when there are several types", async () => {
      await shown(acting([COMPANY_Q], [manyTypes(1, "Zz first")]));
      const form = await openForm();
      expect(
        form.getByRole("combobox", { name: "Which service?" }),
      ).toHaveFocus();
    });

    it("row 26: with one type and a timing, the timing checkbox; without, the kickoff checkbox", async () => {
      await shown(
        acting([COMPANY_Q], [link(1, "Zz first", { earliest: DECREE })]),
      );
      await openForm();
      expect(
        formOf("Zz first").getByRole("checkbox", { name: /timing/ }),
      ).toHaveFocus();
      cleanup();
      await shown(OPEN_READ());
      await openForm();
      expect(kickoffOf("Zz first")).toHaveFocus();
    });

    it.each([
      ["the select", "combobox", "Which service?"],
      ["the kickoff checkbox", "checkbox", KICKOFF],
      ["the timing checkbox", "checkbox", /timing/],
      ["Open it", "button", "Open it"],
      ["Cancel", "button", "Cancel"],
    ])(
      "row 27: Escape on %s gives the focus to Open",
      async (_n, role, name) => {
        await shown(
          acting([COMPANY_Q], [manyTypes(1, "Zz first", { earliest: DECREE })]),
        );
        const form = await openForm();
        await userEvent.selectOptions(form.getByRole("combobox"), "201");
        await userEvent.click(form.getByRole("checkbox", { name: /timing/ }));
        const control = form.getByRole(role, { name });
        control.focus();
        expect(control).toHaveFocus();
        await userEvent.keyboard("{Escape}");
        expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
        expect(inRow("Zz first", "Open")).toHaveFocus();
      },
    );

    it("row 28: Cancel gives the focus to Open", async () => {
      await shown(OPEN_READ());
      const form = await openForm();
      await userEvent.click(form.getByRole("button", { name: "Cancel" }));
      expect(inRow("Zz first", "Open")).toHaveFocus();
    });

    it("row 29: 201, the read lists the practice: the focus goes to its link", async () => {
      const write = await heldOpening();
      apiMock.get.mockResolvedValue(OPENED_READ());
      await act(async () => write.resolve(CREATED));
      await settled();
      expect(screen.getByRole("link", { name: "Zz opened" })).toHaveFocus();
      expect(toastMock.success).not.toHaveBeenCalled();
    });

    it("row 30: 200 already, the read lists the practice: the focus goes to its link", async () => {
      const write = await heldOpening();
      apiMock.get.mockResolvedValue(OPENED_READ());
      await act(async () => write.resolve(ALREADY));
      await settled();
      expect(screen.getByRole("link", { name: "Zz opened" })).toHaveFocus();
      expect(toastMock.success).not.toHaveBeenCalled();
    });

    it("row 31: 201, the read fails: the title takes the focus and the sentence is said", async () => {
      const write = await heldOpening();
      apiMock.get.mockRejectedValue(new Error("offline"));
      await act(async () => write.resolve(CREATED));
      await settled();
      expect(screen.getByRole("heading", { name: TITLE })).toHaveFocus();
      expect(toastMock.success).toHaveBeenCalledTimes(1);
      expect(toastMock.success).toHaveBeenCalledWith(
        "Zz first opened. Reload the page to see it in the list.",
      );
      expect(statusText()).toBe("Zz first opened.");
    });

    it("row 32: 201, the read does not list that practice: the title takes the focus", async () => {
      const write = await heldOpening();
      apiMock.get.mockResolvedValue(OPENED_READ(78));
      await act(async () => write.resolve(CREATED));
      await settled();
      expect(screen.getByRole("heading", { name: TITLE })).toHaveFocus();
      expect(toastMock.success).toHaveBeenCalledTimes(1);
      expect(toastMock.success).toHaveBeenCalledWith(
        "Zz first opened. Reload the page to see it in the list.",
      );
    });

    it.each(["client_busy", "acknowledgement_required", "request_id_reused"])(
      "row 33: a %s refusal gives the focus back to Open it, the form kept with its request_id",
      async (code) => {
        const write = deferred<unknown>();
        apiMock.post.mockReturnValueOnce(write.promise);
        apiMock.post.mockResolvedValue(CREATED);
        apiMock.get.mockResolvedValue(OPENED_READ());
        await shown(OPEN_READ());
        await openForm();
        await userEvent.click(kickoffOf("Zz first"));
        await userEvent.click(openIt());
        blurAway();
        await act(async () => write.reject(refusal(code, `Zz says ${code}.`)));
        await settled();
        expect(openIt()).toHaveFocus();
        expect(kickoffOf("Zz first")).toBeChecked();
        await userEvent.click(openIt());
        const ids = apiMock.post.mock.calls.map(
          (call) => (call[1] as { request_id: string }).request_id,
        );
        expect(ids).toEqual([uuidOf(1), uuidOf(1)]);
      },
    );

    it.each([
      ["a network error", new Error("offline")],
      ["a 500", new ApiError("Boom", 500, undefined)],
    ])(
      "row 34: %s gives the focus back to Open it, the form kept with its request_id",
      async (_n, error) => {
        const write = deferred<unknown>();
        apiMock.post.mockReturnValueOnce(write.promise);
        apiMock.post.mockResolvedValue(CREATED);
        apiMock.get.mockResolvedValue(OPENED_READ());
        await shown(OPEN_READ());
        await openForm();
        await userEvent.click(openIt());
        blurAway();
        await act(async () => write.reject(error));
        await settled();
        expect(openIt()).toHaveFocus();
        await userEvent.click(openIt());
        const ids = apiMock.post.mock.calls.map(
          (call) => (call[1] as { request_id: string }).request_id,
        );
        expect(ids).toEqual([uuidOf(1), uuidOf(1)]);
      },
    );

    it("row 35: a stale refusal whose read still draws the row in Suggested keeps Open it and the form", async () => {
      const write = await heldOpening();
      apiMock.get.mockResolvedValue(OPEN_READ());
      await act(async () =>
        write.reject(refusal("link_already_opened", "Zz says so.")),
      );
      await settled();
      expect(getsOf()).toBe(2);
      expect(openIt()).toHaveFocus();
    });

    it.each([
      [
        "the practice is closed",
        () => acting([COMPANY_Q], ROW_LINKS(), { closed: true }),
      ],
      [
        "can_act is false",
        () => acting([COMPANY_Q], ROW_LINKS(), { can_act: false }),
      ],
      [
        "the link does not apply",
        () =>
          acting(
            [COMPANY_Q],
            [link(1, "Zz first", NO), ...ROW_LINKS().slice(1)],
          ),
      ],
      ["the link is now drawn in Opened only", () => OPENED_READ()],
      [
        "the link's group has no type any more",
        () =>
          acting(
            [COMPANY_Q],
            [
              link(1, "Zz first", {
                to: { key: "zz_group_1", label: "Zz first", types: [] },
              }),
            ],
          ),
      ],
    ])(
      "row 36: a stale refusal, then %s: no form, the title takes the focus",
      async (_n, again) => {
        const write = await heldOpening();
        apiMock.get.mockResolvedValue(again());
        await act(async () =>
          write.reject(refusal("link_does_not_apply", "Zz says so.")),
        );
        await settled();
        expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
        if (_n === "the link's group has no type any more")
          expect(
            within(rowOf("Zz first")).queryByRole("button", { name: "Open" }),
          ).toBeNull();
        expect(screen.getByRole("heading", { name: TITLE })).toHaveFocus();
      },
    );

    it("row 47: type_not_in_group, the chosen service is gone from a link that still has several: the title, the form kept, nothing chosen", async () => {
      const write = deferred<unknown>();
      apiMock.post.mockReturnValueOnce(write.promise);
      apiMock.post.mockResolvedValue(CREATED);
      await shown(acting([COMPANY_Q], [manyTypes(1, "Zz first")]));
      const form = await openForm();
      await userEvent.selectOptions(form.getByRole("combobox"), "201");
      await userEvent.click(openIt());
      blurAway();
      apiMock.get.mockResolvedValue(
        acting(
          [COMPANY_Q],
          [
            manyTypes(1, "Zz first", {
              to: {
                key: "zz_group_1",
                label: "Zz first",
                types: [
                  TYPES_AB[1],
                  { id: 203, code: "zz_c", name: "Zz service C" },
                ],
              },
            }),
          ],
        ),
      );
      await act(async () =>
        write.reject(refusal("type_not_in_group", "Zz says so.")),
      );
      await settled();
      const select = formOf("Zz first").getByRole("combobox");
      expect(select).toHaveValue("");
      expect(openIt()).toBeDisabled();
      expect(screen.getByRole("heading", { name: TITLE })).toHaveFocus();
      await userEvent.selectOptions(select, "203");
      await userEvent.click(openIt());
      const requests = apiMock.post.mock.calls.map(
        (call) => call[1] as { request_id: string; practice_type_id: number },
      );
      expect(requests).toHaveLength(2);
      expect(requests[1].request_id).toBe(requests[0].request_id);
      expect(requests[1].practice_type_id).toBe(203);
    });

    it("row 46: an answer whose read again leaves the row in Suggested without a type: no form, no Open, the focus stays on the answer", async () => {
      const put = deferred<unknown>();
      apiMock.put.mockReturnValue(put.promise);
      await shown(OPEN_READ());
      await openForm();
      await userEvent.click(answerButton("Yes"));
      apiMock.get.mockResolvedValue(
        acting(
          [stored("yes", "confirmed")],
          [
            link(1, "Zz first", {
              to: { key: "zz_group_1", label: "Zz first", types: [] },
            }),
          ],
        ),
      );
      await act(async () => put.resolve({}));
      await settled();
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      expect(
        within(rowOf("Zz first")).getByRole("button", { name: "Later" }),
      ).toBeTruthy();
      expect(
        within(rowOf("Zz first")).queryByRole("button", { name: "Open" }),
      ).toBeNull();
      expect(answerButton("Yes")).toHaveFocus();
    });

    it("row 37: a form on a row that moves to Depends on an answer is gone, and does not come back", async () => {
      const spy = vi.spyOn(HTMLElement.prototype, "focus");
      try {
        const put = deferred<unknown>();
        apiMock.put.mockReturnValue(put.promise);
        await shown(OPEN_READ());
        await openForm();
        const formEl = screen.getByTestId("leads-to-open-form");
        spy.mockClear();
        await userEvent.click(answerButton("Yes"));
        apiMock.get.mockResolvedValue(
          acting(
            [stored("yes", "confirmed")],
            [link(1, "Zz first", WAITS), link(2, "Zz second", WAITS)],
          ),
        );
        await act(async () => put.resolve({}));
        await settled();
        expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
        expect(answerButton("Yes")).toHaveFocus();
        expect(focusedIn(spy, formEl)).toBe(false);
        apiMock.put.mockReset();
        apiMock.put.mockResolvedValue({});
        apiMock.get.mockResolvedValue(OPEN_READ());
        await userEvent.click(answerButton("No"));
        expect(screen.getByText("Zz first")).toBeTruthy();
        expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
        expect(focusedIn(spy, formEl)).toBe(false);
      } finally {
        spy.mockRestore();
      }
    });

    it("row 38: Later on another row leaves the open form, its state and its focus alone", async () => {
      const spy = vi.spyOn(HTMLElement.prototype, "focus");
      try {
        const put = deferred<unknown>();
        apiMock.put.mockReturnValue(put.promise);
        await shown(TWO_SUGGESTED());
        await openForm();
        await userEvent.click(kickoffOf("Zz first"));
        const formEl = screen.getByTestId("leads-to-open-form");
        spy.mockClear();
        await userEvent.click(inRow("Zz second", "Later"));
        await act(async () =>
          put.resolve(
            acting(
              [COMPANY_Q],
              [
                link(1, "Zz first"),
                link(2, "Zz second", { decision: decided("later") }),
              ],
            ),
          ),
        );
        await settled();
        expect(kickoffOf("Zz first")).toBeChecked();
        expect(
          within(rowOf("Zz second")).getByRole("button", {
            name: "Bring back",
          }),
        ).toHaveFocus();
        expect(focusedIn(spy, formEl)).toBe(false);
      } finally {
        spy.mockRestore();
      }
    });

    it("row 39: Open on another row moves the one form there and focuses its first control", async () => {
      await shown(TWO_SUGGESTED());
      await userEvent.click(inRow("Zz first", "Not needed"));
      await userEvent.type(
        screen.getByLabelText("Why is it not needed?"),
        "abc",
      );
      await userEvent.click(inRow("Zz second", "Open"));
      expect(screen.queryByLabelText("Why is it not needed?")).toBeNull();
      expect(kickoffOf("Zz second")).toHaveFocus();
    });

    it("row 40: Not needed on the row of an open form replaces it and focuses the text area", async () => {
      await shown(OPEN_READ());
      await openForm();
      await userEvent.click(inRow("Zz first", "Not needed"));
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      expect(screen.getByLabelText("Why is it not needed?")).toHaveFocus();
    });

    it("row 41: Open on a row whose form is open moves nothing and leaves no request behind", async () => {
      const spy = vi.spyOn(HTMLElement.prototype, "focus");
      try {
        await shown(OPEN_READ());
        await openForm();
        await userEvent.click(kickoffOf("Zz first"));
        const formEl = screen.getByTestId("leads-to-open-form");
        spy.mockClear();
        const button = inRow("Zz first", "Open");
        await userEvent.click(button);
        expect(button).toHaveFocus();
        expect(kickoffOf("Zz first")).toBeChecked();
        expect(focusedIn(spy, formEl)).toBe(false);
        expect(uuid).toHaveBeenCalledTimes(1);
      } finally {
        spy.mockRestore();
      }
    });

    it("row 42: the focus the person put outside the block is left there after a 201", async () => {
      const write = deferred<unknown>();
      apiMock.post.mockReturnValue(write.promise);
      await shown(OPEN_READ());
      await openForm();
      await userEvent.click(openIt());
      const elsewhere = screen.getByRole("button", { name: "Elsewhere" });
      elsewhere.focus();
      apiMock.get.mockResolvedValue(OPENED_READ());
      await act(async () => write.resolve(CREATED));
      await settled();
      expect(elsewhere).toHaveFocus();
    });
  });

  describe("a 403 on an opening (rows 43 to 45)", () => {
    const FORBIDDEN_SENTENCE = "You cannot open a service from this practice.";
    const forbidden = () => new ApiError("Forbidden", 403, FORBIDDEN);
    const held = async () => {
      const write = deferred<unknown>();
      apiMock.post.mockReturnValueOnce(write.promise);
      apiMock.post.mockResolvedValue(CREATED);
      await shown(OPEN_READ());
      await openForm();
      await userEvent.click(
        formOf("Zz first").getByRole("checkbox", { name: KICKOFF }),
      );
      await userEvent.click(openIt());
      blurAway();
      return write;
    };
    const ids = () =>
      apiMock.post.mock.calls.map(
        (call) => (call[1] as { request_id: string }).request_id,
      );

    it("row 43: the read again says the person cannot act: its sentence, one GET, no form and no action, the title", async () => {
      const write = await held();
      apiMock.get.mockResolvedValue(
        acting([COMPANY_Q], ROW_LINKS(), { can_act: false }),
      );
      await act(async () => write.reject(forbidden()));
      await settled();
      expect(toastMock.error).toHaveBeenCalledTimes(1);
      expect(toastMock.error).toHaveBeenCalledWith(FORBIDDEN_SENTENCE);
      expect(getsOf()).toBe(2);
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      expect(screen.queryByRole("button", { name: "Open" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Later" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Not needed" })).toBeNull();
      expect(screen.getByRole("heading", { name: TITLE })).toHaveFocus();
    });

    it("row 44: the read again still lets the person act: the form stays, the same request_id, Open it takes the lost focus", async () => {
      const write = await held();
      apiMock.get.mockResolvedValue(OPEN_READ());
      await act(async () => write.reject(forbidden()));
      await settled();
      expect(toastMock.error).toHaveBeenCalledWith(FORBIDDEN_SENTENCE);
      expect(getsOf()).toBe(2);
      expect(openIt()).toHaveFocus();
      expect(
        formOf("Zz first").getByRole("checkbox", { name: KICKOFF }),
      ).toBeChecked();
      await userEvent.click(openIt());
      expect(ids()).toEqual([uuidOf(1), uuidOf(1)]);
      expect(apiMock.post.mock.calls[1][1]).toMatchObject({
        notify_client: true,
      });
    });

    it("a 403 whose detail is text, as the live route sends it: the same sentence, the block reads again, the form and its request_id stay", async () => {
      const write = await held();
      apiMock.get.mockResolvedValue(OPEN_READ());
      await act(async () =>
        write.reject(new ApiError("Forbidden", 403, { detail: "Forbidden" })),
      );
      await settled();
      expect(toastMock.error).toHaveBeenCalledTimes(1);
      expect(toastMock.error).toHaveBeenCalledWith(FORBIDDEN_SENTENCE);
      expect(getsOf()).toBe(2);
      expect(screen.getByTestId("leads-to-open-form")).toBeTruthy();
      await userEvent.click(openIt());
      expect(ids()).toEqual([uuidOf(1), uuidOf(1)]);
    });

    it.each([
      ["a 403", () => forbidden(), FORBIDDEN_SENTENCE],
      [
        "a stale refusal",
        () => refusal("case_changed", "Zz says so."),
        "Zz says so.",
      ],
    ])(
      "while the read again after %s is in flight every control of the block is disabled",
      async (_name, error, sentence) => {
        const write = await held();
        const again = deferred<unknown>();
        apiMock.get.mockReturnValue(again.promise);
        await act(async () => write.reject(error()));
        await settled();
        expect(toastMock.error).toHaveBeenCalledTimes(1);
        expect(toastMock.error).toHaveBeenCalledWith(sentence);
        expect(blockControls().length).toBeGreaterThan(0);
        for (const control of blockControls()) expect(control).toBeDisabled();
        await act(async () => again.resolve(OPEN_READ()));
        await settled();
        expect(openIt()).toBeEnabled();
      },
    );

    it("row 45: the read again fails: what is drawn is kept, the form and its request_id, Open it takes the lost focus", async () => {
      const write = await held();
      apiMock.get.mockRejectedValue(new Error("offline"));
      await act(async () => write.reject(forbidden()));
      await settled();
      expect(getsOf()).toBe(2);
      expect(screen.getByTestId("leads-to-suggested")).toBeTruthy();
      expect(openIt()).toHaveFocus();
      expect(
        formOf("Zz first").getByRole("checkbox", { name: KICKOFF }),
      ).toBeChecked();
      apiMock.get.mockResolvedValue(OPENED_READ());
      await userEvent.click(openIt());
      expect(ids()).toEqual([uuidOf(1), uuidOf(1)]);
      expect(apiMock.post.mock.calls[1][1]).toMatchObject({
        notify_client: true,
      });
    });
  });
  describe("what a read again does to the form of Open", () => {
    it("the person can no longer act and then can again: the form does not come back, and a new Open is a new request", async () => {
      apiMock.put.mockResolvedValue({});
      apiMock.post.mockResolvedValue(CREATED);
      await shown(OPEN_READ());
      await openForm();
      await userEvent.click(
        formOf("Zz first").getByRole("checkbox", { name: KICKOFF }),
      );
      apiMock.get.mockResolvedValue(
        acting([COMPANY_Q], ROW_LINKS(), { can_act: false }),
      );
      await userEvent.click(answerButton("Yes"));
      await settled();
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      expect(screen.queryByRole("button", { name: "Open" })).toBeNull();
      apiMock.get.mockResolvedValue(OPEN_READ());
      await userEvent.click(answerButton("No"));
      await settled();
      expect(inRow("Zz first", "Open")).toBeEnabled();
      expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
      await openForm();
      expect(
        formOf("Zz first").getByRole("checkbox", { name: KICKOFF }),
      ).not.toBeChecked();
      await userEvent.click(openIt());
      expect(apiMock.post).toHaveBeenCalledTimes(1);
      expect(apiMock.post).toHaveBeenCalledWith(
        openUrlOf(1),
        expect.objectContaining({
          request_id: uuidOf(2),
          notify_client: false,
        }),
      );
    });

    it("after a saved opening, a second form of Open keeps what the person changes in it", async () => {
      const first = link(1, "Zz first");
      const second = link(2, "Zz second");
      apiMock.post.mockResolvedValue(CREATED);
      await shown(acting([COMPANY_Q], [first, second]));
      apiMock.get.mockResolvedValue(
        acting(
          [COMPANY_Q],
          [link(1, "Zz first", { opened: [entry(77)] }), second],
        ),
      );
      await openForm();
      await userEvent.click(openIt());
      await settled();
      await openForm("Zz second");
      await userEvent.click(
        formOf("Zz second").getByRole("checkbox", { name: KICKOFF }),
      );
      expect(screen.getByTestId("leads-to-open-form")).toBeTruthy();
      expect(
        formOf("Zz second").getByRole("checkbox", { name: KICKOFF }),
      ).toBeChecked();
      await userEvent.click(openIt("Zz second"));
      expect(apiMock.post).toHaveBeenCalledTimes(2);
      expect(apiMock.post.mock.calls[1][1]).toMatchObject({
        request_id: uuidOf(2),
        notify_client: true,
      });
    });

    it("Not needed on a suggested link whose group has no type opens its form and saves", async () => {
      const read = acting(
        [COMPANY_Q],
        [
          link(1, "Zz first", {
            to: { key: "zz_group_1", label: "Zz first", types: [] },
          }),
        ],
      );
      apiMock.put.mockResolvedValue(read);
      await shown(read);
      expect(inRow("Zz first", "Later")).toBeEnabled();
      expect(inRow("Zz first", "Not needed")).toBeEnabled();
      expect(
        within(rowOf("Zz first")).queryByRole("button", { name: "Open" }),
      ).toBeNull();
      await userEvent.click(inRow("Zz first", "Not needed"));
      const area = screen.getByLabelText("Why is it not needed?");
      expect(area).toHaveFocus();
      await userEvent.type(area, "Zz reason.");
      await userEvent.click(inRow("Zz first", "Save"));
      expect(apiMock.put).toHaveBeenCalledTimes(1);
      expect(apiMock.put).toHaveBeenCalledWith(decisionUrl(1), {
        state: "not_needed",
        reason: "Zz reason.",
      });
    });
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

  it("a 403 whose detail is text, as the live route sends it: the decision's sentence, and the block reads again", async () => {
    apiMock.put.mockRejectedValue(
      new ApiError("Forbidden", 403, { detail: "Forbidden" }),
    );
    await shown(ACT());
    apiMock.get.mockResolvedValue(cannotAct());
    await userEvent.click(inRow("Zz first", "Later"));
    expect(toastMock.error).toHaveBeenCalledTimes(1);
    expect(toastMock.error).toHaveBeenCalledWith(FORBIDDEN_SENTENCE);
    expect(getsOf()).toBe(2);
    expect(
      within(screen.getByTestId("practice-leads-to")).queryByRole("button", {
        name: "Later",
      }),
    ).toBeNull();
  });

  it("while the read again after a 403 is in flight the sentence is already said and every control of the block is disabled", async () => {
    const write = deferred<unknown>();
    const again = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT());
    apiMock.get.mockReturnValue(again.promise);
    await userEvent.click(inRow("Zz first", "Later"));
    await act(async () =>
      write.reject(new ApiError("Forbidden", 403, FORBIDDEN)),
    );
    await settled();
    expect(toastMock.error).toHaveBeenCalledTimes(1);
    expect(toastMock.error).toHaveBeenCalledWith(FORBIDDEN_SENTENCE);
    expect(blockControls().length).toBeGreaterThan(0);
    for (const control of blockControls()) expect(control).toBeDisabled();
    await act(async () => again.resolve(ACT()));
    await settled();
    expect(inRow("Zz first", "Later")).toBeEnabled();
    expect(getsOf()).toBe(2);
  });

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

describe("accepted write notifications", () => {
  beforeEach(() => {
    apiMock.post.mockReset();
    apiMock.delete.mockReset();
  });
  it("notifies once after an answer and not on either read", async () => {
    const changed = vi.fn();
    const reread = deferred<unknown>();
    apiMock.put.mockResolvedValue({});
    await shown(SIMPLE, { onChanged: changed });
    expect(changed).not.toHaveBeenCalled();
    apiMock.get.mockReturnValue(reread.promise);
    await userEvent.click(answerButton("Yes"));
    expect(changed).toHaveBeenCalledTimes(1);
    await act(async () => reread.resolve(SIMPLE));
    expect(changed).toHaveBeenCalledTimes(1);
  });
  it("notifies only after a pending decision and ignores a second press", async () => {
    const changed = vi.fn();
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT(), { onChanged: changed });
    const button = inRow("Zz first", "Later");
    await userEvent.click(button);
    await userEvent.click(button);
    expect(apiMock.put).toHaveBeenCalledTimes(1);
    expect(changed).not.toHaveBeenCalled();
    await act(async () => write.resolve(firstLater()));
    expect(changed).toHaveBeenCalledTimes(1);
  });

  it("does not notify for a press that the busy guard stops", async () => {
    const changed = vi.fn();
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    await shown(ACT(), { onChanged: changed });
    const button = inRow("Zz first", "Later");
    // Two presses in one tick: the second arrives before the block has drawn itself busy.
    act(() => {
      fireEvent.click(button);
      fireEvent.click(button);
    });
    expect(apiMock.put).toHaveBeenCalledTimes(1);
    expect(changed).not.toHaveBeenCalled();
    await act(async () => write.resolve(firstLater()));
    expect(changed).toHaveBeenCalledTimes(1);
  });
  it("notifies once after Later", async () => {
    const changed = vi.fn();
    apiMock.put.mockResolvedValue(firstLater());
    await shown(ACT(), { onChanged: changed });
    await userEvent.click(inRow("Zz first", "Later"));
    expect(changed).toHaveBeenCalledTimes(1);
  });
  it("notifies once after Not needed with a reason", async () => {
    const changed = vi.fn();
    apiMock.put.mockResolvedValue(firstLater());
    await shown(ACT(), { onChanged: changed });
    await userEvent.click(inRow("Zz first", "Not needed"));
    await userEvent.type(
      screen.getByLabelText("Why is it not needed?"),
      "Zz reason",
    );
    await userEvent.click(inRow("Zz first", "Save"));
    expect(changed).toHaveBeenCalledTimes(1);
  });
  it("notifies once after taking a decision back", async () => {
    const changed = vi.fn();
    apiMock.delete.mockResolvedValue(ACT());
    await shown(firstLater(), { onChanged: changed });
    await userEvent.click(inRow("Zz first", "Bring back"));
    expect(changed).toHaveBeenCalledTimes(1);
  });
  it.each([
    ["created", CREATED],
    ["already", ALREADY],
  ])("notifies once after Open: %s", async (_kind, body) => {
    const changed = vi.fn();
    apiMock.post.mockResolvedValue(body);
    await shown(OPEN_READ(), { onChanged: changed });
    apiMock.get.mockResolvedValue(OPENED_READ());
    await userEvent.click(inRow("Zz first", "Open"));
    await userEvent.click(openIt());
    expect(changed).toHaveBeenCalledTimes(1);
  });
  it("does not notify after a refused decision", async () => {
    const changed = vi.fn();
    apiMock.put.mockRejectedValue(new Error("Zz failure"));
    await shown(ACT(), { onChanged: changed });
    await userEvent.click(inRow("Zz first", "Later"));
    expect(changed).not.toHaveBeenCalled();
  });
  it("does not notify after a refused opening", async () => {
    const changed = vi.fn();
    apiMock.post.mockRejectedValue(new Error("Zz failure"));
    await shown(OPEN_READ(), { onChanged: changed });
    await userEvent.click(inRow("Zz first", "Open"));
    await userEvent.click(openIt());
    expect(changed).not.toHaveBeenCalled();
  });
  it("notifies once when an accepted write finishes after unmount", async () => {
    const changed = vi.fn();
    const write = deferred<unknown>();
    apiMock.put.mockReturnValue(write.promise);
    const view = await shown(SIMPLE, { onChanged: changed });
    await userEvent.click(answerButton("Yes"));
    view.unmount();
    await act(async () => write.resolve({}));
    expect(changed).toHaveBeenCalledTimes(1);
  });
  it("keeps an accepted write accepted when the listener throws", async () => {
    const changed = vi.fn(() => {
      throw new Error("Zz listener");
    });
    apiMock.put.mockResolvedValue(firstLater());
    await shown(ACT(), { onChanged: changed });
    await userEvent.click(inRow("Zz first", "Later"));
    expect(changed).toHaveBeenCalledTimes(1);
    expect(inRow("Zz first", "Bring back")).toBeInTheDocument();
    expect(toastMock.error).not.toHaveBeenCalled();
  });
});

// ---- period links (B3-9): the picker, the request, the words after an opening ----------------

const heldBy = (n: number) => ({ practice_id: n });
const HIDDEN = { hidden: true };
const offeredEntry = (key: string, over: object = {}) => ({
  period_key: key,
  period_label: key,
  due_date: null,
  overdue: false,
  dates: [{ ignored: true }],
  held_by: null,
  ...over,
});
const periodsFixture = (over: object = {}) => ({
  duty_key: "zz_duty",
  unit: "year",
  company: { id: 5, name: "Zz Example One Ltd" },
  company_candidates: [],
  offered: [
    offeredEntry("FY2025", { due_date: "2026-03-31", overdue: true }),
    offeredEntry("FY2026", { held_by: heldBy(7) }),
    offeredEntry("FY2027"),
    offeredEntry("FY2028", { held_by: HIDDEN }),
  ],
  covered_periods: [],
  ...over,
});
const periodLink = (over: object = {}) =>
  link(1, "Zz first", {
    one_per: "period",
    period: "year",
    periods: periodsFixture(),
    ...over,
  });
const periodRead = (over: object = {}) =>
  acting([COMPANY_Q], [periodLink(over)]);
const PERIOD_OPENED = {
  ...CREATED,
  claimed: ["FY2027"],
  already_claimed: [
    { period_key: "FY2026", held_by: heldBy(7) },
    { period_key: "2027-Q2", held_by: HIDDEN },
  ],
};
const afterOpening = () =>
  periodRead({
    opened: [entry(77)],
    periods: periodsFixture({
      offered: [
        offeredEntry("FY2027", { held_by: heldBy(77) }),
        offeredEntry("FY2026", { held_by: heldBy(7) }),
      ],
      covered_periods: [
        { period_key: "FY2026", held_by: heldBy(7) },
        { period_key: "FY2027", held_by: heldBy(77) },
      ],
    }),
  });
const CANDIDATES = [
  { id: 8, name: "Zz Eight Ltd" },
  { id: 9, name: "Zz Nine Ltd" },
];
const bodiesOf = () =>
  apiMock.post.mock.calls.map(
    (call) => call[1] as Record<string, unknown> & { request_id: string },
  );

describe("period links", () => {
  let counter = 0;
  let uuid: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    counter = 0;
    apiMock.post.mockReset();
    uuid = vi.spyOn(crypto, "randomUUID").mockImplementation(() => {
      counter += 1;
      return uuidOf(counter);
    });
  });

  afterEach(() => {
    uuid.mockRestore();
  });

  const openPicker = async () => {
    await userEvent.click(inRow("Zz first", "Open"));
    return formOf("Zz first");
  };
  const box = (name: string) => screen.getByRole("checkbox", { name });
  const tickOf = async (name: string) => userEvent.click(box(name));

  it("P1: a case link and a period link without periods draw no picker and send today's body", async () => {
    for (const make of [
      () => link(1, "Zz first"),
      () => periodLink({ periods: null }),
    ]) {
      apiMock.post.mockResolvedValue(CREATED);
      await shown(acting([COMPANY_Q], [make()]));
      const form = await openPicker();
      expect(form.queryByRole("group", { name: "Which periods?" })).toBeNull();
      await userEvent.click(openIt());
      expect(apiMock.post).toHaveBeenLastCalledWith(openUrlOf(1), {
        practice_type_id: 101,
        request_id: expect.stringMatching(UUID_SHAPE),
        notify_client: false,
      });
      cleanup();
    }
  });

  it("P2: lists every offered period in order, with dates, holders and no undefined", async () => {
    await shown(periodRead());
    const form = await openPicker();
    const group = form.getByRole("group", { name: "Which periods?" });
    const boxes = within(group).getAllByRole("checkbox");
    expect(boxes.map((b) => b.closest("label")?.textContent)).toEqual([
      "FY2025 · due 2026-03-31 · overdue",
      "FY2026",
      "FY2027",
      "FY2028",
    ]);
    expect(boxes.map((b) => (b as HTMLInputElement).disabled)).toEqual([
      false,
      true,
      false,
      true,
    ]);
    expect(boxes.map((b) => (b as HTMLInputElement).checked)).toEqual([
      false,
      false,
      false,
      false,
    ]);
    const holder = form.getByRole("link", { name: "Held by practice #7" });
    expect(holder).toHaveAttribute("href", "/process/7");
    expect(form.getByText("Held by another practice").closest("a")).toBeNull();
    expect(document.body.textContent).not.toMatch(/undefined/);
  });

  it("P2b: the first offered period is held: the focus lands on the first free period, not lost on the disabled box", async () => {
    await shown(
      periodRead({
        periods: periodsFixture({
          offered: [
            offeredEntry("FY2025", { held_by: heldBy(7) }),
            offeredEntry("FY2026", { held_by: HIDDEN }),
            offeredEntry("FY2027"),
            offeredEntry("FY2028"),
          ],
        }),
      }),
    );
    await openPicker();
    expect(box("FY2025")).toBeDisabled();
    expect(box("FY2027")).toHaveFocus();
    expect(document.activeElement).not.toBe(document.body);
  });

  it("P3: a held period cannot be ticked and Open it follows the selection", async () => {
    apiMock.post.mockResolvedValue(CREATED);
    apiMock.get.mockResolvedValue(afterOpening());
    await shown(periodRead());
    await openPicker();
    expect(openIt()).toBeDisabled();
    await userEvent.click(box("FY2026"));
    expect(box("FY2026")).not.toBeChecked();
    expect(openIt()).toBeDisabled();
    await tickOf("FY2027");
    expect(openIt()).toBeEnabled();
    await tickOf("FY2027");
    expect(openIt()).toBeDisabled();
    expect(apiMock.post).not.toHaveBeenCalled();
  });

  it("P4: the company is a line, a choice or a refusal, and company_id follows", async () => {
    apiMock.post.mockResolvedValue(CREATED);
    apiMock.get.mockResolvedValue(afterOpening());
    await shown(periodRead());
    let form = await openPicker();
    expect(form.getByText("Company: Zz Example One Ltd")).toBeTruthy();
    expect(form.queryByRole("combobox", { name: "Which company?" })).toBeNull();
    await tickOf("FY2027");
    await userEvent.click(openIt());
    expect(bodiesOf()[0]).not.toHaveProperty("company_id");
    cleanup();
    apiMock.post.mockClear();

    const ask = periodsFixture({
      company: null,
      company_candidates: CANDIDATES,
    });
    await shown(periodRead({ periods: ask }));
    form = await openPicker();
    await tickOf("FY2027");
    expect(openIt()).toBeDisabled();
    await userEvent.selectOptions(
      form.getByRole("combobox", { name: "Which company?" }),
      "Zz Nine Ltd",
    );
    expect(openIt()).toBeEnabled();
    await userEvent.click(openIt());
    expect(bodiesOf()[0].company_id).toBe(9);
    cleanup();

    const none = periodsFixture({ company: null, company_candidates: [] });
    await shown(periodRead({ periods: none }));
    form = await openPicker();
    await tickOf("FY2027");
    expect(
      form.getByText(
        "No active company is linked to this client: link one before opening this service.",
      ),
    ).toBeTruthy();
    expect(openIt()).toBeDisabled();
  });

  it("P4b: no period offered says so and keeps Open it disabled", async () => {
    await shown(periodRead({ periods: periodsFixture({ offered: [] }) }));
    const form = await openPicker();
    expect(
      form.getByText("No period is offered for this service."),
    ).toBeTruthy();
    expect(form.queryByRole("group", { name: "Which periods?" })).toBeNull();
    expect(openIt()).toBeDisabled();
  });

  it("P5: the body is exact and ascending whatever the ticking order", async () => {
    apiMock.post.mockResolvedValue(CREATED);
    apiMock.get.mockResolvedValue(afterOpening());
    await shown(periodRead({ earliest: DECREE }));
    const form = await openPicker();
    await tickOf("FY2027");
    await tickOf("FY2025 · due 2026-03-31 · overdue");
    expect(openIt()).toBeDisabled();
    await userEvent.click(
      form.getByRole("checkbox", { name: `I have read the timing: ${DECREE}` }),
    );
    await userEvent.click(openIt());
    expect(apiMock.post).toHaveBeenCalledWith(openUrlOf(1), {
      practice_type_id: 101,
      request_id: uuidOf(3),
      acknowledged: true,
      periods: ["FY2025", "FY2027"],
      notify_client: false,
    });
  });

  it("P6: a new request id for every change of periods or company, none for the type or the boxes", async () => {
    const types = { key: "zz_group_1", label: "Zz first", types: TYPES_AB };
    const ask = periodsFixture({
      company: null,
      company_candidates: CANDIDATES,
    });
    await shown(periodRead({ to: types, periods: ask }));
    const form = await openPicker();
    expect(uuid).toHaveBeenCalledTimes(1);
    await userEvent.selectOptions(
      form.getByRole("combobox", { name: "Which service?" }),
      "Zz service B",
    );
    await userEvent.click(form.getByRole("checkbox", { name: KICKOFF }));
    await userEvent.click(form.getByRole("checkbox", { name: KICKOFF }));
    expect(uuid).toHaveBeenCalledTimes(1);
    await tickOf("FY2027");
    expect(uuid).toHaveBeenCalledTimes(2);
    await tickOf("FY2027");
    expect(uuid).toHaveBeenCalledTimes(3);
    await tickOf("FY2027");
    expect(uuid).toHaveBeenCalledTimes(4);
    await userEvent.selectOptions(
      form.getByRole("combobox", { name: "Which company?" }),
      "Zz Eight Ltd",
    );
    expect(uuid).toHaveBeenCalledTimes(5);
    apiMock.post.mockRejectedValue(new Error("offline"));
    await userEvent.click(openIt());
    await userEvent.click(openIt());
    expect(bodiesOf()).toHaveLength(2);
    expect(bodiesOf()[1]).toEqual(bodiesOf()[0]);
    expect(bodiesOf()[0].request_id).toBe(uuidOf(5));
    await tickOf("FY2025 · due 2026-03-31 · overdue");
    await userEvent.click(openIt());
    expect(bodiesOf()[2].request_id).toBe(uuidOf(6));
    expect(bodiesOf()[2].periods).toEqual(["FY2025", "FY2027"]);
  });

  it("P7: the kickoff box starts unticked, the body says false, ticking still sends true", async () => {
    apiMock.post.mockResolvedValue(CREATED);
    apiMock.get.mockResolvedValue(afterOpening());
    await shown(periodRead());
    const form = await openPicker();
    expect(form.getByRole("checkbox", { name: KICKOFF })).not.toBeChecked();
    await tickOf("FY2027");
    await userEvent.click(openIt());
    expect(bodiesOf()[0].notify_client).toBe(false);
    cleanup();
    apiMock.post.mockClear();
    await shown(periodRead());
    const second = await openPicker();
    await tickOf("FY2027");
    await userEvent.click(second.getByRole("checkbox", { name: KICKOFF }));
    await userEvent.click(openIt());
    expect(bodiesOf()[0].notify_client).toBe(true);
  });

  it("P8: says what the opening covers and what was held, visibly and in the status, then clears it", async () => {
    apiMock.post.mockResolvedValue(PERIOD_OPENED);
    apiMock.put.mockResolvedValue({});
    await shown(periodRead());
    await openPicker();
    await tickOf("FY2027");
    apiMock.get.mockResolvedValue(afterOpening());
    await userEvent.click(openIt());
    const words =
      "Zz first opened. Covers FY2027. Already held, not claimed: FY2026 (practice #7), 2027-Q2 (another practice).";
    const shownResult = screen.getByTestId("leads-to-claimed");
    expect(shownResult).toHaveTextContent(`${words} Practice #77`);
    expect(
      within(shownResult).getByRole("link", { name: "Practice #77" }),
    ).toHaveAttribute("href", "/process/77");
    expect(screen.getByRole("status")).toHaveTextContent(words);
    const suggested = within(screen.getByTestId("leads-to-suggested"));
    expect(suggested.getByText(/^Covered:/)).toHaveTextContent(
      "Covered: FY2026 (practice #7), FY2027 (practice #77)",
    );
    apiMock.get.mockResolvedValue(afterOpening());
    await userEvent.click(answerButton("Yes"));
    expect(screen.queryByTestId("leads-to-claimed")).toBeNull();
  });

  it("P9: a replay says covered by the practice opened by this request, never that it is open", async () => {
    apiMock.get.mockResolvedValue(afterOpening());
    for (const [answer, expected] of [
      [
        { ...ALREADY, claimed: ["FY2027"], already_claimed: [] },
        "Zz first was already opened. Covered by the practice opened by this request: FY2027.",
      ],
      [
        { ...ALREADY, claimed: [], already_claimed: [] },
        "Zz first was already opened. None of the periods of this request is covered by that practice now.",
      ],
      [ALREADY, "Zz first was already opened."],
    ] as const) {
      apiMock.post.mockResolvedValue(answer);
      await shown(periodRead());
      await openPicker();
      await tickOf("FY2027");
      await userEvent.click(openIt());
      const said = screen.getByRole("status").textContent ?? "";
      expect(said).toBe(expected);
      expect(said).not.toMatch(/alive|is open|still open|now open/);
      cleanup();
    }
  });

  it("P10: malformed lists in the answer never throw and fall back to the plain sentence", async () => {
    apiMock.post.mockResolvedValue({
      ...CREATED,
      claimed: "FY2027",
      already_claimed: [{ held_by: HIDDEN }, "x", { period_key: "FY2026" }],
    });
    apiMock.get.mockResolvedValue(afterOpening());
    await shown(periodRead());
    await openPicker();
    await tickOf("FY2027");
    await userEvent.click(openIt());
    expect(screen.getByRole("status")).toHaveTextContent(/^Zz first opened\.$/);
    expect(toastMock.error).not.toHaveBeenCalled();
  });

  it("P11: the two period refusals toast the sentence and read again; other refusals do not", async () => {
    const taken = periodRead({
      periods: periodsFixture({
        offered: [
          offeredEntry("FY2027", { held_by: heldBy(99) }),
          offeredEntry("FY2029"),
        ],
      }),
    });
    for (const [code, message] of [
      ["periods_already_claimed", "Every period asked for is already held."],
      ["company_required", "Say which company this period is for."],
    ]) {
      apiMock.get.mockReset();
      apiMock.post.mockReset();
      toastMock.error.mockClear();
      apiMock.post.mockRejectedValue(refusal(code, message));
      await shown(periodRead());
      await openPicker();
      await tickOf("FY2027");
      apiMock.get.mockResolvedValue(taken);
      await userEvent.click(openIt());
      expect(toastMock.error).toHaveBeenCalledWith(message);
      expect(getsOf()).toBe(2);
      expect(screen.getByTestId("leads-to-open-form")).toBeTruthy();
      expect(box("FY2027")).toBeDisabled();
      expect(box("FY2027")).not.toBeChecked();
      expect(
        screen.getByRole("link", { name: "Held by practice #99" }),
      ).toBeTruthy();
      expect(openIt()).toBeDisabled();
      cleanup();
    }
    apiMock.get.mockReset();
    apiMock.post.mockReset();
    toastMock.error.mockClear();
    apiMock.post.mockRejectedValue(
      refusal(
        "type_not_claimer",
        "A practice of this type cannot hold a period of this duty.",
      ),
    );
    await shown(periodRead());
    await openPicker();
    await tickOf("FY2027");
    await userEvent.click(openIt());
    expect(toastMock.error).toHaveBeenCalledWith(
      "A practice of this type cannot hold a period of this duty.",
    );
    expect(getsOf()).toBe(1);
    apiMock.post.mockRejectedValue(new ApiError("Forbidden", 403, FORBIDDEN));
    await userEvent.click(openIt());
    expect(toastMock.error).toHaveBeenLastCalledWith(
      "You cannot open a service from this practice.",
    );
    expect(getsOf()).toBe(2);
  });

  it("P12: the Covered line names a visible holder with a link and a hidden one in words", async () => {
    const covered = [
      { period_key: "FY2026", held_by: heldBy(12) },
      { period_key: "FY2027", held_by: HIDDEN },
    ];
    await shown(
      periodRead({ periods: periodsFixture({ covered_periods: covered }) }),
    );
    const line = screen.getByText(/^Covered:/);
    expect(line).toHaveTextContent(
      "Covered: FY2026 (practice #12), FY2027 (another practice)",
    );
    expect(
      within(line).getByRole("link", { name: "practice #12" }),
    ).toHaveAttribute("href", "/process/12");
    cleanup();
    await shown(periodRead());
    expect(screen.queryByText(/^Covered:/)).toBeNull();
    cleanup();
    await shown(
      acting(
        [COMPANY_Q],
        [
          link(1, "Zz first", {
            periods: periodsFixture({ covered_periods: covered }),
          }),
        ],
      ),
    );
    expect(screen.queryByText(/^Covered:/)).toBeNull();
  });

  it("P13: the fieldset and the checkboxes are named, the held one is described, Tab skips it, Escape closes", async () => {
    await shown(periodRead());
    const form = await openPicker();
    expect(form.getByRole("group", { name: "Which periods?" })).toBeTruthy();
    expect(box("FY2027")).toBeEnabled();
    expect(box("FY2026")).toHaveAccessibleDescription("Held by practice #7");
    expect(box("FY2028")).toHaveAccessibleDescription(
      "Held by another practice",
    );
    expect(document.activeElement).toBe(
      box("FY2025 · due 2026-03-31 · overdue"),
    );
    // The disabled FY2026 box is skipped; its holder is a real link and takes a stop.
    await userEvent.tab();
    expect(document.activeElement).toBe(
      screen.getByRole("link", { name: "Held by practice #7" }),
    );
    await userEvent.tab();
    expect(document.activeElement).toBe(box("FY2027"));
    await userEvent.tab();
    expect(document.activeElement).toBe(
      form.getByRole("checkbox", { name: KICKOFF }),
    );
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByTestId("leads-to-open-form")).toBeNull();
  });

  it("P14: every class the three components use exists in the module", () => {
    const dir = "src/app/(workspace)/process/[id]/";
    const css = readFileSync(`${dir}PracticeLeadsTo.module.css`, "utf8");
    for (const file of [
      "PracticeLeadsTo.tsx",
      "PracticeLeadsToLinks.tsx",
      "PracticeLeadsToOpen.tsx",
    ]) {
      const used = readFileSync(`${dir}${file}`, "utf8").matchAll(
        /styles\.(\w+)/g,
      );
      for (const [, name] of used) {
        expect(css, `${file}: styles.${name}`).toMatch(
          new RegExp(`\\.${name}\\b`),
        );
      }
    }
  });
});
