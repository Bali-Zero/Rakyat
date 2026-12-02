/**
 * The group of practices under the header of the practice page, in both looks.
 * The test mocks `@/lib/api` (the HTTP calls of the contract), not the hook,
 * and keeps the real ApiError.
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

import { PracticeGroupStrip } from "./PracticeGroupStrip";
import styles from "./PracticeGroupStrip.module.css";

const URL_A = "/api/crm/practices/10/case";
const URL_B = "/api/crm/practices/20/case";
const REMOVE_QUESTION = "Remove this practice from the group? The others stay.";
const NOT_GROUPED =
  "One of these practices can no longer be grouped. The list was refreshed.";

function member(id: number, over: Record<string, unknown> = {}) {
  return {
    practice_id: id,
    practice_type_name: `Service ${id}`,
    status: "in_progress",
    state: "open",
    for: null,
    is_this: false,
    ...over,
  };
}

const group = {
  id: 5,
  title: "Group A",
  done: 1,
  total: 3,
  members: [
    member(10, { is_this: true }),
    member(11, { state: "done", status: "completed", for: "Dependent One" }),
    member(12, { state: "cancelled", status: "cancelled" }),
    member(13),
  ],
};

const candidate = (id: number, forName: string | null = null) => ({
  practice_id: id,
  practice_type_name: `Service ${id}`,
  status: "in_progress",
  for: forName,
});

const proposal = {
  declined: false,
  cases: [{ id: 5, title: "Group A", total: 2 }],
  candidates: [candidate(11, "Dependent One"), candidate(12)],
};

const readOf = (groupRead: unknown, proposalRead: unknown = null) => ({
  case: groupRead,
  proposal: proposalRead,
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

const conflict = (code: string) =>
  new ApiError("Conflict", 409, { detail: { code, message: "m" } });

const getsOf = (url: string) =>
  apiMock.get.mock.calls.filter(([called]) => called === url).length;

const button = (name: string) => screen.getByRole("button", { name });
const findButton = (name: string) => screen.findByRole("button", { name });
const noButton = (name: string) =>
  expect(screen.queryByRole("button", { name })).toBeNull();
const box = (name: string) => screen.getByRole("checkbox", { name });
const noBox = (name: string) =>
  expect(screen.queryByRole("checkbox", { name })).toBeNull();
const said = (text: string) =>
  expect(toastMock.success).toHaveBeenCalledWith(text);
const refused = (text: string) =>
  expect(toastMock.error).toHaveBeenCalledWith(text);

const LOOKS = [
  ["cockpit", true],
  ["legacy", false],
] as const;

const CASE_WORD = /\bcases?\b/i;

function everyToast() {
  return [...toastMock.success.mock.calls, ...toastMock.error.mock.calls].map(
    ([text]) => String(text),
  );
}

describe.each(LOOKS)("PracticeGroupStrip, %s look", (_look, cockpit) => {
  function draw(canEdit: boolean, id = 10) {
    return render(
      <PracticeGroupStrip
        practiceId={id}
        canEdit={canEdit}
        cockpit={cockpit}
      />,
    );
  }

  async function settle() {
    await waitFor(() => expect(apiMock.get).toHaveBeenCalled());
    await act(async () => {});
  }

  beforeEach(() => {
    // Nothing queued by one test (a once-value left over) may reach the next
    for (const fn of [
      ...Object.values(apiMock),
      toastMock.base,
      toastMock.success,
      toastMock.error,
    ])
      fn.mockReset();
  });

  afterEach(() => {
    cleanup();
  });

  describe("what the read says", () => {
    it("shows nothing, not even a box, while the read is not answered", async () => {
      const pending = deferred<unknown>();
      apiMock.get.mockReturnValue(pending.promise);
      const { container } = draw(true);
      expect(container.innerHTML).toBe("");
      await act(async () => {
        pending.resolve(readOf(null));
      });
      expect(container.innerHTML).toBe("");
    });

    it.each([
      ["a status 500", () => Promise.reject(new ApiError("x", 500))],
      ["a status 404", () => Promise.reject(new ApiError("x", 404))],
      ["no connection", () => Promise.reject(new Error("offline"))],
      ["a malformed body", () => Promise.resolve({ case: { id: 1 } })],
      ["a body that is not an object", () => Promise.resolve("ok")],
    ])("shows nothing after %s", async (_name, answer) => {
      apiMock.get.mockImplementation(answer);
      const { container } = draw(true);
      await settle();
      expect(container.innerHTML).toBe("");
    });

    it.each([true, false])(
      "shows nothing with neither a group nor a proposal (canEdit %s)",
      async (canEdit) => {
        apiMock.get.mockResolvedValue(readOf(null));
        const { container } = draw(canEdit);
        await settle();
        expect(container.innerHTML).toBe("");
      },
    );

    it("shows nothing for a proposal that offers nothing", async () => {
      apiMock.get.mockResolvedValue(
        readOf(null, { declined: false, cases: [], candidates: [] }),
      );
      const { container } = draw(true);
      await settle();
      expect(container.innerHTML).toBe("");
    });

    it.each([false, true])(
      "shows nothing of a proposal to a reader (declined %s)",
      async (declined) => {
        apiMock.get.mockResolvedValue(readOf(null, { ...proposal, declined }));
        const { container } = draw(false);
        await settle();
        expect(container.innerHTML).toBe("");
      },
    );
  });

  describe("a group", () => {
    it("says what the group is and how far it is, and lists the practices in the order of the read", async () => {
      apiMock.get.mockResolvedValue(readOf(group));
      draw(false);
      const region = await screen.findByRole("region", {
        name: "Group of practices",
      });
      expect(
        within(region).getByRole("heading", { name: "Part of: Group A" }),
      ).toBeTruthy();
      expect(within(region).getByText("1 of 3 done")).toBeTruthy();
      const list = within(region).getByRole("list", {
        name: "Practices in this group",
      });
      const items = within(list).getAllByRole("listitem");
      expect(items.map((item) => item.textContent)).toEqual([
        "Service 10this one",
        "Service 11 for Dependent Onedone",
        "Service 12cancelled",
        "Service 13",
      ]);
    });

    it("links every other practice to its page by the service name, and writes this one as plain text", async () => {
      apiMock.get.mockResolvedValue(readOf(group));
      draw(false);
      const list = await screen.findByRole("list", {
        name: "Practices in this group",
      });
      const links = within(list).getAllByRole("link");
      expect(links.map((link) => link.textContent)).toEqual([
        "Service 11",
        "Service 12",
        "Service 13",
      ]);
      expect(links.map((link) => link.getAttribute("href"))).toEqual([
        "/process/11",
        "/process/12",
        "/process/13",
      ]);
      expect(within(list).queryByRole("link", { name: /10/ })).toBeNull();
      expect(within(list).getByText("this one").closest("a")).toBeNull();
      expect(within(list).getByText("Service 10").closest("a")).toBeNull();
    });

    it("tags a practice that is done or cancelled with a word, and an open one with nothing", async () => {
      apiMock.get.mockResolvedValue(readOf(group));
      draw(false);
      const list = await screen.findByRole("list", {
        name: "Practices in this group",
      });
      const [, done, cancelled, open] = within(list).getAllByRole("listitem");
      expect(within(done).getByText("done")).toBeTruthy();
      expect(within(cancelled).getByText("cancelled")).toBeTruthy();
      expect(open.textContent).toBe("Service 13");
      expect(within(open).queryByText("done")).toBeNull();
      expect(within(open).queryByText("cancelled")).toBeNull();
    });

    it("names the service as Practice when the read gives a blank name", async () => {
      apiMock.get.mockResolvedValue(
        readOf({
          ...group,
          members: [
            member(10, { is_this: true }),
            member(11, { practice_type_name: "  " }),
          ],
        }),
      );
      draw(false);
      const link = await screen.findByRole("link", { name: "Practice" });
      expect(link).toBeTruthy();
    });

    it("offers no way to remove a practice to someone who cannot change it", async () => {
      apiMock.get.mockResolvedValue(readOf(group));
      draw(false);
      await screen.findByRole("heading", { name: "Part of: Group A" });
      noButton("Remove from this group");
    });

    it("shows the group and not a proposal when the read gives both", async () => {
      apiMock.get.mockResolvedValue(readOf(group, proposal));
      draw(true);
      await screen.findByRole("heading", { name: "Part of: Group A" });
      noButton("Group them");
    });

    it("asks before it removes, and Cancel closes the question without a request", async () => {
      const user = userEvent.setup();
      apiMock.get.mockResolvedValue(readOf(group));
      draw(true);
      const open = await findButton("Remove from this group");
      expect(open).toHaveAttribute("aria-expanded", "false");
      await user.click(open);
      expect(open).toHaveAttribute("aria-expanded", "true");
      const confirm = screen.getByRole("group", { name: REMOVE_QUESTION });
      const remove = within(confirm).getByRole("button", { name: "Remove" });
      expect(remove).toBeTruthy();
      await user.click(within(confirm).getByRole("button", { name: "Cancel" }));
      expect(screen.queryByText(REMOVE_QUESTION)).toBeNull();
      expect(apiMock.delete).not.toHaveBeenCalled();
    });

    it("removes the practice, says so and reads again", async () => {
      const user = userEvent.setup();
      apiMock.get
        .mockResolvedValueOnce(readOf(group))
        .mockResolvedValueOnce(readOf(null));
      apiMock.delete.mockResolvedValue({ left: true });
      const { container } = draw(true);
      await user.click(await findButton("Remove from this group"));
      await user.click(button("Remove"));
      await waitFor(() => expect(apiMock.delete).toHaveBeenCalledWith(URL_A));
      await waitFor(() => said("Removed from the group."));
      await waitFor(() => expect(container.innerHTML).toBe(""));
      expect(getsOf(URL_A)).toBe(2);
    });

    it("words a refusal to remove, closes the question and reads again", async () => {
      const user = userEvent.setup();
      apiMock.get.mockResolvedValue(readOf(group));
      apiMock.delete.mockRejectedValue(conflict("not_in_a_case"));
      draw(true);
      await user.click(await findButton("Remove from this group"));
      await user.click(button("Remove"));
      await waitFor(() => refused("This practice is not in a group."));
      expect(screen.queryByText(REMOVE_QUESTION)).toBeNull();
      expect(getsOf(URL_A)).toBe(2);
    });
  });

  describe("a proposal", () => {
    const together =
      "2 other open practices of this client. Do they belong together?";

    it("asks whether the other open practices belong together, and offers the choices", async () => {
      apiMock.get.mockResolvedValue(readOf(null, proposal));
      draw(true);
      const region = await screen.findByRole("region", {
        name: "Group of practices",
      });
      expect(within(region).getByText(together)).toBeTruthy();
      expect(button("Group them")).toBeTruthy();
      expect(button("Keep separate")).toBeTruthy();
      expect(button("Add")).toBeTruthy();
      expect(
        within(region).getByText("Add to: Group A (2 practices)"),
      ).toBeTruthy();
    });

    it("says one practice in the singular", async () => {
      apiMock.get.mockResolvedValue(
        readOf(null, {
          declined: false,
          cases: [{ id: 5, title: "Group A", total: 1 }],
          candidates: [candidate(11)],
        }),
      );
      draw(true);
      const banner =
        "1 other open practice of this client. Do they belong together?";
      expect(await screen.findByText(banner)).toBeTruthy();
      expect(screen.getByText("Add to: Group A (1 practice)")).toBeTruthy();
    });

    it("asks whether this practice belongs to a group when there is no candidate", async () => {
      apiMock.get.mockResolvedValue(
        readOf(null, { ...proposal, candidates: [] }),
      );
      draw(true);
      const banner =
        "This client has a group of practices. Does this one belong to it?";
      expect(await screen.findByText(banner)).toBeTruthy();
      noButton("Group them");
      expect(button("Keep separate")).toBeTruthy();
    });

    it("offers only the form when there is no group to join", async () => {
      apiMock.get.mockResolvedValue(readOf(null, { ...proposal, cases: [] }));
      draw(true);
      await findButton("Group them");
      noButton("Add");
      expect(screen.queryByText(/^Add to:/)).toBeNull();
    });

    it("keeps the practice separate: says so, and shows the quiet line", async () => {
      const user = userEvent.setup();
      apiMock.get
        .mockResolvedValueOnce(readOf(null, proposal))
        .mockResolvedValueOnce(readOf(null, { ...proposal, declined: true }));
      apiMock.post.mockResolvedValue({ declined: true });
      draw(true);
      await user.click(await findButton("Keep separate"));
      await waitFor(() =>
        expect(apiMock.post).toHaveBeenCalledWith(`${URL_A}/decline`),
      );
      await waitFor(() => said("Kept separate."));
      expect(await screen.findByText("Kept separate.")).toBeTruthy();
      expect(button("Group with other practices")).toBeTruthy();
      expect(getsOf(URL_A)).toBe(2);
    });

    it("adds this practice to a group, and says so", async () => {
      const user = userEvent.setup();
      apiMock.get
        .mockResolvedValueOnce(readOf(null, proposal))
        .mockResolvedValueOnce(readOf(group));
      apiMock.post.mockResolvedValue({});
      draw(true);
      await user.click(await findButton("Add"));
      await waitFor(() =>
        expect(apiMock.post).toHaveBeenCalledWith(URL_A, { case_id: 5 }),
      );
      await waitFor(() => said("Added to the group."));
      const heading = await screen.findByRole("heading", {
        name: "Part of: Group A",
      });
      expect(heading).toBeTruthy();
    });

    it("describes each Add button by the group it adds to", async () => {
      apiMock.get.mockResolvedValue(
        readOf(null, {
          ...proposal,
          cases: [
            { id: 5, title: "Group A", total: 2 },
            { id: 6, title: "Group B", total: 3 },
          ],
        }),
      );
      draw(true);
      const adds = await screen.findAllByRole("button", { name: "Add" });
      const described = adds.map((add) => {
        const id = add.getAttribute("aria-describedby") ?? "";
        return document.getElementById(id)?.textContent;
      });
      expect(described).toEqual([
        "Add to: Group A (2 practices)",
        "Add to: Group B (3 practices)",
      ]);
    });
  });

  describe("a declined proposal", () => {
    const declined = { ...proposal, declined: true };

    it("shows one quiet line, not the banner", async () => {
      apiMock.get.mockResolvedValue(readOf(null, declined));
      draw(true);
      expect(await screen.findByText("Kept separate.")).toBeTruthy();
      expect(button("Group with other practices")).toBeTruthy();
      expect(screen.queryByText(/Do they belong together/)).toBeNull();
      noButton("Group them");
      noButton("Keep separate");
      noButton("Add");
    });

    it("opens the same choices as the banner from its button", async () => {
      const user = userEvent.setup();
      apiMock.get.mockResolvedValue(readOf(null, declined));
      draw(true);
      await user.click(await findButton("Group with other practices"));
      const banner =
        "2 other open practices of this client. Do they belong together?";
      expect(screen.getByText(banner)).toBeTruthy();
      expect(button("Group them")).toBeTruthy();
      expect(button("Keep separate")).toBeTruthy();
      expect(button("Add")).toBeTruthy();
      expect(screen.queryByText("Kept separate.")).toBeNull();
    });
  });

  describe("the form", () => {
    async function openForm(user: ReturnType<typeof userEvent.setup>) {
      apiMock.get.mockResolvedValue(readOf(null, proposal));
      draw(true);
      await user.click(await findButton("Group them"));
      return button("Create the group");
    }

    const dependent = "Service 11 for Dependent One";

    it("opens inline with a labelled field, nothing filled in and no practice ticked", async () => {
      const user = userEvent.setup();
      const create = await openForm(user);
      const field = screen.getByLabelText("Name of the group");
      expect(field).toHaveValue("");
      expect(field).toHaveAttribute(
        "placeholder",
        "Investor permit and company set-up",
      );
      expect(field).toHaveFocus();
      expect(screen.queryByRole("dialog")).toBeNull();
      const boxes = screen.getAllByRole("checkbox");
      expect(boxes).toHaveLength(2);
      for (const each of boxes) expect(each).not.toBeChecked();
      expect(box(dependent)).toBeTruthy();
      expect(box("Service 12")).toBeTruthy();
      expect(create).toBeDisabled();
    });

    it("enables Create the group only with a name and at least one tick", async () => {
      const user = userEvent.setup();
      const create = await openForm(user);
      const field = screen.getByLabelText("Name of the group");
      await user.type(field, "Group A");
      expect(create).toBeDisabled();
      await user.click(box("Service 12"));
      expect(create).toBeEnabled();
      await user.clear(field);
      expect(create).toBeDisabled();
      await user.type(field, "   ");
      expect(create).toBeDisabled();
      await user.type(field, "Group A");
      expect(create).toBeEnabled();
      await user.click(box("Service 12"));
      expect(create).toBeDisabled();
    });

    it("refuses a name of more than 120 characters once trimmed, and announces why", async () => {
      const user = userEvent.setup();
      const create = await openForm(user);
      const field = screen.getByLabelText("Name of the group");
      await user.click(box("Service 12"));
      await user.click(field);
      await user.paste(`  ${"x".repeat(120)}  `);
      expect(create).toBeEnabled();
      expect(screen.queryByRole("alert")).toBeNull();
      await user.type(field, "y");
      expect(create).toBeDisabled();
      const alert = screen.getByRole("alert");
      expect(alert).toHaveTextContent(
        "The name can have at most 120 characters.",
      );
      expect(field).toHaveAttribute("aria-invalid", "true");
      expect(field.getAttribute("aria-describedby")).toBe(alert.id);
    });

    it("sends the trimmed name and the ticked practices, then shows the group with the focus on its heading", async () => {
      const user = userEvent.setup();
      apiMock.post.mockResolvedValue({});
      const create = await openForm(user);
      apiMock.get.mockResolvedValue(readOf(group));
      const field = screen.getByLabelText("Name of the group");
      await user.type(field, "  Group A  ");
      await user.click(box(dependent));
      await user.click(box("Service 12"));
      await user.click(box("Service 12"));
      await user.click(create);
      await waitFor(() =>
        expect(apiMock.post).toHaveBeenCalledWith(URL_A, {
          title: "Group A",
          practice_ids: [11],
        }),
      );
      await waitFor(() => said("Group created."));
      const heading = await screen.findByRole("heading", {
        name: "Part of: Group A",
      });
      await waitFor(() => expect(heading).toHaveFocus());
      expect(screen.queryByLabelText("Name of the group")).toBeNull();
    });

    it("sends the ticked practices in the order of the read", async () => {
      const user = userEvent.setup();
      apiMock.post.mockResolvedValue({});
      const create = await openForm(user);
      await user.type(screen.getByLabelText("Name of the group"), "Group A");
      await user.click(box("Service 12"));
      await user.click(box(dependent));
      await user.click(create);
      await waitFor(() =>
        expect(apiMock.post).toHaveBeenCalledWith(URL_A, {
          title: "Group A",
          practice_ids: [11, 12],
        }),
      );
    });

    it("closes with Cancel, sends nothing, and gives the focus back to Group them", async () => {
      const user = userEvent.setup();
      await openForm(user);
      await user.click(button("Cancel"));
      expect(screen.queryByLabelText("Name of the group")).toBeNull();
      expect(apiMock.post).not.toHaveBeenCalled();
      expect(button("Group them")).toHaveFocus();
    });

    it("opens empty again after it was closed", async () => {
      const user = userEvent.setup();
      await openForm(user);
      await user.type(screen.getByLabelText("Name of the group"), "Group A");
      await user.click(box("Service 12"));
      await user.click(button("Cancel"));
      await user.click(button("Group them"));
      expect(screen.getByLabelText("Name of the group")).toHaveValue("");
      expect(box("Service 12")).not.toBeChecked();
    });

    it("keeps the form and the name after a refusal, drops a practice that is gone, and reads again", async () => {
      const user = userEvent.setup();
      apiMock.post.mockRejectedValue(conflict("not_available"));
      const create = await openForm(user);
      await user.type(screen.getByLabelText("Name of the group"), "Group A");
      await user.click(box("Service 12"));
      const remaining = { ...proposal, candidates: [candidate(11)] };
      apiMock.get.mockResolvedValue(readOf(null, remaining));
      await user.click(create);
      await waitFor(() => refused(NOT_GROUPED));
      expect(screen.getByLabelText("Name of the group")).toHaveValue("Group A");
      await waitFor(() => noBox("Service 12"));
      expect(button("Create the group")).toBeDisabled();
      expect(getsOf(URL_A)).toBe(2);
    });
  });

  describe("refusals and failures", () => {
    const again = "Couldn't save. Try again.";

    it.each([
      [
        conflict("already_in_a_case"),
        "This practice is already in a group.",
        2,
      ],
      [conflict("not_available"), NOT_GROUPED, 2],
      [conflict("case_not_available"), "That group is no longer available.", 2],
      [conflict("not_in_a_case"), "This practice is not in a group.", 2],
      [conflict("practice_closed"), "This practice is closed.", 2],
      [conflict("something_new"), again, 2],
      [new ApiError("Forbidden", 403), "You can't change this practice.", 2],
      [new ApiError("Gone", 404), "This practice is no longer available.", 2],
      [new ApiError("Unprocessable", 422), again, 1],
      [new ApiError("Server error", 500), again, 1],
      [new Error("offline"), again, 1],
    ])("words %#, and its re-read", async (fail, text, n) => {
      const user = userEvent.setup();
      apiMock.get.mockResolvedValue(readOf(null, proposal));
      apiMock.post.mockRejectedValue(fail);
      draw(true);
      await user.click(await findButton("Keep separate"));
      await waitFor(() => refused(text));
      expect(toastMock.error).toHaveBeenCalledTimes(1);
      expect(toastMock.success).not.toHaveBeenCalled();
      await act(async () => {});
      expect(getsOf(URL_A)).toBe(n);
      expect(button("Keep separate")).toBeEnabled();
    });
  });

  describe("an action in flight", () => {
    it("disables every button and ignores a second click", async () => {
      const user = userEvent.setup();
      const sent = deferred<unknown>();
      apiMock.get.mockResolvedValue(readOf(null, proposal));
      apiMock.post.mockReturnValue(sent.promise);
      draw(true);
      const keep = await findButton("Keep separate");
      await user.click(keep);
      await user.click(keep);
      expect(apiMock.post).toHaveBeenCalledTimes(1);
      expect(keep).toBeDisabled();
      expect(button("Group them")).toBeDisabled();
      expect(button("Add")).toBeDisabled();
      await act(async () => {
        sent.resolve({});
      });
      await waitFor(() => expect(keep).toBeEnabled());
    });

    it("locks the removal the same way", async () => {
      const user = userEvent.setup();
      const sent = deferred<unknown>();
      apiMock.get.mockResolvedValue(readOf(group));
      apiMock.delete.mockReturnValue(sent.promise);
      draw(true);
      await user.click(await findButton("Remove from this group"));
      const remove = button("Remove");
      await user.click(remove);
      await user.click(remove);
      expect(apiMock.delete).toHaveBeenCalledTimes(1);
      expect(remove).toBeDisabled();
      expect(button("Cancel")).toBeDisabled();
      expect(button("Remove from this group")).toBeDisabled();
      await act(async () => {
        sent.resolve({ left: true });
      });
    });

    it("locks the form: Create the group, the practices and Cancel", async () => {
      const user = userEvent.setup();
      const sent = deferred<unknown>();
      apiMock.get.mockResolvedValue(readOf(null, proposal));
      apiMock.post.mockReturnValue(sent.promise);
      draw(true);
      await user.click(await findButton("Group them"));
      await user.type(screen.getByLabelText("Name of the group"), "Group A");
      await user.click(box("Service 12"));
      const create = button("Create the group");
      await user.click(create);
      await user.click(create);
      expect(apiMock.post).toHaveBeenCalledTimes(1);
      expect(create).toBeDisabled();
      expect(button("Cancel")).toBeDisabled();
      expect(box("Service 12")).toBeDisabled();
      await act(async () => {
        sent.resolve({});
      });
    });
  });

  describe("nothing of a practice outlives it", () => {
    it("announces nothing and reads nothing for an action that returns after the practice changed", async () => {
      const user = userEvent.setup();
      const sent = deferred<unknown>();
      apiMock.get.mockImplementation(async (url: string) =>
        url === URL_A ? readOf(null, proposal) : readOf(null),
      );
      apiMock.post.mockReturnValue(sent.promise);
      const view = draw(true);
      await user.click(await findButton("Keep separate"));
      view.rerender(
        <PracticeGroupStrip practiceId={20} canEdit cockpit={cockpit} />,
      );
      await waitFor(() => expect(getsOf(URL_B)).toBe(1));
      await act(async () => {
        sent.resolve({});
      });
      await act(async () => {});
      expect(toastMock.success).not.toHaveBeenCalled();
      expect(toastMock.error).not.toHaveBeenCalled();
      expect(getsOf(URL_A)).toBe(1);
      expect(view.container.innerHTML).toBe("");
    });

    it("announces nothing for an action that returns after the unmount", async () => {
      const user = userEvent.setup();
      const sent = deferred<unknown>();
      apiMock.get.mockResolvedValue(readOf(null, proposal));
      apiMock.post.mockReturnValue(sent.promise);
      const view = draw(true);
      await user.click(await findButton("Keep separate"));
      view.unmount();
      await act(async () => {
        sent.resolve({});
      });
      expect(toastMock.success).not.toHaveBeenCalled();
      expect(toastMock.error).not.toHaveBeenCalled();
      expect(getsOf(URL_A)).toBe(1);
    });

    it("starts from nothing on another practice: no open form", async () => {
      const user = userEvent.setup();
      apiMock.get.mockResolvedValue(readOf(null, proposal));
      const view = draw(true);
      await user.click(await findButton("Group them"));
      expect(screen.getByLabelText("Name of the group")).toBeTruthy();
      view.rerender(
        <PracticeGroupStrip practiceId={20} canEdit cockpit={cockpit} />,
      );
      await findButton("Group them");
      expect(screen.queryByLabelText("Name of the group")).toBeNull();
    });
  });

  describe("a practice without a service", () => {
    it("is called Practice, in the list and in the form", async () => {
      apiMock.get.mockResolvedValue(
        readOf({
          ...group,
          members: [
            member(10, { is_this: true, practice_type_name: null }),
            member(11, { practice_type_name: null, status: null }),
          ],
        }),
      );
      const view = draw(false);
      const list = await screen.findByRole("list", {
        name: "Practices in this group",
      });
      const items = within(list).getAllByRole("listitem");
      expect(items.map((item) => item.textContent)).toEqual([
        "Practicethis one",
        "Practice",
      ]);
      expect(within(list).getByRole("link", { name: "Practice" })).toBeTruthy();
      view.unmount();

      const nameless = { ...candidate(11), practice_type_name: null };
      apiMock.get.mockResolvedValue(
        readOf(null, { ...proposal, candidates: [nameless] }),
      );
      draw(true);
      await userEvent.setup().click(await findButton("Group them"));
      expect(box("Practice")).toBeTruthy();
    });
  });

  describe("the focus never falls to the body", () => {
    it("goes back to the trigger when the removal is cancelled", async () => {
      const user = userEvent.setup();
      apiMock.get.mockResolvedValue(readOf(group));
      draw(true);
      const trigger = await findButton("Remove from this group");
      await user.click(trigger);
      await user.click(button("Cancel"));
      expect(trigger).toHaveFocus();
    });

    it("goes to the heading after a removal that leaves a group, and to nothing when the strip is gone", async () => {
      const user = userEvent.setup();
      apiMock.get
        .mockResolvedValueOnce(readOf(group))
        .mockResolvedValueOnce(readOf(null));
      apiMock.delete.mockResolvedValue({ left: true });
      const { container } = draw(true);
      await user.click(await findButton("Remove from this group"));
      await user.click(button("Remove"));
      await waitFor(() => expect(container.innerHTML).toBe(""));
      expect(document.body).toHaveFocus();
    });

    it("goes to the heading after an Add", async () => {
      const user = userEvent.setup();
      apiMock.get
        .mockResolvedValueOnce(readOf(null, proposal))
        .mockResolvedValueOnce(readOf(group));
      apiMock.post.mockResolvedValue({});
      draw(true);
      await user.click(await findButton("Add"));
      const heading = await screen.findByRole("heading", {
        name: "Part of: Group A",
      });
      await waitFor(() => expect(heading).toHaveFocus());
    });

    it("goes to the strip after Keep separate, which has no heading", async () => {
      const user = userEvent.setup();
      apiMock.get
        .mockResolvedValueOnce(readOf(null, proposal))
        .mockResolvedValueOnce(readOf(null, { ...proposal, declined: true }));
      apiMock.post.mockResolvedValue({ declined: true });
      draw(true);
      await user.click(await findButton("Keep separate"));
      const region = await screen.findByRole("region", {
        name: "Group of practices",
      });
      await screen.findByText("Kept separate.");
      await waitFor(() => expect(region).toHaveFocus());
    });

    it("stays on the button after a refusal while the button exists", async () => {
      const user = userEvent.setup();
      apiMock.get.mockResolvedValue(readOf(null, proposal));
      apiMock.post.mockRejectedValue(conflict("not_available"));
      draw(true);
      const keep = await findButton("Keep separate");
      await user.click(keep);
      await waitFor(() => refused(NOT_GROUPED));
      await waitFor(() => expect(keep).toHaveFocus());
    });

    it("goes to the heading after a refusal whose button is gone", async () => {
      const user = userEvent.setup();
      apiMock.get.mockResolvedValue(readOf(group));
      apiMock.delete.mockRejectedValue(conflict("not_in_a_case"));
      draw(true);
      await user.click(await findButton("Remove from this group"));
      await user.click(button("Remove"));
      await waitFor(() => refused("This practice is not in a group."));
      const heading = screen.getByRole("heading", { name: "Part of: Group A" });
      await waitFor(() => expect(heading).toHaveFocus());
    });

    it("moves to Group them when the choices of a declined proposal open", async () => {
      const user = userEvent.setup();
      apiMock.get.mockResolvedValue(
        readOf(null, { ...proposal, declined: true }),
      );
      draw(true);
      await user.click(await findButton("Group with other practices"));
      expect(button("Group them")).toHaveFocus();
    });
  });

  describe("at most 20 practices", () => {
    const many = Array.from({ length: 21 }, (_, index) =>
      candidate(100 + index),
    );
    const limit = "At most 20 practices can be added at once.";

    it("disables the other boxes at 20 ticks, says why politely, and lifts it when one is unticked", async () => {
      const user = userEvent.setup();
      apiMock.get.mockResolvedValue(
        readOf(null, { ...proposal, cases: [], candidates: many }),
      );
      apiMock.post.mockResolvedValue({});
      draw(true);
      await user.click(await findButton("Group them"));
      expect(screen.queryByText(limit)).toBeNull();
      for (let index = 0; index < 20; index += 1)
        await user.click(box(`Service ${100 + index}`));
      expect(box("Service 120")).toBeDisabled();
      expect(box("Service 100")).toBeEnabled();
      const line = screen.getByText(limit);
      expect(line).toHaveAttribute("aria-live", "polite");
      await user.click(box("Service 119"));
      expect(box("Service 120")).toBeEnabled();
      expect(screen.queryByText(limit)).toBeNull();
      await user.click(box("Service 120"));
      await user.type(screen.getByLabelText("Name of the group"), "Group A");
      await user.click(button("Create the group"));
      await waitFor(() => expect(apiMock.post).toHaveBeenCalledTimes(1));
      const body = apiMock.post.mock.calls[0][1] as { practice_ids: number[] };
      expect(body.practice_ids).toHaveLength(20);
      expect(body.practice_ids).not.toContain(119);
    });
  });

  describe("the keyboard alone", () => {
    async function tabTo(
      user: ReturnType<typeof userEvent.setup>,
      target: () => HTMLElement,
    ) {
      for (let step = 0; step < 15; step += 1) {
        if (document.activeElement === target()) return;
        await user.tab();
      }
      expect(document.activeElement).toBe(target());
    }

    it("creates a group: Tab, Enter, type, Space on a practice, Enter", async () => {
      const user = userEvent.setup();
      apiMock.get.mockResolvedValue(readOf(null, proposal));
      apiMock.post.mockResolvedValue({});
      draw(true);
      await findButton("Group them");
      await tabTo(user, () => button("Group them"));
      await user.keyboard("{Enter}");
      expect(screen.getByLabelText("Name of the group")).toHaveFocus();
      await user.keyboard("Group A");
      await tabTo(user, () => box("Service 12"));
      await user.keyboard(" ");
      expect(box("Service 12")).toBeChecked();
      apiMock.get.mockResolvedValue(readOf(group));
      await tabTo(user, () => button("Create the group"));
      await user.keyboard("{Enter}");
      await waitFor(() =>
        expect(apiMock.post).toHaveBeenCalledWith(URL_A, {
          title: "Group A",
          practice_ids: [12],
        }),
      );
      const heading = await screen.findByRole("heading", {
        name: "Part of: Group A",
      });
      await waitFor(() => expect(heading).toHaveFocus());
    });

    it("removes a practice: Tab to the trigger, Enter, Tab to Remove, Enter", async () => {
      const user = userEvent.setup();
      apiMock.get
        .mockResolvedValueOnce(readOf(group))
        .mockResolvedValueOnce(readOf(null));
      apiMock.delete.mockResolvedValue({ left: true });
      draw(true);
      await findButton("Remove from this group");
      await tabTo(user, () => button("Remove from this group"));
      await user.keyboard("{Enter}");
      await tabTo(user, () => button("Remove"));
      await user.keyboard("{Enter}");
      await waitFor(() => expect(apiMock.delete).toHaveBeenCalledWith(URL_A));
      await waitFor(() => said("Removed from the group."));
    });
  });

  describe("two clicks in one tick", () => {
    it("send one request, before the disabled attribute can render", async () => {
      const sent = deferred<unknown>();
      apiMock.get.mockResolvedValue(readOf(null, proposal));
      apiMock.post.mockReturnValue(sent.promise);
      draw(true);
      const keep = await findButton("Keep separate");
      act(() => {
        fireEvent.click(keep);
        fireEvent.click(keep);
      });
      expect(apiMock.post).toHaveBeenCalledTimes(1);
      await act(async () => {
        sent.resolve({});
      });
    });
  });

  describe("the look, the accessibility and the words", () => {
    it("takes the classes of its own look", async () => {
      apiMock.get.mockResolvedValue(readOf(group));
      draw(true);
      const region = await screen.findByRole("region", {
        name: "Group of practices",
      });
      expect(Boolean(styles.strip)).toBe(true);
      expect(Boolean(styles.heading)).toBe(true);
      expect(Boolean(styles.link)).toBe(true);
      expect(region.className.includes(styles.strip)).toBe(cockpit);
      expect(region.className.includes("rounded-[10px]")).toBe(!cockpit);
      const heading = within(region).getByRole("heading");
      const link = within(region).getAllByRole("link")[0];
      expect(heading.className.includes(styles.heading)).toBe(cockpit);
      expect(link.className.includes(styles.link)).toBe(cockpit);
    });

    it("applies the wrapping class of its look and the no-shrink class of its buttons (the layout at 360 px is observed in a browser, jsdom lays nothing out)", async () => {
      apiMock.get.mockResolvedValue(readOf(group));
      draw(true);
      const region = await screen.findByRole("region", {
        name: "Group of practices",
      });
      const wraps = cockpit ? styles.strip : "[overflow-wrap:anywhere]";
      expect(region.className).toContain(wraps);
      const remove = within(region).getByRole("button", {
        name: "Remove from this group",
      });
      expect(remove.className).toContain("shrink-0");
    });

    it("names no state with the word case, in any text, label, placeholder or message", async () => {
      const user = userEvent.setup();
      const seen: string[] = [];
      const note = () => {
        seen.push(document.body.textContent ?? "");
        for (const el of document.querySelectorAll(
          "[aria-label],[placeholder],[title]",
        ))
          seen.push(
            el.getAttribute("aria-label") ?? "",
            el.getAttribute("placeholder") ?? "",
            el.getAttribute("title") ?? "",
          );
      };
      const show = async (read: unknown, ready: string) => {
        apiMock.get.mockResolvedValue(read);
        const view = draw(true);
        await screen.findByText(ready);
        return view;
      };

      let view = await show(readOf(group), "Part of: Group A");
      await user.click(button("Remove from this group"));
      note();
      apiMock.delete.mockRejectedValue(conflict("not_in_a_case"));
      await user.click(button("Remove"));
      await waitFor(() => expect(toastMock.error).toHaveBeenCalled());
      view.unmount();

      const offer = "Add to: Group A (2 practices)";
      view = await show(readOf(null, proposal), offer);
      await user.click(button("Group them"));
      note();
      apiMock.post.mockRejectedValue(conflict("case_not_available"));
      await user.click(button("Add"));
      await waitFor(() => expect(toastMock.error).toHaveBeenCalledTimes(2));
      view.unmount();

      const formOnly = { ...proposal, cases: [], candidates: [candidate(11)] };
      view = await show(readOf(null, formOnly), "Group them");
      note();
      view.unmount();

      const noCandidate = { ...proposal, candidates: [] };
      view = await show(readOf(null, noCandidate), "Keep separate");
      note();
      view.unmount();

      const declined = { ...proposal, declined: true };
      view = await show(readOf(null, declined), "Kept separate.");
      note();
      view.unmount();

      const failures = [
        conflict("already_in_a_case"),
        conflict("not_available"),
        conflict("practice_closed"),
        conflict("unknown"),
        new ApiError("x", 403),
        new ApiError("x", 404),
        new ApiError("x", 500),
      ];
      for (const failure of failures) {
        apiMock.post.mockRejectedValue(failure);
        view = await show(readOf(null, proposal), "Keep separate");
        await user.click(button("Keep separate"));
        await act(async () => {});
        view.unmount();
      }

      expect(seen.length).toBeGreaterThan(5);
      expect(everyToast().length).toBeGreaterThan(7);
      for (const text of [...seen, ...everyToast()])
        expect(text).not.toMatch(CASE_WORD);
    });
  });
});
