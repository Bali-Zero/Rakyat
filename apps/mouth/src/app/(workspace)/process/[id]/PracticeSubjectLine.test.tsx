/**
 * The line that says which company a practice is about, in both looks. The test mocks
 * `@/lib/api` (the HTTP calls of the contract) and `sonner`, and keeps the real ApiError.
 * Company names are invented.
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

import { parsePracticeSubjectRead } from "@/lib/types/practice-subject";
import { PracticeSubjectLine } from "./PracticeSubjectLine";
import styles from "./PracticeSubjectLine.module.css";

const URL = "/api/crm/practices/10/subject-company";
const NOT_SAVED = "The company was not saved. Try again.";
const UNREADABLE = "The answer could not be read. Reload the page.";
const HINT =
  "The company this practice is for. The invoice company is set separately.";
const SELECT_LABEL = "Company this practice is about";
const FORBIDDEN =
  "You don't have permission to change the subject company of this practice";

const candidate = (id: number, name: string, isSubject = false) => ({
  company_id: id,
  company_name: name,
  role: "owner",
  is_subject: isSubject,
});
const subjectOf = (id: number, name: string, linked = true) => ({
  company_id: id,
  company_name: name,
  linked,
  set_by: "staff@example.test",
  set_at: "2026-01-01T00:00:00+00:00",
});
const ONE = candidate(1, "Example One Ltd");
const TWO = candidate(2, "Example Two Ltd");
const THREE = candidate(3, "Example Three Ltd");
const SELECTED_ONE = candidate(1, "Example One Ltd", true);
const SUBJECT_ONE = subjectOf(1, "Example One Ltd");
const readOf = (subject: unknown, candidates: unknown[]) => ({
  subject,
  candidates,
});
const NOT_SET = readOf(null, [ONE, TWO]);
const SET_ONE = readOf(SUBJECT_ONE, [SELECTED_ONE, TWO]);
const SET_TWO = readOf(subjectOf(2, "Example Two Ltd"), [
  ONE,
  candidate(2, "Example Two Ltd", true),
]);

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const conflict = (code: string, message = `message of ${code}`) =>
  new ApiError("Conflict", 409, { detail: { code, message } });

const line = () => screen.queryByTestId("practice-subject-line");
const text = () => screen.getByTestId("practice-subject-line").textContent;
const stateOfLine = () =>
  screen.getByTestId("practice-subject-line").getAttribute("data-state");
const select = () =>
  screen.getByLabelText(SELECT_LABEL) as unknown as HTMLSelectElement;
const button = (name: string) =>
  screen.getByRole("button", { name }) as HTMLButtonElement;
const noButton = (name: string) =>
  expect(screen.queryByRole("button", { name })).toBeNull();
const getsOf = () => apiMock.get.mock.calls.length;

function mount(
  props: {
    canEdit?: boolean;
    cockpit?: boolean;
    strict?: boolean;
    outside?: boolean;
  } = {},
) {
  const { strict = false, outside = false, ...rest } = props;
  const element = (
    <>
      <PracticeSubjectLine
        practiceId={10}
        canEdit={rest.canEdit ?? true}
        cockpit={rest.cockpit ?? false}
      />
      {outside ? <button type="button">Elsewhere</button> : null}
    </>
  );
  return render(strict ? <StrictMode>{element}</StrictMode> : element);
}

async function settled() {
  await act(async () => {});
}

async function shown(read: unknown, props?: Parameters<typeof mount>[0]) {
  apiMock.get.mockResolvedValue(read);
  const view = mount(props);
  await screen.findByTestId("practice-subject-line");
  return view;
}

function noWrites() {
  expect(apiMock.put).not.toHaveBeenCalled();
  expect(apiMock.delete).not.toHaveBeenCalled();
  expect(apiMock.post).not.toHaveBeenCalled();
  expect(apiMock.patch).not.toHaveBeenCalled();
}

beforeEach(() => {
  vi.clearAllMocks();
  apiMock.get.mockReset();
  apiMock.put.mockReset();
  apiMock.delete.mockReset();
});

afterEach(() => {
  cleanup();
});

// ---------------------------------------------------------- 1. what is drawn

describe("what the line draws", () => {
  it("draws nothing while the read is in flight", async () => {
    apiMock.get.mockReturnValue(new Promise(() => {}));
    mount();
    await settled();
    expect(line()).toBeNull();
    expect(apiMock.get).toHaveBeenCalledTimes(1);
    expect(apiMock.get).toHaveBeenCalledWith(URL);
    noWrites();
  });

  it.each([
    [
      "the read fails",
      () => apiMock.get.mockRejectedValue(new Error("offline")),
    ],
    [
      "the read is a 404",
      () =>
        apiMock.get.mockRejectedValue(
          new ApiError("Not found", 404, { detail: "Practice not found" }),
        ),
    ],
    [
      "the body is not the shape",
      () => apiMock.get.mockResolvedValue({ x: 1 }),
    ],
    ["the body is null", () => apiMock.get.mockResolvedValue(null)],
    [
      "there is no subject and no candidate",
      () => apiMock.get.mockResolvedValue(readOf(null, [])),
    ],
  ])("draws nothing when %s", async (_name, arrange) => {
    arrange();
    mount();
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(1));
    await settled();
    expect(line()).toBeNull();
    expect(apiMock.get).toHaveBeenCalledTimes(1);
    noWrites();
    expect(toastMock.error).not.toHaveBeenCalled();
  });

  it("draws nothing for a reader when no subject is set", async () => {
    apiMock.get.mockResolvedValue(NOT_SET);
    mount({ canEdit: false });
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(1));
    await settled();
    expect(line()).toBeNull();
    noWrites();
  });

  it.each([
    ["legacy", false],
    ["cockpit", true],
  ])("draws the unset line, %s look", async (_look, cockpit) => {
    await shown(readOf(null, [TWO, ONE, THREE]), { cockpit });
    const root = screen.getByTestId("practice-subject-line");
    expect(root.getAttribute("data-state")).toBe("unset");
    expect(root.className).toContain(styles.line);
    expect(root.className.includes(styles.cockpit)).toBe(cockpit);
    expect(root.textContent).toContain("About company: not set");
    const options = within(select()).getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual([
      "Choose a company",
      "Example Two Ltd",
      "Example One Ltd",
      "Example Three Ltd",
    ]);
    expect(select().value).toBe("");
    expect(button("Save").disabled).toBe(true);
    noButton("Change");
    noButton("Cancel");
    noButton("Remove");
    expect(screen.getByText(HINT)).toBeTruthy();
    expect(screen.getByText("Company this practice is about")).toBeTruthy();
  });

  it("draws the subject for a reader, with no control", async () => {
    await shown(SET_ONE, { canEdit: false });
    const root = screen.getByTestId("practice-subject-line");
    expect(root.getAttribute("data-state")).toBe("set");
    expect(root.textContent).toContain("About company: Example One Ltd");
    expect(root.textContent).not.toContain("No longer linked");
    expect(screen.queryAllByRole("button")).toHaveLength(0);
    expect(screen.queryByLabelText(SELECT_LABEL)).toBeNull();
  });

  it("says that the link ended, for a reader and for a writer", async () => {
    const unlinked = readOf(subjectOf(1, "Example One Ltd", false), [TWO]);
    await shown(unlinked, { canEdit: false });
    expect(stateOfLine()).toBe("unlinked");
    expect(text()).toContain("No longer linked to this client");
    expect(screen.queryAllByRole("button")).toHaveLength(0);
    cleanup();
    await shown(unlinked, { canEdit: true });
    expect(stateOfLine()).toBe("unlinked");
    expect(text()).toContain("About company: Example One Ltd");
    expect(text()).toContain("No longer linked to this client");
    expect(button("Change")).toBeTruthy();
  });

  it("gives a writer only a Change button at first", async () => {
    await shown(SET_ONE);
    expect(button("Change")).toBeTruthy();
    expect(screen.queryByLabelText(SELECT_LABEL)).toBeNull();
    noButton("Save");
    noButton("Remove");
    expect(screen.queryByText(HINT)).toBeNull();
  });

  it("opens a subject with no candidate left on the placeholder", async () => {
    await shown(readOf(subjectOf(9, "Example Nine Ltd", false), []));
    await userEvent.setup().click(button("Change"));
    expect(select().value).toBe("");
    expect(within(select()).getAllByRole("option")).toHaveLength(1);
    expect(button("Remove")).toBeTruthy();
  });
});

// ---------------------------------------------------------------- 2. set

describe("setting the subject", () => {
  it("sends the chosen company and shows what the response says", async () => {
    const user = userEvent.setup();
    await shown(NOT_SET);
    expect(button("Save").disabled).toBe(true);
    await user.selectOptions(select(), "2");
    expect(button("Save").disabled).toBe(false);
    apiMock.put.mockResolvedValue(SET_TWO);
    await user.click(button("Save"));
    await waitFor(() => expect(stateOfLine()).toBe("set"));
    expect(apiMock.put).toHaveBeenCalledTimes(1);
    expect(apiMock.put).toHaveBeenCalledWith(URL, { company_id: 2 });
    expect(text()).toContain("About company: Example Two Ltd");
    expect(screen.queryByLabelText(SELECT_LABEL)).toBeNull();
    expect(toastMock.success).toHaveBeenCalledWith("Subject company set", {
      description: "Example Two Ltd",
    });
    expect(getsOf()).toBe(1);
  });

  it("does not send the placeholder", async () => {
    const user = userEvent.setup();
    await shown(NOT_SET);
    await user.click(button("Save"));
    expect(apiMock.put).not.toHaveBeenCalled();
  });
});

// ------------------------------------------------------------- 3. change

describe("changing the subject", () => {
  it("preselects, guards the same company, sends the new one", async () => {
    const user = userEvent.setup();
    await shown(SET_ONE);
    await user.click(button("Change"));
    expect(select().value).toBe("1");
    expect(button("Save").disabled).toBe(true);
    await user.selectOptions(select(), "2");
    expect(button("Save").disabled).toBe(false);
    await user.selectOptions(select(), "1");
    expect(button("Save").disabled).toBe(true);
    await user.selectOptions(select(), "");
    expect(button("Save").disabled).toBe(true);
    await user.selectOptions(select(), "2");
    apiMock.put.mockResolvedValue(SET_TWO);
    await user.click(button("Save"));
    await waitFor(() => expect(text()).toContain("Example Two Ltd"));
    expect(apiMock.put).toHaveBeenCalledWith(URL, { company_id: 2 });
    expect(screen.queryByLabelText(SELECT_LABEL)).toBeNull();
    expect(button("Change")).toBeTruthy();
  });

  it("restores the line on Cancel and sends nothing", async () => {
    const user = userEvent.setup();
    await shown(SET_ONE);
    await user.click(button("Change"));
    await user.selectOptions(select(), "2");
    await user.click(button("Cancel"));
    expect(screen.queryByLabelText(SELECT_LABEL)).toBeNull();
    expect(text()).toContain("About company: Example One Ltd");
    await user.click(button("Change"));
    expect(select().value).toBe("1");
    noWrites();
    expect(getsOf()).toBe(1);
  });

  it("opens a subject whose link ended on the placeholder", async () => {
    const user = userEvent.setup();
    await shown(readOf(subjectOf(1, "Example One Ltd", false), [TWO]));
    await user.click(button("Change"));
    expect(select().value).toBe("");
    expect(button("Save").disabled).toBe(true);
  });
});

// ------------------------------------------------------------- 4. remove

describe("removing the subject", () => {
  it("sends the delete and draws the not-set line", async () => {
    const user = userEvent.setup();
    await shown(SET_ONE);
    await user.click(button("Change"));
    apiMock.delete.mockResolvedValue(readOf(null, [THREE, TWO]));
    await user.click(button("Remove"));
    await waitFor(() => expect(stateOfLine()).toBe("unset"));
    expect(apiMock.delete).toHaveBeenCalledTimes(1);
    expect(apiMock.delete).toHaveBeenCalledWith(URL);
    const options = within(select()).getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual([
      "Choose a company",
      "Example Three Ltd",
      "Example Two Ltd",
    ]);
    expect(toastMock.success).toHaveBeenCalledWith("Subject company removed");
    expect(apiMock.put).not.toHaveBeenCalled();
    expect(select().value).toBe("");
  });

  it("draws nothing after a remove whose answer has no subject and no candidate", async () => {
    const user = userEvent.setup();
    await shown(SET_ONE);
    await user.click(button("Change"));
    apiMock.delete.mockResolvedValue(readOf(null, []));
    await user.click(button("Remove"));
    await waitFor(() => expect(line()).toBeNull());
    expect(apiMock.delete).toHaveBeenCalledTimes(1);
    expect(toastMock.success).toHaveBeenCalledWith("Subject company removed");
  });
});

// ------------------------------------------------------------ 5. failures

async function openAndChooseTwo() {
  const user = userEvent.setup();
  await shown(SET_ONE);
  await user.click(button("Change"));
  await user.selectOptions(select(), "2");
  return user;
}

describe("a write that fails", () => {
  it.each([
    ["company_not_linked", true],
    ["company_not_found", true],
    ["practice_closed", false],
  ])("409 %s: message, editor and choice kept", async (code, rereads) => {
    const user = await openAndChooseTwo();
    apiMock.put.mockRejectedValue(conflict(code));
    apiMock.get.mockResolvedValue(SET_ONE);
    await user.click(button("Save"));
    await waitFor(() =>
      expect(toastMock.error).toHaveBeenCalledWith(`message of ${code}`),
    );
    await settled();
    expect(toastMock.error).toHaveBeenCalledTimes(1);
    expect(select().value).toBe("2");
    expect(button("Save").disabled).toBe(false);
    expect(getsOf()).toBe(rereads ? 2 : 1);
    expect(toastMock.success).not.toHaveBeenCalled();
  });

  it.each([
    [403, FORBIDDEN],
    [404, "Practice not found"],
  ])("%i shows its sentence, no re-read", async (status, detail) => {
    const user = await openAndChooseTwo();
    apiMock.put.mockRejectedValue(new ApiError("x", status, { detail }));
    await user.click(button("Save"));
    await waitFor(() => expect(toastMock.error).toHaveBeenCalledWith(detail));
    await settled();
    expect(select().value).toBe("2");
    expect(getsOf()).toBe(1);
  });

  it.each([
    ["a network error", () => new Error("offline")],
    ["a 500", () => new ApiError("Server", 500, { detail: "boom" })],
    [
      "a 422",
      () => new ApiError("Unprocessable", 422, { detail: [{ msg: "bad" }] }),
    ],
    ["a 403 without a sentence", () => new ApiError("Forbidden", 403, {})],
    [
      "a 409 without a message",
      () =>
        new ApiError("Conflict", 409, { detail: { code: "practice_closed" } }),
    ],
    [
      "a 409 with a blank message",
      () =>
        new ApiError("Conflict", 409, {
          detail: { code: "practice_closed", message: "   " },
        }),
    ],
  ])("%s: generic sentence, no re-read", async (_name, make) => {
    const user = await openAndChooseTwo();
    apiMock.put.mockRejectedValue(make());
    await user.click(button("Save"));
    await waitFor(() =>
      expect(toastMock.error).toHaveBeenCalledWith(NOT_SAVED),
    );
    await settled();
    expect(toastMock.error).toHaveBeenCalledTimes(1);
    expect(select().value).toBe("2");
    expect(getsOf()).toBe(1);
  });

  it("a failed remove shows the message and keeps the editor", async () => {
    const user = userEvent.setup();
    await shown(SET_ONE);
    await user.click(button("Change"));
    apiMock.delete.mockRejectedValue(conflict("practice_closed"));
    await user.click(button("Remove"));
    await waitFor(() =>
      expect(toastMock.error).toHaveBeenCalledWith(
        "message of practice_closed",
      ),
    );
    expect(button("Save")).toBeTruthy();
    expect(text()).toContain("Example One Ltd");
    expect(getsOf()).toBe(1);
  });

  it("a vanished choice falls back to the placeholder", async () => {
    const user = await openAndChooseTwo();
    apiMock.put.mockRejectedValue(conflict("company_not_linked"));
    apiMock.get.mockResolvedValue(readOf(SUBJECT_ONE, [SELECTED_ONE]));
    await user.click(button("Save"));
    await waitFor(() => expect(getsOf()).toBe(2));
    await waitFor(() => expect(select().value).toBe(""));
    expect(button("Save").disabled).toBe(true);
  });

  it.each([
    ["rejects", () => apiMock.get.mockRejectedValueOnce(new Error("offline"))],
    ["answers a wrong body", () => apiMock.get.mockResolvedValueOnce({ x: 1 })],
  ])("a re-read that %s keeps the editor", async (_name, arrange) => {
    const user = await openAndChooseTwo();
    apiMock.put.mockRejectedValue(conflict("company_not_linked"));
    arrange();
    await user.click(button("Save"));
    await waitFor(() => expect(getsOf()).toBe(2));
    await settled();
    expect(line()).not.toBeNull();
    expect(text()).toContain("About company: Example One Ltd");
    expect(select().value).toBe("2");
    expect(button("Save").disabled).toBe(false);
    expect(button("Remove")).toBeTruthy();
  });

  it("a re-read that answers no subject and no candidate takes the line away", async () => {
    const user = await openAndChooseTwo();
    apiMock.put.mockRejectedValue(conflict("company_not_linked"));
    apiMock.get.mockResolvedValueOnce(readOf(null, []));
    await user.click(button("Save"));
    await waitFor(() => expect(getsOf()).toBe(2));
    await waitFor(() => expect(line()).toBeNull());
  });
});

// ------------------------------------------------- 6. one request per click

describe("one request per click", () => {
  it("sends one PUT for two clicks in one tick", async () => {
    await openAndChooseTwo();
    const answer = deferred<unknown>();
    apiMock.put.mockReturnValue(answer.promise);
    const save = button("Save");
    await act(async () => {
      save.click();
      save.click();
    });
    expect(apiMock.put).toHaveBeenCalledTimes(1);
    expect(select().disabled).toBe(true);
    expect(button("Save").disabled).toBe(true);
    expect(button("Cancel").disabled).toBe(true);
    expect(button("Remove").disabled).toBe(true);
    await act(async () => {
      answer.resolve(SET_TWO);
    });
    await waitFor(() => expect(select).toThrow());
    expect(apiMock.put).toHaveBeenCalledTimes(1);
  });

  it("sends one DELETE for two clicks in one tick", async () => {
    const user = userEvent.setup();
    await shown(SET_ONE);
    await user.click(button("Change"));
    const answer = deferred<unknown>();
    apiMock.delete.mockReturnValue(answer.promise);
    const remove = button("Remove");
    await act(async () => {
      remove.click();
      remove.click();
    });
    expect(apiMock.delete).toHaveBeenCalledTimes(1);
    expect(select().disabled).toBe(true);
    await act(async () => {
      answer.resolve(readOf(null, [ONE, TWO]));
    });
    await waitFor(() => expect(stateOfLine()).toBe("unset"));
    expect(apiMock.delete).toHaveBeenCalledTimes(1);
    // the removed company is still a candidate: the picker shows the placeholder, not that company
    expect(select().value).toBe("");
  });

  it("enables the controls again after a failure", async () => {
    const user = await openAndChooseTwo();
    apiMock.put.mockRejectedValue(new Error("offline"));
    await user.click(button("Save"));
    await waitFor(() => expect(toastMock.error).toHaveBeenCalled());
    expect(select().disabled).toBe(false);
    apiMock.put.mockResolvedValue(SET_TWO);
    await user.click(button("Save"));
    await waitFor(() => expect(apiMock.put).toHaveBeenCalledTimes(2));
  });
});

// ----------------------------------------------- 7. nothing outlives the line

describe("nothing outlives the line", () => {
  it("an unmount with the read in flight sends and says nothing", async () => {
    const answer = deferred<unknown>();
    apiMock.get.mockReturnValue(answer.promise);
    const view = mount();
    await settled();
    view.unmount();
    await act(async () => {
      answer.resolve(SET_ONE);
    });
    expect(getsOf()).toBe(1);
    expect(toastMock.error).not.toHaveBeenCalled();
    expect(toastMock.success).not.toHaveBeenCalled();
    noWrites();
  });

  it.each([
    ["resolves", true],
    ["fails with a stale code", false],
  ])("unmount with the PUT in flight, it %s: nothing", async (_name, ok) => {
    const user = await openAndChooseTwo();
    const answer = deferred<unknown>();
    apiMock.put.mockReturnValue(answer.promise);
    await user.click(button("Save"));
    cleanup();
    await act(async () => {
      if (ok) answer.resolve(SET_TWO);
      else answer.reject(conflict("company_not_linked"));
    });
    expect(toastMock.success).not.toHaveBeenCalled();
    expect(toastMock.error).not.toHaveBeenCalled();
    expect(getsOf()).toBe(1);
    expect(apiMock.put).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["resolves", true],
    ["fails with a stale code", false],
  ])("unmount with the DELETE in flight, it %s: nothing", async (_name, ok) => {
    const user = userEvent.setup();
    await shown(SET_ONE);
    await user.click(button("Change"));
    const answer = deferred<unknown>();
    apiMock.delete.mockReturnValue(answer.promise);
    await user.click(button("Remove"));
    cleanup();
    await act(async () => {
      if (ok) answer.resolve(readOf(null, [ONE, TWO]));
      else answer.reject(conflict("company_not_found"));
    });
    expect(toastMock.success).not.toHaveBeenCalled();
    expect(toastMock.error).not.toHaveBeenCalled();
    expect(getsOf()).toBe(1);
  });

  it("under StrictMode the line is shown once the answer arrives", async () => {
    const answer = deferred<unknown>();
    apiMock.get.mockReturnValue(answer.promise);
    mount({ strict: true });
    await settled();
    expect(line()).toBeNull();
    await act(async () => {
      answer.resolve(SET_ONE);
    });
    await screen.findByTestId("practice-subject-line");
    expect(screen.getAllByTestId("practice-subject-line")).toHaveLength(1);
    expect(text()).toContain("Example One Ltd");
  });

  it("under StrictMode a write still shows its toast", async () => {
    const user = userEvent.setup();
    apiMock.get.mockResolvedValue(NOT_SET);
    mount({ strict: true });
    await screen.findByTestId("practice-subject-line");
    await user.selectOptions(select(), "1");
    apiMock.put.mockResolvedValue(SET_ONE);
    await user.click(button("Save"));
    await waitFor(() =>
      expect(toastMock.success).toHaveBeenCalledWith("Subject company set", {
        description: "Example One Ltd",
      }),
    );
  });
});

// ------------------------------------------------------- 10. where the focus goes

describe("where the focus goes", () => {
  const focused = () => document.activeElement;
  // What a browser does when the focused button is disabled while a request runs (jsdom keeps
  // the disabled button as the active element, so focus is moved to a scratch input and dropped).
  const loseFocus = () =>
    act(async () => {
      const scratch = document.createElement("input");
      document.body.appendChild(scratch);
      scratch.focus();
      scratch.blur();
      scratch.remove();
    });

  it("goes to the select when Change is pressed", async () => {
    const user = userEvent.setup();
    await shown(SET_ONE);
    button("Change").focus();
    await user.keyboard("{Enter}");
    expect(focused()).toBe(select());
  });

  it("goes to Change when Cancel is pressed", async () => {
    const user = userEvent.setup();
    await shown(SET_ONE);
    await user.click(button("Change"));
    button("Cancel").focus();
    await user.keyboard("{Enter}");
    expect(focused()).toBe(button("Change"));
  });

  it("goes to Change when a Save succeeded", async () => {
    const user = await openAndChooseTwo();
    apiMock.put.mockResolvedValue(SET_TWO);
    button("Save").focus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(focused()).toBe(button("Change")));
  });

  it("goes to the select when a Remove succeeded, candidates left", async () => {
    const user = userEvent.setup();
    await shown(SET_ONE);
    await user.click(button("Change"));
    apiMock.delete.mockResolvedValue(readOf(null, [ONE, TWO]));
    button("Remove").focus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(stateOfLine()).toBe("unset"));
    expect(focused()).toBe(select());
  });

  it("is left alone when a Remove succeeded and the line is gone", async () => {
    const user = userEvent.setup();
    await shown(SET_ONE);
    await user.click(button("Change"));
    apiMock.delete.mockResolvedValue(readOf(null, []));
    button("Remove").focus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(line()).toBeNull());
    await settled();
    expect(focused()).toBe(document.body);
    expect(toastMock.success).toHaveBeenCalledWith("Subject company removed");
  });

  it.each(["Save", "Remove"])("returns to %s on failure", async (name) => {
    const user = await openAndChooseTwo();
    const answer = deferred<unknown>();
    apiMock.put.mockReturnValue(answer.promise);
    apiMock.delete.mockReturnValue(answer.promise);
    button(name).focus();
    await user.keyboard("{Enter}");
    await loseFocus();
    expect(focused()).toBe(document.body);
    await act(async () => {
      answer.reject(new Error("offline"));
    });
    await waitFor(() => expect(focused()).toBe(button(name)));
  });

  it.each(["Save", "Remove"])(
    "returns to %s when neither the answer nor the re-read can be read",
    async (name) => {
      const user = await openAndChooseTwo();
      const answer = deferred<unknown>();
      apiMock.put.mockReturnValue(answer.promise);
      apiMock.delete.mockReturnValue(answer.promise);
      apiMock.get.mockResolvedValue({ x: 1 });
      button(name).focus();
      await user.keyboard("{Enter}");
      await loseFocus();
      expect(focused()).toBe(document.body);
      await act(async () => {
        answer.resolve({ x: 1 });
      });
      await waitFor(() => expect(focused()).toBe(button(name)));
      expect(toastMock.base).toHaveBeenCalledWith(UNREADABLE);
      expect(toastMock.success).not.toHaveBeenCalled();
    },
  );

  it("keeps the focus on Save while the re-read is pending", async () => {
    const user = await openAndChooseTwo();
    const answer = deferred<unknown>();
    const late = deferred<unknown>();
    apiMock.put.mockReturnValue(answer.promise);
    apiMock.get.mockReturnValueOnce(late.promise);
    button("Save").focus();
    await user.keyboard("{Enter}");
    await loseFocus();
    await act(async () => {
      answer.reject(conflict("company_not_linked"));
    });
    await waitFor(() => expect(getsOf()).toBe(2));
    await waitFor(() => expect(focused()).toBe(button("Save")));
    await act(async () => {
      late.resolve(SET_ONE);
    });
    await settled();
    expect(focused()).toBe(button("Save"));
    expect(button("Save").disabled).toBe(false);
  });

  it("makes no focus call when a pending re-read removes the choice", async () => {
    const user = await openAndChooseTwo();
    const answer = deferred<unknown>();
    const late = deferred<unknown>();
    apiMock.put.mockReturnValue(answer.promise);
    apiMock.get.mockReturnValueOnce(late.promise);
    button("Save").focus();
    await user.keyboard("{Enter}");
    await loseFocus();
    await act(async () => {
      answer.reject(conflict("company_not_linked"));
    });
    await waitFor(() => expect(focused()).toBe(button("Save")));
    const watch = watchFocus();
    try {
      await act(async () => {
        late.resolve(readOf(SUBJECT_ONE, [SELECTED_ONE]));
      });
      await settled();
    } finally {
      watch.stop();
    }
    // jsdom keeps the now disabled Save as the active element (a browser may drop it).
    expect(watch.calls).toEqual([]);
    expect(button("Save").disabled).toBe(true);
    expect(select().value).toBe("");
  });

  // Every focus() call from now on, with the label of the element and whether it was disabled
  // at that moment: it shows whether the focus effect ran before or after the re-read applied.
  const watchFocus = () => {
    const original = HTMLElement.prototype.focus;
    const calls: [string | null, boolean][] = [];
    const spy = vi
      .spyOn(HTMLElement.prototype, "focus")
      .mockImplementation(function (this: HTMLElement, options) {
        calls.push([this.textContent, (this as HTMLButtonElement).disabled]);
        return original.call(this, options);
      });
    return { calls, stop: () => spy.mockRestore() };
  };

  // Save refused as stale, the re-read answers at once (an already resolved mock).
  async function staleRefusalThenAnswer(reread: unknown) {
    const user = await openAndChooseTwo();
    const answer = deferred<unknown>();
    apiMock.put.mockReturnValue(answer.promise);
    apiMock.get.mockResolvedValueOnce(reread);
    button("Save").focus();
    await user.keyboard("{Enter}");
    await loseFocus();
    const watch = watchFocus();
    try {
      await act(async () => {
        answer.reject(conflict("company_not_linked"));
      });
      await settled();
    } finally {
      watch.stop();
    }
    return watch.calls;
  }

  it("leaves the focus on the body when the re-read removes the choice", async () => {
    const calls = await staleRefusalThenAnswer(
      readOf(SUBJECT_ONE, [SELECTED_ONE]),
    );
    // The re-read is applied before the focus effect runs: Save is already disabled when
    // the effect calls focus(), so the call changes nothing.
    expect(calls).toEqual([["Save", true]]);
    expect(button("Save").disabled).toBe(true);
    expect(focused()).toBe(document.body);
  });

  it("leaves the focus on the body when the re-read removes the line", async () => {
    const calls = await staleRefusalThenAnswer(readOf(null, []));
    expect(line()).toBeNull();
    expect(calls).toEqual([]);
    expect(focused()).toBe(document.body);
  });

  // A parent that renders again (the test's rerender of the same element, no action of the
  // person) must not apply a request that was already applied.
  const again = (view: ReturnType<typeof mount>) =>
    act(async () => {
      view.rerender(
        <>
          <PracticeSubjectLine practiceId={10} canEdit cockpit={false} />
          {null}
        </>,
      );
    });

  it("holds a Cancel request while a Save from the same tick runs", async () => {
    await openAndChooseTwo();
    const cancel = button("Cancel");
    const save = button("Save");
    const answer = deferred<unknown>();
    apiMock.put.mockReturnValue(answer.promise);
    await loseFocus();
    const watch = watchFocus();
    try {
      await act(async () => {
        cancel.click();
        save.click();
      });
      // One PUT is sent, the editor is closed and the Change button is drawn disabled.
      expect(apiMock.put).toHaveBeenCalledTimes(1);
      expect(apiMock.put).toHaveBeenCalledWith(URL, { company_id: 2 });
      expect(screen.queryByLabelText(SELECT_LABEL)).toBeNull();
      expect(button("Change").disabled).toBe(true);
      expect(watch.calls).toEqual([]);
      expect(focused()).toBe(document.body);
      await act(async () => {
        answer.resolve(SET_TWO);
      });
      await waitFor(() => expect(focused()).toBe(button("Change")));
    } finally {
      watch.stop();
    }
    expect(watch.calls).toEqual([["Change", false]]);
    expect(button("Change").disabled).toBe(false);
    expect(text()).toContain("About company: Example Two Ltd");
  });

  it("applies a request to the select once", async () => {
    const user = userEvent.setup();
    apiMock.get.mockResolvedValue(SET_ONE);
    const view = mount();
    await screen.findByTestId("practice-subject-line");
    await user.click(button("Change"));
    expect(focused()).toBe(select());
    await act(async () => {
      select().blur();
    });
    expect(focused()).toBe(document.body);
    await again(view);
    expect(focused()).toBe(document.body);
  });

  it("applies a request to a button once", async () => {
    const user = userEvent.setup();
    apiMock.get.mockResolvedValue(SET_ONE);
    const view = mount();
    await screen.findByTestId("practice-subject-line");
    await user.click(button("Change"));
    await user.selectOptions(select(), "2");
    apiMock.put.mockResolvedValue(SET_TWO);
    await user.click(button("Save"));
    await waitFor(() => expect(focused()).toBe(button("Change")));
    await act(async () => {
      button("Change").blur();
    });
    expect(focused()).toBe(document.body);
    await again(view);
    expect(focused()).toBe(document.body);
  });

  it("does not keep the focus request of a refused Save once the person let go of Save", async () => {
    const user = userEvent.setup();
    const view = await shown(SET_ONE);
    await user.click(button("Change"));
    await user.selectOptions(select(), "2");
    apiMock.put.mockRejectedValue(conflict("practice_closed"));
    await user.click(button("Save"));
    await waitFor(() => expect(toastMock.error).toHaveBeenCalled());
    await settled();
    expect(focused()).toBe(button("Save"));
    act(() => button("Save").blur());
    view.rerender(
      <>
        <PracticeSubjectLine practiceId={10} canEdit cockpit={false} />
        {null}
      </>,
    );
    await settled();
    expect(focused()).toBe(document.body);
  });

  it("goes to Change when Cancel lands before the effects of a refused Save ran", async () => {
    await shown(SET_ONE);
    fireEvent.click(button("Change"));
    fireEvent.change(select(), { target: { value: "2" } });
    apiMock.put.mockRejectedValue(conflict("practice_closed"));
    // Outside act the commit and its passive effects are separate tasks; a
    // mutation observer runs between them, which is where the person's click lands.
    const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
    const before = env.IS_REACT_ACT_ENVIRONMENT;
    env.IS_REACT_ACT_ENVIRONMENT = false;
    try {
      await new Promise<void>((done) => {
        let busy = false;
        const watch = new MutationObserver(() => {
          if (select().disabled) busy = true;
          else if (busy) {
            watch.disconnect();
            fireEvent.click(button("Cancel"));
            done();
          }
        });
        watch.observe(document.body, {
          attributes: true,
          childList: true,
          subtree: true,
        });
        fireEvent.click(button("Save"));
      });
      await new Promise((r) => setTimeout(r, 50));
    } finally {
      env.IS_REACT_ACT_ENVIRONMENT = before;
    }
    expect(screen.queryByLabelText(SELECT_LABEL)).toBeNull();
    expect(focused()).toBe(button("Change"));
  });

  it("is not moved when the person went to another control of the editor, nor on a later render", async () => {
    const view = await shown(SET_ONE);
    fireEvent.click(button("Change"));
    fireEvent.change(select(), { target: { value: "2" } });
    apiMock.put.mockRejectedValue(conflict("practice_closed"));
    const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
    const before = env.IS_REACT_ACT_ENVIRONMENT;
    env.IS_REACT_ACT_ENVIRONMENT = false;
    try {
      await new Promise<void>((done) => {
        let busy = false;
        const watch = new MutationObserver(() => {
          if (select().disabled) busy = true;
          else if (busy) {
            watch.disconnect();
            // The refusal is committed, its effects have not run: the person tabs to Remove.
            button("Remove").focus();
            done();
          }
        });
        watch.observe(document.body, {
          attributes: true,
          childList: true,
          subtree: true,
        });
        fireEvent.click(button("Save"));
      });
      await new Promise((r) => setTimeout(r, 50));
    } finally {
      env.IS_REACT_ACT_ENVIRONMENT = before;
    }
    expect(focused()).toBe(button("Remove"));
    act(() => button("Remove").blur());
    view.rerender(
      <>
        <PracticeSubjectLine practiceId={10} canEdit cockpit={false} />
        {null}
      </>,
    );
    await settled();
    expect(focused()).toBe(document.body);
  });

  it("does not hold the target of an accepted Save when the focus rests outside the editor", async () => {
    const user = userEvent.setup();
    const view = await shown(SET_ONE);
    await user.click(button("Change"));
    await user.selectOptions(select(), "2");
    const answer = deferred<unknown>();
    apiMock.put.mockReturnValue(answer.promise);
    await user.click(button("Save"));
    await waitFor(() => expect(apiMock.put).toHaveBeenCalledTimes(1));
    // The person goes to a control outside the editor while the write runs.
    const outside = document.createElement("input");
    document.body.appendChild(outside);
    outside.focus();
    await act(async () => {
      answer.resolve(SET_TWO);
    });
    await settled();
    expect(screen.queryByLabelText(SELECT_LABEL)).toBeNull();
    expect(focused()).toBe(outside);
    act(() => outside.blur());
    outside.remove();
    view.rerender(
      <>
        <PracticeSubjectLine practiceId={10} canEdit cockpit={false} />
        {null}
      </>,
    );
    await settled();
    expect(focused()).toBe(document.body);
  });

  it("is not stolen from where the person went meanwhile", async () => {
    const user = userEvent.setup();
    apiMock.get.mockResolvedValue(SET_ONE);
    mount({ outside: true });
    await screen.findByTestId("practice-subject-line");
    await user.click(button("Change"));
    await user.selectOptions(select(), "2");
    const answer = deferred<unknown>();
    apiMock.put.mockReturnValue(answer.promise);
    await user.click(button("Save"));
    const elsewhere = button("Elsewhere");
    elsewhere.focus();
    await act(async () => {
      answer.resolve(SET_TWO);
    });
    await waitFor(() => expect(stateOfLine()).toBe("set"));
    await settled();
    expect(focused()).toBe(elsewhere);
  });
});

// -------------------------------------------------- 8. the newest answer

describe("the newest answer wins", () => {
  it("a late read does not replace the answer of a write", async () => {
    const user = await openAndChooseTwo();
    const late = deferred<unknown>();
    apiMock.put.mockRejectedValueOnce(conflict("company_not_linked"));
    apiMock.get.mockReturnValueOnce(late.promise);
    await user.click(button("Save"));
    await waitFor(() => expect(getsOf()).toBe(2));
    await waitFor(() => expect(button("Save").disabled).toBe(false));
    apiMock.put.mockResolvedValue(SET_TWO);
    await user.click(button("Save"));
    await waitFor(() => expect(text()).toContain("About company: Example Two"));
    await act(async () => {
      late.resolve(SET_ONE);
    });
    expect(text()).toContain("About company: Example Two Ltd");
    expect(text()).not.toContain("Example One Ltd");
  });
});

// ------------------------------------------------------------ 9. the parser

describe("parsePracticeSubjectRead", () => {
  const valid = () => ({
    subject: SUBJECT_ONE,
    candidates: [SELECTED_ONE, TWO],
  });
  const withSubject = (patch: Record<string, unknown>) => ({
    ...valid(),
    subject: { ...SUBJECT_ONE, ...patch },
  });
  const withCandidate = (patch: Record<string, unknown>) => ({
    subject: null,
    candidates: [{ ...TWO, ...patch }],
  });
  const TWO_SUBJECTS = [SELECTED_ONE, { ...TWO, is_subject: true }];

  it("accepts every optional shape", () => {
    expect(parsePracticeSubjectRead(valid())).toEqual(valid());
    const empty = { subject: null, candidates: [] };
    expect(parsePracticeSubjectRead(empty)).toEqual(empty);
    const nullRole = withCandidate({ role: null });
    expect(parsePracticeSubjectRead(nullRole)).toEqual(nullRole);
    const ended = readOf(subjectOf(4, "Example Four Ltd", false), [TWO]);
    expect(parsePracticeSubjectRead(ended)).toEqual(ended);
  });

  it.each([
    ["the body is null", null],
    ["the body is a string", "x"],
    ["the body is a list", []],
    ["subject is missing", { candidates: [] }],
    ["subject is a string", { subject: "x", candidates: [] }],
    ["subject company_id is a float", withSubject({ company_id: 1.5 })],
    ["subject company_id is a string", withSubject({ company_id: "1" })],
    ["subject company_name is a number", withSubject({ company_name: 5 })],
    ["subject linked is a string", withSubject({ linked: "yes" })],
    ["subject set_by is a number", withSubject({ set_by: 5 })],
    ["subject set_at is null", withSubject({ set_at: null })],
    ["candidates is missing", { subject: null }],
    ["candidates is an object", { subject: null, candidates: {} }],
    ["a candidate is a string", { subject: null, candidates: ["x"] }],
    ["a candidate company_id is a float", withCandidate({ company_id: 2.5 })],
    ["a candidate company_name is null", withCandidate({ company_name: null })],
    ["a candidate role is a number", withCandidate({ role: 3 })],
    ["a candidate role is missing", withCandidate({ role: undefined })],
    ["a candidate is_subject is a string", withCandidate({ is_subject: "no" })],
    ["two candidates share an id", { subject: null, candidates: [TWO, TWO] }],
    [
      "two candidates are the subject",
      { subject: null, candidates: TWO_SUBJECTS },
    ],
  ])("refuses a body where %s", (_reason, body) => {
    expect(parsePracticeSubjectRead(body)).toBeNull();
  });
});

// ------------------------------------------- 8. the subject proposed by default

describe("the proposal of the subject company", () => {
  type Extra = {
    category?: string | null;
    typeCode?: string | null;
    status?: string | null;
    clientId?: number | null;
    canEdit?: boolean;
    cockpit?: boolean;
  };
  const COMPANY: Extra = {
    category: "company",
    typeCode: "company_revision",
    status: "waiting_documents",
    clientId: 7,
  };
  const ONLY_ONE = readOf(null, [ONE]);
  const CHOOSE = "About company: choose the company";
  const BEING_CREATED =
    "About company: being created. It becomes the subject once its record exists.";
  const SETUP_HINT =
    "Choose it only once the company being created has its record. The invoice company is set separately.";

  function mountWith(extra: Extra, strict = false) {
    const element = (
      <>
        <PracticeSubjectLine
          practiceId={10}
          canEdit={extra.canEdit ?? true}
          cockpit={extra.cockpit ?? false}
          category={extra.category}
          typeCode={extra.typeCode}
          status={extra.status}
          clientId={extra.clientId}
        />
        <button type="button">Elsewhere</button>
      </>
    );
    return render(strict ? <StrictMode>{element}</StrictMode> : element);
  }

  async function drawn(read: unknown, extra: Extra) {
    apiMock.get.mockResolvedValue(read);
    const view = mountWith(extra);
    await screen.findByTestId("practice-subject-line");
    return view;
  }

  it.each([
    ["legacy", false],
    ["cockpit", true],
  ])("proposes the only candidate, %s look", async (_look, cockpit) => {
    await drawn(ONLY_ONE, { ...COMPANY, cockpit });
    expect(stateOfLine()).toBe("proposed");
    expect(text()).toContain("About company: Example One Ltd");
    expect(text()).toContain("from the client's links");
    expect(button("Confirm")).toBeTruthy();
    expect(screen.queryByLabelText(SELECT_LABEL)).toBeNull();
    noButton("Save");
    expect(apiMock.get).toHaveBeenCalledTimes(1);
    noWrites();
  });

  it("sends exactly one PUT with that id on a click", async () => {
    await drawn(ONLY_ONE, COMPANY);
    apiMock.put.mockResolvedValue(SET_ONE);
    await userEvent.click(button("Confirm"));
    await waitFor(() => expect(apiMock.put).toHaveBeenCalledTimes(1));
    expect(apiMock.put).toHaveBeenCalledWith(URL, { company_id: 1 });
    expect(apiMock.delete).not.toHaveBeenCalled();
    expect(toastMock.success).toHaveBeenCalledWith("Subject company set", {
      description: "Example One Ltd",
    });
  });

  it("sends one PUT for two clicks in one tick", async () => {
    await drawn(ONLY_ONE, COMPANY);
    const gate = deferred<unknown>();
    apiMock.put.mockReturnValue(gate.promise);
    const confirm = button("Confirm");
    act(() => {
      confirm.click();
      confirm.click();
    });
    expect(apiMock.put).toHaveBeenCalledTimes(1);
    await act(async () => gate.resolve(SET_ONE));
    expect(apiMock.put).toHaveBeenCalledTimes(1);
  });

  it("is the set line after Confirm, with the focus on Change", async () => {
    await drawn(ONLY_ONE, COMPANY);
    apiMock.put.mockResolvedValue(SET_ONE);
    await userEvent.click(button("Confirm"));
    await waitFor(() => expect(stateOfLine()).toBe("set"));
    noButton("Confirm");
    expect(text()).not.toContain("from the client's links");
    await waitFor(() => expect(document.activeElement).toBe(button("Change")));
  });

  it("shows the sentence of the API and keeps the focus on Confirm after a refusal", async () => {
    await drawn(ONLY_ONE, COMPANY);
    apiMock.put.mockRejectedValue(conflict("practice_closed", "It is closed."));
    await userEvent.click(button("Confirm"));
    await waitFor(() =>
      expect(toastMock.error).toHaveBeenCalledWith("It is closed."),
    );
    expect(stateOfLine()).toBe("proposed");
    await waitFor(() => expect(document.activeElement).toBe(button("Confirm")));
  });

  it("reads the list again after a stale refusal and follows the new list", async () => {
    await drawn(ONLY_ONE, COMPANY);
    apiMock.put.mockRejectedValue(conflict("company_not_linked"));
    apiMock.get.mockResolvedValue(readOf(null, [TWO, THREE]));
    await userEvent.click(button("Confirm"));
    await waitFor(() => expect(stateOfLine()).toBe("unset"));
    expect(text()).toContain(CHOOSE);
    noButton("Confirm");
    expect(apiMock.get).toHaveBeenCalledTimes(2);
    expect(apiMock.put).toHaveBeenCalledTimes(1);
  });

  it("is the proposal again after a Remove that leaves one candidate, focus on Confirm", async () => {
    await drawn(readOf(SUBJECT_ONE, [SELECTED_ONE]), COMPANY);
    await userEvent.click(button("Change"));
    apiMock.delete.mockResolvedValue(ONLY_ONE);
    await userEvent.click(button("Remove"));
    await waitFor(() => expect(stateOfLine()).toBe("proposed"));
    await waitFor(() => expect(document.activeElement).toBe(button("Confirm")));
    expect(apiMock.put).not.toHaveBeenCalled();
  });

  it("sends the person to the select after a Remove that leaves two candidates", async () => {
    await drawn(SET_ONE, COMPANY);
    await userEvent.click(button("Change"));
    apiMock.delete.mockResolvedValue(NOT_SET);
    await userEvent.click(button("Remove"));
    await waitFor(() => expect(stateOfLine()).toBe("unset"));
    await waitFor(() => expect(document.activeElement).toBe(select()));
  });

  it("asks to choose among two candidates, nothing preselected", async () => {
    await drawn(NOT_SET, COMPANY);
    expect(stateOfLine()).toBe("unset");
    expect(text()).toContain(CHOOSE);
    expect(select().value).toBe("");
    expect(button("Save").disabled).toBe(true);
    noButton("Confirm");
    expect(screen.getByText(HINT)).toBeTruthy();
    noWrites();
  });

  it("draws nothing for a company practice with no candidate", async () => {
    apiMock.get.mockResolvedValue(readOf(null, []));
    mountWith(COMPANY);
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(1));
    await settled();
    expect(line()).toBeNull();
    noWrites();
  });

  it.each([["company_pt_pma"], ["new_pt"]])(
    "draws a set-up (%s) with one candidate as being created",
    async (typeCode) => {
      await drawn(ONLY_ONE, { ...COMPANY, typeCode });
      expect(stateOfLine()).toBe("being-created");
      expect(text()).toContain(BEING_CREATED);
      const link = screen.getByRole("link", { name: "Open the client page" });
      expect(link.getAttribute("href")).toBe("/clients/7");
      expect(link.className).toContain(styles.link);
      noButton("Confirm");
      expect(text()).not.toContain("About company: Example One Ltd");
      expect(select().value).toBe("");
      expect(button("Save").disabled).toBe(true);
      expect(screen.getByText(SETUP_HINT)).toBeTruthy();
      expect(screen.queryByText(HINT)).toBeNull();
      noWrites();
    },
  );

  it("draws a set-up with no candidate: the line and the link, no select", async () => {
    await drawn(readOf(null, []), { ...COMPANY, typeCode: "company_pt_pma" });
    expect(stateOfLine()).toBe("being-created");
    expect(text()).toContain(BEING_CREATED);
    expect(
      screen.getByRole("link", { name: "Open the client page" }),
    ).toBeTruthy();
    expect(screen.queryByLabelText(SELECT_LABEL)).toBeNull();
    noButton("Confirm");
    noButton("Save");
    noWrites();
  });

  it("lets a person save on a set-up only by choosing", async () => {
    await drawn(NOT_SET, { ...COMPANY, typeCode: "company_pt_pma" });
    apiMock.put.mockResolvedValue(SET_TWO);
    await userEvent.selectOptions(select(), "2");
    await userEvent.click(button("Save"));
    await waitFor(() =>
      expect(apiMock.put).toHaveBeenCalledWith(URL, { company_id: 2 }),
    );
  });

  it("draws no link on a set-up when the client is not known", async () => {
    await drawn(readOf(null, []), {
      ...COMPANY,
      typeCode: "company_pt_pma",
      clientId: null,
    });
    expect(text()).toContain(BEING_CREATED);
    expect(screen.queryByRole("link")).toBeNull();
  });

  it.each([
    ["a visa practice", { category: "visa", typeCode: "kitas_application" }],
    ["a tax practice", { category: "tax", typeCode: "tax_return" }],
    ["a null category", { category: null }],
    ["a missing category", { category: undefined }],
    ["a category in capitals", { category: "Company" }],
    ["a completed company practice", { status: "completed" }],
    ["a cancelled company practice", { status: "cancelled" }],
    ["a canceled company practice", { status: " Canceled " }],
  ] as [string, Extra][])(
    "keeps today's line for %s with one candidate",
    async (_name, extra) => {
      await drawn(ONLY_ONE, { ...COMPANY, ...extra });
      expect(stateOfLine()).toBe("unset");
      expect(text()).toContain("About company: not set");
      expect(select().value).toBe("");
      noButton("Confirm");
      expect(screen.getByText(HINT)).toBeTruthy();
      expect(apiMock.get).toHaveBeenCalledTimes(1);
      noWrites();
    },
  );

  it.each([
    ["set-up", "company_pt_pma"],
    ["company practice", "company_revision"],
  ])(
    "keeps today's line for a closed %s with no candidate",
    async (_name, typeCode) => {
      apiMock.get.mockResolvedValue(readOf(null, []));
      mountWith({ ...COMPANY, typeCode, status: "completed" });
      await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(1));
      await settled();
      expect(line()).toBeNull();
    },
  );

  it("gives a reader nothing when no subject is set, in every case", async () => {
    for (const typeCode of ["company_revision", "company_pt_pma"]) {
      apiMock.get.mockReset();
      apiMock.get.mockResolvedValue(ONLY_ONE);
      const view = mountWith({ ...COMPANY, typeCode, canEdit: false });
      await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(1));
      await settled();
      expect(line()).toBeNull();
      view.unmount();
    }
    noWrites();
  });

  it.each([
    ["linked", SET_ONE, "set"],
    [
      "not linked",
      readOf(subjectOf(1, "Example One Ltd", false), [TWO]),
      "unlinked",
    ],
  ])(
    "draws a subject that is set (%s) as today, on a set-up too",
    async (_name, read, state) => {
      await drawn(read, { ...COMPANY, typeCode: "company_pt_pma" });
      expect(stateOfLine()).toBe(state);
      expect(text()).toContain("About company: Example One Ltd");
      expect(text()).not.toContain("being created");
      expect(screen.queryByRole("link")).toBeNull();
      noButton("Confirm");
      expect(button("Change")).toBeTruthy();
      noWrites();
    },
  );

  it.each([
    [
      "a failed read",
      () => apiMock.get.mockRejectedValue(new Error("offline")),
    ],
    ["a malformed read", () => apiMock.get.mockResolvedValue({ x: 1 })],
  ])(
    "draws nothing on a set-up or a company practice after %s",
    async (_name, arrange) => {
      for (const typeCode of ["company_pt_pma", "company_revision"]) {
        vi.clearAllMocks();
        arrange();
        const view = mountWith({ ...COMPANY, typeCode });
        await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(1));
        await settled();
        expect(line()).toBeNull();
        noWrites();
        view.unmount();
      }
    },
  );

  it("writes nothing on mount in the development double mount, nor on a re-read", async () => {
    apiMock.get.mockResolvedValue(ONLY_ONE);
    mountWith(COMPANY, true);
    await screen.findByTestId("practice-subject-line");
    await settled();
    noWrites();
  });
});

// ------------------------------------------- the line tells the page the subject changed

describe("onSubjectChange", () => {
  const COMPANY = {
    category: "company",
    typeCode: "company_revision",
    status: "waiting_documents",
    clientId: 7,
  };
  const ONLY_ONE = readOf(null, [ONE]);

  function mountLine(
    onSubjectChange: () => void,
    extra: Partial<Parameters<typeof PracticeSubjectLine>[0]> = {},
  ) {
    const element = (
      props: Partial<Parameters<typeof PracticeSubjectLine>[0]>,
    ) => (
      <>
        <PracticeSubjectLine
          practiceId={10}
          canEdit
          cockpit={false}
          onSubjectChange={onSubjectChange}
          {...extra}
          {...props}
        />
        <button type="button">Elsewhere</button>
      </>
    );
    const view = render(element({}));
    return { ...view, again: (props: object) => view.rerender(element(props)) };
  }

  it("is not called on the first read, nor on a re-read after a stale refusal", async () => {
    const changed = vi.fn();
    apiMock.get.mockResolvedValue(ONLY_ONE);
    mountLine(changed, COMPANY);
    await screen.findByTestId("practice-subject-line");
    await settled();
    expect(changed).not.toHaveBeenCalled();
    apiMock.put.mockRejectedValue(conflict("company_not_linked"));
    apiMock.get.mockResolvedValue(readOf(null, [TWO, THREE]));
    await userEvent.click(button("Confirm"));
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(2));
    await settled();
    expect(changed).not.toHaveBeenCalled();
  });

  it("is called once after a Save", async () => {
    const changed = vi.fn();
    apiMock.get.mockResolvedValue(NOT_SET);
    mountLine(changed);
    await screen.findByTestId("practice-subject-line");
    apiMock.put.mockResolvedValue(SET_ONE);
    await userEvent.selectOptions(select(), "1");
    await userEvent.click(button("Save"));
    await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
    await settled();
    expect(changed).toHaveBeenCalledTimes(1);
  });

  it("is called once after a change to another company", async () => {
    const changed = vi.fn();
    apiMock.get.mockResolvedValue(SET_ONE);
    mountLine(changed);
    await screen.findByTestId("practice-subject-line");
    await userEvent.click(button("Change"));
    apiMock.put.mockResolvedValue(SET_TWO);
    await userEvent.selectOptions(select(), "2");
    await userEvent.click(button("Save"));
    await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
  });

  it("is called once after a Remove", async () => {
    const changed = vi.fn();
    apiMock.get.mockResolvedValue(SET_ONE);
    mountLine(changed);
    await screen.findByTestId("practice-subject-line");
    await userEvent.click(button("Change"));
    apiMock.delete.mockResolvedValue(NOT_SET);
    await userEvent.click(button("Remove"));
    await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
  });

  it("is called once after a Confirm of the proposal", async () => {
    const changed = vi.fn();
    apiMock.get.mockResolvedValue(ONLY_ONE);
    mountLine(changed, COMPANY);
    await screen.findByTestId("practice-subject-line");
    apiMock.put.mockResolvedValue(SET_ONE);
    await userEvent.click(button("Confirm"));
    await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
  });

  it.each([
    [
      "a refusal",
      () => apiMock.put.mockRejectedValue(conflict("practice_closed")),
    ],
    [
      "a network failure",
      () => apiMock.put.mockRejectedValue(new Error("offline")),
    ],
  ])("is not called after %s", async (_name, arrange) => {
    const changed = vi.fn();
    apiMock.get.mockResolvedValue(ONLY_ONE);
    mountLine(changed, COMPANY);
    await screen.findByTestId("practice-subject-line");
    arrange();
    await userEvent.click(button("Confirm"));
    await waitFor(() => expect(toastMock.error).toHaveBeenCalled());
    await settled();
    expect(changed).not.toHaveBeenCalled();
  });

  it("is not called when the line is gone before the write answers", async () => {
    const changed = vi.fn();
    const slow = deferred<unknown>();
    apiMock.get.mockResolvedValue(ONLY_ONE);
    const view = mountLine(changed, COMPANY);
    await screen.findByTestId("practice-subject-line");
    apiMock.put.mockReturnValue(slow.promise);
    await userEvent.click(button("Confirm"));
    view.unmount();
    await act(async () => {
      slow.resolve(SET_ONE);
    });
    expect(changed).not.toHaveBeenCalled();
  });

  it("a listener that throws does not turn an accepted write into a refusal", async () => {
    const changed = vi.fn(() => {
      throw new Error("listener");
    });
    apiMock.get.mockResolvedValue(ONLY_ONE);
    mountLine(changed, COMPANY);
    await screen.findByTestId("practice-subject-line");
    apiMock.put.mockResolvedValue(SET_ONE);
    await userEvent.click(button("Confirm"));
    await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
    expect(toastMock.error).not.toHaveBeenCalled();
    expect(stateOfLine()).toBe("set");
  });

  it("works with no listener", async () => {
    apiMock.get.mockResolvedValue(ONLY_ONE);
    render(
      <PracticeSubjectLine
        practiceId={10}
        canEdit
        cockpit={false}
        {...COMPANY}
      />,
    );
    await screen.findByTestId("practice-subject-line");
    apiMock.put.mockResolvedValue(SET_ONE);
    await userEvent.click(button("Confirm"));
    await waitFor(() => expect(stateOfLine()).toBe("set"));
  });
});

// ---------------------------------- hole (a) of the B2-3 ledger row: what the first tests left

describe("the proposal and the set-up, the cases the first tests left", () => {
  const SETUP = {
    category: "company",
    typeCode: "company_pt_pma",
    status: "waiting_documents",
    clientId: 7,
  };
  const COMPANY = { ...SETUP, typeCode: "company_revision" };
  const ONLY_ONE = readOf(null, [ONE]);
  const view = (props: object = {}) => (
    <>
      <PracticeSubjectLine
        practiceId={10}
        canEdit
        cockpit={false}
        {...COMPANY}
        {...props}
      />
      <button type="button">Elsewhere</button>
    </>
  );

  it("returns the focus to Confirm after a refusal when the focus was really lost meanwhile", async () => {
    const slow = deferred<unknown>();
    apiMock.get.mockResolvedValue(ONLY_ONE);
    render(view());
    await screen.findByTestId("practice-subject-line");
    apiMock.put.mockReturnValue(slow.promise);
    await userEvent.click(button("Confirm"));
    // The pressed button is disabled while the write runs: send the focus out and then to
    // nothing, as a click on an empty part of the page does
    const elsewhere = screen.getByRole("button", { name: "Elsewhere" });
    act(() => elsewhere.focus());
    act(() => elsewhere.blur());
    expect(document.activeElement).toBe(document.body);
    await act(async () => {
      slow.reject(conflict("practice_closed", "It is closed."));
    });
    await waitFor(() => expect(document.activeElement).toBe(button("Confirm")));
  });

  it("offers Remove on a set-up whose only candidate is the subject, and sends one DELETE", async () => {
    apiMock.get.mockResolvedValue(readOf(SUBJECT_ONE, [SELECTED_ONE]));
    render(view(SETUP));
    await screen.findByTestId("practice-subject-line");
    await userEvent.click(button("Change"));
    apiMock.delete.mockResolvedValue(readOf(null, [ONE]));
    await userEvent.click(button("Remove"));
    await waitFor(() => expect(apiMock.delete).toHaveBeenCalledTimes(1));
    expect(apiMock.delete).toHaveBeenCalledWith(URL);
    await waitFor(() => expect(stateOfLine()).toBe("being-created"));
    expect(apiMock.put).not.toHaveBeenCalled();
  });

  it("confirms the company of the re-read, not the one first proposed", async () => {
    apiMock.get.mockResolvedValue(ONLY_ONE);
    render(view());
    await screen.findByTestId("practice-subject-line");
    apiMock.put.mockRejectedValueOnce(conflict("company_not_linked"));
    apiMock.get.mockResolvedValue(readOf(null, [TWO]));
    await userEvent.click(button("Confirm"));
    await waitFor(() =>
      expect(text()).toContain("About company: Example Two Ltd"),
    );
    apiMock.put.mockResolvedValue(SET_TWO);
    await userEvent.click(button("Confirm"));
    await waitFor(() => expect(apiMock.put).toHaveBeenCalledTimes(2));
    expect(apiMock.put).toHaveBeenLastCalledWith(URL, { company_id: 2 });
  });

  it("sends no write when the props change, and reads the new practice's line", async () => {
    apiMock.get.mockResolvedValue(ONLY_ONE);
    const { rerender } = render(view());
    await screen.findByTestId("practice-subject-line");
    rerender(view({ practiceId: 11 }));
    await waitFor(() =>
      expect(apiMock.get).toHaveBeenCalledWith(
        "/api/crm/practices/11/subject-company",
      ),
    );
    rerender(view({ practiceId: 11, status: "completed" }));
    await settled();
    noWrites();
  });
});

// ------------------------------- a stale refusal of Confirm takes the button away

describe("the focus after a refused Confirm and a new list", () => {
  const COMPANY = {
    category: "company",
    typeCode: "company_revision",
    status: "waiting_documents",
    clientId: 7,
  };
  const ONLY_ONE = readOf(null, [ONE]);

  async function refusedConfirm() {
    const user = userEvent.setup();
    const late = deferred<unknown>();
    apiMock.get.mockResolvedValueOnce(ONLY_ONE);
    apiMock.get.mockReturnValueOnce(late.promise);
    apiMock.put.mockRejectedValue(conflict("company_not_linked"));
    render(
      <>
        <PracticeSubjectLine
          practiceId={10}
          canEdit
          cockpit={false}
          {...COMPANY}
        />
        <button type="button">Elsewhere</button>
      </>,
    );
    await screen.findByTestId("practice-subject-line");
    await user.click(button("Confirm"));
    await waitFor(() => expect(getsOf()).toBe(2));
    await settled();
    const answer = (read: unknown) =>
      act(async () => {
        late.resolve(read);
      });
    return { answer };
  }

  it("goes to the select when the new list has two candidates", async () => {
    const { answer } = await refusedConfirm();
    await answer(readOf(null, [TWO, THREE]));
    noButton("Confirm");
    await waitFor(() => expect(document.activeElement).toBe(select()));
  });

  it("goes to the select when the new list answers at once", async () => {
    apiMock.get.mockResolvedValue(readOf(null, [TWO, THREE]));
    apiMock.get.mockResolvedValueOnce(ONLY_ONE);
    apiMock.put.mockRejectedValue(conflict("company_not_linked"));
    render(
      <PracticeSubjectLine
        practiceId={10}
        canEdit
        cockpit={false}
        {...COMPANY}
      />,
    );
    await screen.findByTestId("practice-subject-line");
    await userEvent.click(button("Confirm"));
    await waitFor(() => expect(stateOfLine()).toBe("unset"));
    await waitFor(() => expect(document.activeElement).toBe(select()));
  });

  it("stays on Confirm when one candidate is still there", async () => {
    const { answer } = await refusedConfirm();
    await answer(readOf(null, [TWO]));
    await waitFor(() => expect(document.activeElement).toBe(button("Confirm")));
    expect(button("Confirm").disabled).toBe(false);
  });

  it("goes to Change when the new read has a subject and no candidate", async () => {
    const { answer } = await refusedConfirm();
    await answer(readOf(subjectOf(9, "Example Nine Ltd", false), []));
    await waitFor(() => expect(document.activeElement).toBe(button("Change")));
  });

  it("goes nowhere when the line is gone", async () => {
    const { answer } = await refusedConfirm();
    await answer(readOf(null, []));
    expect(line()).toBeNull();
    expect(document.activeElement).toBe(document.body);
  });

  it("is not stolen when the person moved while the list was read", async () => {
    const { answer } = await refusedConfirm();
    const elsewhere = button("Elsewhere");
    act(() => elsewhere.focus());
    await answer(readOf(null, [TWO, THREE]));
    await settled();
    expect(select()).toBeTruthy();
    expect(document.activeElement).toBe(elsewhere);
  });
});

// ------------------------------------------- an accepted write with no readable body

describe("a write that is accepted and whose body cannot be read", () => {
  const unreadable = [
    [
      "a body of the wrong shape",
      (write: typeof apiMock.put) => write.mockResolvedValue({ x: 1 }),
    ],
    [
      "a body that is not JSON",
      (write: typeof apiMock.put) =>
        write.mockRejectedValue(new SyntaxError("Unexpected token")),
    ],
  ] as const;

  async function save(write: (mock: typeof apiMock.put) => void) {
    const changed = vi.fn();
    const user = userEvent.setup();
    apiMock.get.mockResolvedValueOnce(SET_ONE);
    const view = render(
      <PracticeSubjectLine
        practiceId={10}
        canEdit
        cockpit={false}
        onSubjectChange={changed}
      />,
    );
    await screen.findByTestId("practice-subject-line");
    await user.click(button("Change"));
    await user.selectOptions(select(), "2");
    write(apiMock.put);
    write(apiMock.delete);
    return { user, changed, view };
  }

  const nothingRefused = () => expect(toastMock.error).not.toHaveBeenCalled();

  it.each(unreadable)(
    "%s: the re-read shows the chosen company, so it is said to be set",
    async (_name, write) => {
      const { user, changed } = await save(write);
      apiMock.get.mockResolvedValueOnce(SET_TWO);
      await user.click(button("Save"));
      await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
      expect(getsOf()).toBe(2);
      expect(text()).toContain("About company: Example Two Ltd");
      expect(screen.queryByLabelText(SELECT_LABEL)).toBeNull();
      expect(toastMock.success).toHaveBeenCalledWith("Subject company set", {
        description: "Example Two Ltd",
      });
      await waitFor(() =>
        expect(document.activeElement).toBe(button("Change")),
      );
      nothingRefused();
    },
  );

  it.each(unreadable)(
    "%s: the re-read shows no subject after a Remove, so it is said to be removed",
    async (_name, write) => {
      const { user, changed } = await save(write);
      apiMock.get.mockResolvedValueOnce(NOT_SET);
      await user.click(button("Remove"));
      await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
      expect(stateOfLine()).toBe("unset");
      expect(toastMock.success).toHaveBeenCalledWith("Subject company removed");
      await waitFor(() => expect(document.activeElement).toBe(select()));
      nothingRefused();
    },
  );

  it.each([
    ["Save", SET_ONE, "Example One Ltd"],
    [
      "Save",
      readOf(subjectOf(3, "Example Three Ltd"), [ONE, TWO]),
      "Example Three Ltd",
    ],
    ["Save", NOT_SET, "not set"],
    ["Remove", SET_ONE, "Example One Ltd"],
  ])(
    "%s: the re-read shows another value, shown with no success",
    async (name, read, shownName) => {
      const { user, changed } = await save((write) =>
        write.mockResolvedValue({ x: 1 }),
      );
      apiMock.get.mockResolvedValueOnce(read);
      await user.click(button(name));
      await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
      expect(text()).toContain(`About company: ${shownName}`);
      expect(toastMock.success).not.toHaveBeenCalled();
      expect(toastMock.base).not.toHaveBeenCalled();
      nothingRefused();
    },
  );

  it.each([
    ["rejects", () => apiMock.get.mockRejectedValueOnce(new Error("offline"))],
    ["has a wrong body", () => apiMock.get.mockResolvedValueOnce({ x: 1 })],
  ])(
    "says neither saved nor refused when the re-read %s",
    async (_name, arrange) => {
      const { user, changed } = await save((write) =>
        write.mockResolvedValue({ x: 1 }),
      );
      arrange();
      await user.click(button("Save"));
      await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
      expect(toastMock.base).toHaveBeenCalledWith(UNREADABLE);
      expect(toastMock.success).not.toHaveBeenCalled();
      expect(text()).toContain("About company: Example One Ltd");
      expect(select().value).toBe("2");
      expect(button("Save").disabled).toBe(false);
      nothingRefused();
    },
  );

  it("says and tells nothing when the line is gone during the re-read", async () => {
    const { user, changed, view } = await save((write) =>
      write.mockResolvedValue({ x: 1 }),
    );
    const late = deferred<unknown>();
    apiMock.get.mockReturnValueOnce(late.promise);
    await user.click(button("Save"));
    await waitFor(() => expect(getsOf()).toBe(2));
    view.unmount();
    await act(async () => {
      late.resolve(SET_TWO);
    });
    expect(changed).not.toHaveBeenCalled();
    expect(toastMock.base).not.toHaveBeenCalled();
    expect(toastMock.success).not.toHaveBeenCalled();
    nothingRefused();
  });

  it("does not let an older read win over the re-read", async () => {
    const { user, changed } = await save((write) =>
      write.mockRejectedValueOnce(conflict("company_not_linked")),
    );
    const older = deferred<unknown>();
    apiMock.get.mockReturnValueOnce(older.promise);
    await user.click(button("Save"));
    await waitFor(() => expect(button("Save").disabled).toBe(false));
    apiMock.put.mockResolvedValue({ x: 1 });
    apiMock.get.mockResolvedValueOnce(SET_TWO);
    await user.click(button("Save"));
    await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
    await act(async () => {
      older.resolve(SET_ONE);
    });
    expect(text()).toContain("About company: Example Two Ltd");
    expect(text()).not.toContain("Example One Ltd");
  });

  it("holds no target at the unreadable site: the editor stays, so a later render does not move the focus", async () => {
    const { user, view } = await save((write) =>
      write.mockResolvedValue({ x: 1 }),
    );
    apiMock.get.mockRejectedValueOnce(new Error("offline"));
    await user.click(button("Save"));
    await waitFor(() =>
      expect(toastMock.base).toHaveBeenCalledWith(UNREADABLE),
    );
    await settled();
    expect(document.activeElement).toBe(button("Save"));
    act(() => button("Save").blur());
    view.rerender(
      <PracticeSubjectLine practiceId={10} canEdit cockpit={false} />,
    );
    await settled();
    expect(document.activeElement).toBe(document.body);
  });

  it("holds no target when the re-read shows no subject and no proposal: the editor stays", async () => {
    const user = userEvent.setup();
    apiMock.get.mockResolvedValueOnce(NOT_SET);
    const view = render(
      <PracticeSubjectLine practiceId={10} canEdit cockpit={false} />,
    );
    await screen.findByTestId("practice-subject-line");
    await user.selectOptions(select(), "2");
    apiMock.put.mockResolvedValue({ x: 1 });
    apiMock.get.mockResolvedValueOnce(NOT_SET);
    await user.click(button("Save"));
    await waitFor(() => expect(getsOf()).toBe(2));
    await settled();
    expect(select()).toBeTruthy();
    expect(document.activeElement).toBe(button("Save"));
    // Save is disabled again (the choice was cleared): the focus is dropped by way of a scratch input.
    act(() => {
      const scratch = document.createElement("input");
      document.body.appendChild(scratch);
      scratch.focus();
      scratch.blur();
      scratch.remove();
    });
    view.rerender(
      <PracticeSubjectLine practiceId={10} canEdit cockpit={false} />,
    );
    await settled();
    expect(document.activeElement).toBe(document.body);
  });

  describe("when the practice changes during the write", () => {
    const FIVE = readOf(subjectOf(5, "Example Five Ltd"), [
      candidate(5, "Example Five Ltd", true),
    ]);
    const urlOf = (id: number) => `/api/crm/practices/${id}/subject-company`;
    const view = (id: number, changed: () => void) => (
      <PracticeSubjectLine
        practiceId={id}
        canEdit
        cockpit={false}
        onSubjectChange={changed}
      />
    );

    async function startSave(changed: () => void) {
      const user = userEvent.setup();
      apiMock.get.mockImplementation((url: string) =>
        Promise.resolve(url === urlOf(10) ? SET_ONE : FIVE),
      );
      const shown = render(view(10, changed));
      await screen.findByTestId("practice-subject-line");
      await user.click(button("Change"));
      await user.selectOptions(select(), "2");
      return { user, shown };
    }

    it("draws the readable answer of the old practice on no line of the new one", async () => {
      const changed = vi.fn();
      const { user, shown } = await startSave(changed);
      const answer = deferred<unknown>();
      apiMock.put.mockReturnValue(answer.promise);
      await user.click(button("Save"));
      shown.rerender(view(11, changed));
      await waitFor(() => expect(text()).toContain("Example Five Ltd"));
      await act(async () => {
        answer.resolve(SET_TWO);
      });
      await settled();
      expect(text()).toContain("About company: Example Five Ltd");
      expect(text()).not.toContain("Example Two Ltd");
      expect(changed).not.toHaveBeenCalled();
      expect(toastMock.success).not.toHaveBeenCalled();
    });

    it("says the refusal of the old practice, reads no more of it and keeps the new line", async () => {
      const changed = vi.fn();
      const { user, shown } = await startSave(changed);
      const answer = deferred<unknown>();
      apiMock.put.mockReturnValue(answer.promise);
      await user.click(button("Save"));
      shown.rerender(view(11, changed));
      await waitFor(() => expect(text()).toContain("Example Five Ltd"));
      await act(async () => {
        answer.reject(conflict("company_not_linked"));
      });
      await settled();
      expect(toastMock.error).toHaveBeenCalledTimes(1);
      expect(
        apiMock.get.mock.calls.filter(([url]) => url === urlOf(10)),
      ).toHaveLength(1);
      expect(text()).toContain("About company: Example Five Ltd");
      expect(text()).not.toContain("Example One Ltd");
    });

    it("says nothing and tells nothing when the re-read of the old practice was replaced", async () => {
      const changed = vi.fn();
      const { user, shown } = await startSave(changed);
      apiMock.put.mockResolvedValue({ x: 1 });
      const older = deferred<unknown>();
      apiMock.get.mockImplementation((url: string) =>
        url === urlOf(10) ? older.promise : Promise.resolve(FIVE),
      );
      await user.click(button("Save"));
      await waitFor(() => expect(getsOf()).toBe(2));
      shown.rerender(view(11, changed));
      await waitFor(() => expect(text()).toContain("Example Five Ltd"));
      await act(async () => {
        older.resolve(SET_TWO);
      });
      await settled();
      expect(toastMock.base).not.toHaveBeenCalled();
      expect(toastMock.success).not.toHaveBeenCalled();
      expect(toastMock.error).not.toHaveBeenCalled();
      expect(changed).not.toHaveBeenCalled();
      expect(text()).toContain("About company: Example Five Ltd");
    });
  });
});
