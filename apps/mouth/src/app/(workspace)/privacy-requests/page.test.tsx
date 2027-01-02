import {
  focusManager,
  onlineManager,
  QueryClient,
  QueryClientProvider,
  QueryObserver,
} from "@tanstack/react-query";
import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/components/providers/QueryProvider";
import { ApiError } from "@/lib/api/error-handler";
import { timeLeft, type PrivacyRequest } from "./_components/RequestCard";
import { useSteps } from "./_components/useSteps";
import PrivacyRequestsPage from "./page";

const { ask, take, still, session, team } = vi.hoisted(() => ({
  ask: vi.fn(),
  take: vi.fn(),
  still: vi.fn(),
  session: { sub: "u-1", changed: () => {} },
  team: { options: [] as { value: string; label: string }[] },
}));
vi.mock("@/lib/auth/session-identity", () => ({
  readSessionIdentity: () => session.sub && { sub: session.sub },
  subscribeSessionChange: (changed: () => void) => {
    session.changed = changed;
  },
  useSessionIdentity: () =>
    session.sub ? { sub: session.sub, epoch: 0 } : null,
}));
vi.mock("@/lib/crm/privacy-requests", () => ({
  PRIVACY_REQUESTS: ["crm", "privacy-requests"],
  askPrivacyRequests: (sub: string, path: string, step?: { body: string }) =>
    step ? take(sub + path, JSON.parse(step.body)) : ask(sub, path),
}));
vi.mock("./_components/settle", () => ({ settle: () => still() }));
vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => team,
}));

const hours = (n: number) => new Date(Date.now() + n * 3_600_000).toISOString();
const request = (over: Partial<PrivacyRequest> = {}): PrivacyRequest => ({
  reference: "DR-7K3M9QXA",
  source: "website",
  kind: "correct",
  name: "Contoh Orang",
  email: "orang@example.test",
  phone: null,
  language: "it",
  on_behalf_of: "self",
  details: "My birth date is wrong.",
  client_id: 101,
  client_name: "Contoh Orang",
  assigned_to: "dewi@example.test",
  status: "received",
  received_at: hours(-60),
  due_at: hours(12.5),
  identity_checked_at: null,
  closed_at: null,
  events: [{ at: hours(-60), actor: "website", what: "received", note: null }],
  ...over,
});

// As the app's own: it asks nothing again by itself.
const appClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false, refetchOnMount: false, staleTime: 30_000 },
    },
  });
const open = (client = appClient()) =>
  render(
    <QueryClientProvider client={client}>
      <PrivacyRequestsPage />
    </QueryClientProvider>,
  );
const show = async (...items: PrivacyRequest[]) => {
  ask.mockResolvedValue({ items, more: false });
  open();
  return screen.findByRole("list", { name: "Data requests" });
};
const click = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));
const clickOne = (name: string, which: number) =>
  fireEvent.click(screen.getAllByRole("button", { name })[which]);
const write = (value: string) =>
  fireEvent.change(screen.getAllByLabelText(NOTE)[0], { target: { value } });
const NOTE = /\bnote\b/;
const PATH = "u-1/DR-7K3M9QXA";
const SAVED = { reference: "DR-7K3M9QXA" };
const comeBack = () => {
  act(() => focusManager.setFocused(false));
  act(() => focusManager.setFocused(true));
};

beforeEach(() => {
  session.sub = "u-1";
  team.options = [
    { value: "dewi@example.test", label: "Dewi" },
    { value: "budi@example.test", label: "Budi" },
  ];
  ask.mockReset();
  take.mockReset().mockImplementation(async (path: string) => ({
    reference: path.split("/")[1],
  }));
  still.mockReset().mockResolvedValue(undefined);
});
afterEach(() => {
  // The tab remembers one person: somebody else opens the page, and nothing is left.
  cleanup();
  session.sub = "u-0";
  ask.mockResolvedValue({ items: [], more: false });
  open();
  cleanup();
  focusManager.setFocused(undefined);
  onlineManager.setOnline(true);
  vi.useRealTimers();
});

describe("Data requests", () => {
  it("counts the time that is left", () => {
    const now = Date.parse("2027-01-16T00:00:00Z");
    expect(timeLeft("2027-01-19T00:00:00Z", now)).toBe("72 hours left");
    expect(timeLeft("2027-01-16T00:40:00Z", now)).toBe("40 minutes left");
    expect(timeLeft("2027-01-15T19:00:00Z", now)).toBe("5 hours late");
    expect(timeLeft("2027-01-15T23:59:40Z", now)).toBe(
      "less than a minute late",
    );
  });

  it("keeps counting on a page left open", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const list = await show(request({ due_at: hours(1.01) }));
    expect(list).toHaveTextContent("1 hour left");
    act(() => void vi.advanceTimersByTime(30 * 60_000));
    expect(list).toHaveTextContent(/30 minutes left/);
  });

  it("shows a request that comes in while the page is left open", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    ask.mockResolvedValue({ items: [], more: false });
    open();
    expect(await screen.findByText(/no open requests/)).toBeInTheDocument();
    ask.mockResolvedValue({ items: [request()], more: false });
    await act(() => vi.advanceTimersByTimeAsync(61_000));
    expect(screen.getByText(/DR-7K3M9QXA ·/)).toBeInTheDocument();
    expect(screen.queryByText(/no open requests/)).toBeNull();
  });

  it("does not say that there are none when it could not ask", async () => {
    ask.mockResolvedValue({ items: [], more: false });
    open(createQueryClient());
    expect(await screen.findByText(/no open requests/)).toBeInTheDocument();
    ask.mockRejectedValue(new Error("no network"));
    comeBack();
    expect(await screen.findByText(/Could not load/)).toBeInTheDocument();
    expect(screen.queryByText(/no open requests/)).toBeNull();
  });

  it("says that it could not read when there is no network", async () => {
    onlineManager.setOnline(false);
    ask.mockRejectedValue(new Error("no network"));
    open(createQueryClient());
    expect(await screen.findByText(/Could not load/)).toBeInTheDocument();
  });

  it("shows who asks, what, who follows it and by when", async () => {
    const list = await show(
      request(),
      request({ reference: "DR-LATE2222", due_at: hours(-5) }),
    );
    const [first, late] = within(list)
      .getAllByRole("listitem")
      .filter((li) => li.parentElement === list);
    expect(first).toHaveTextContent("Wants their data corrected");
    expect(first).toHaveTextContent("12 hours left");
    expect(first).toHaveTextContent(
      /answer by \d+ \w+ 20\d\d, \d\d:\d\d · followed by Dewi/,
    );
    expect(first).toHaveTextContent("writes in Italian");
    expect(first).toHaveTextContent(/already in the client file/);
    expect(
      within(first).getByRole("link", {
        name: "Maybe this client: Contoh Orang",
      }),
    ).toHaveAttribute("href", "/clients/101");
    expect(late).toHaveTextContent(/hours late/);
  });

  // The server leaves the client out also when two files share a phone.
  it("does not say that we hold nothing when no client was matched", async () => {
    const list = await show(request({ client_id: null, client_name: null }));
    expect(list).toHaveTextContent("there may be none, or more than one");
    expect(within(list).getByRole("link", { name: "Clients" })).toHaveAttribute(
      "href",
      "/clients",
    );
  });

  it("does not send to a client file that was deleted", async () => {
    const list = await show(request({ client_name: null }));
    expect(within(list).queryByRole("link", { name: /Maybe/ })).toBeNull();
    expect(list).toHaveTextContent("if you find none, ask an admin too");
  });

  it("shows for whom, the phone, the words and every step", async () => {
    const list = await show(
      request({
        on_behalf_of: "child",
        phone: "+62 800 0000",
        identity_checked_at: hours(-1),
        events: [
          { at: hours(-2), actor: "website", what: "received", note: null },
          {
            at: hours(-1),
            actor: "a@example.test",
            what: "assigned",
            note: "dewi@example.test",
          },
        ],
      }),
      request({ reference: "DR-REPR2222", on_behalf_of: "represented" }),
    );
    const [child, represented] = within(list).getAllByRole("region");
    expect(child).toHaveTextContent("asks for their child");
    expect(child).toHaveTextContent("+62 800 0000");
    expect(child).toHaveTextContent("My birth date is wrong.");
    expect(child).toHaveTextContent(/What happened \(2\).*: Dewi · a@example/);
    expect(child).not.toHaveTextContent("Check who is asking");
    expect(represented).toHaveTextContent("asks for a person they represent");
    expect(represented).toHaveTextContent("Check who is asking");
  });

  it("writes to the address, whatever is in it", async () => {
    await show(request({ email: "orang+a@example.test?bcc=x@example.test" }));
    expect(screen.getByRole("link", { name: /^orang/ })).toHaveAttribute(
      "href",
      "mailto:orang%2Ba@example.test%3Fbcc%3Dx%40example.test",
    );
  });

  it("shows the requests after the first page too", async () => {
    ask
      .mockResolvedValueOnce({ items: [request()], more: true })
      .mockResolvedValueOnce({
        items: [request({ reference: "DR-NEXT2222" })],
        more: false,
      });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Show more" }));
    expect(await screen.findByText(/DR-NEXT2222 ·/)).toBeInTheDocument();
    expect(screen.getByText(/DR-7K3M9QXA ·/)).toBeInTheDocument();
    expect(ask).toHaveBeenLastCalledWith("u-1", "?state=open&offset=1");
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  });

  it("shows the closed ones, and asks again for the open ones on the way back", async () => {
    await show(request());
    ask.mockResolvedValue({
      items: [
        request({
          reference: "DR-DONE2222",
          status: "done",
          closed_at: hours(-1),
        }),
      ],
      more: false,
    });
    click("Closed");
    expect(await screen.findByText(/DR-DONE2222 · Done/)).toBeInTheDocument();
    expect(screen.queryByText(/hours? left/)).toBeNull();
    expect(ask).toHaveBeenLastCalledWith("u-1", "?state=closed&offset=0");
    expect(screen.queryByText(/Check who is asking/)).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByRole("combobox")).toBeNull();
    ask.mockResolvedValue({ items: [], more: false });
    click("Open");
    expect(await screen.findByText(/no open requests/)).toBeInTheDocument();
  });

  it("asks to sign in when nobody is signed in, and asks the server nothing", () => {
    session.sub = "";
    open();
    expect(screen.getByRole("status")).toHaveTextContent("Sign in");
    expect(ask).not.toHaveBeenCalled();
  });

  it("says when it cannot load, and keeps what it had", async () => {
    await show(request());
    ask.mockRejectedValue(new ApiError("down", 500));
    comeBack();
    expect(
      await screen.findByText(/Could not load the requests/),
    ).toBeInTheDocument();
    expect(screen.getByText(/DR-7K3M9QXA ·/)).toBeInTheDocument();
    ask.mockResolvedValue({ items: [], more: false });
    click("Try again");
    await waitFor(() =>
      expect(screen.queryByText(/Could not load/)).toBeNull(),
    );
  });

  it("asks again every time it is opened, and shows nobody the list of another", async () => {
    const client = appClient();
    ask.mockResolvedValue({ items: [], more: false });
    const first = open(client);
    expect(await screen.findByText(/no open requests/)).toBeInTheDocument();
    first.unmount();
    ask.mockResolvedValue({ items: [request()], more: false });
    const second = open(client);
    expect(await screen.findByText(/DR-7K3M9QXA ·/)).toBeInTheDocument();
    second.unmount();
    session.sub = "u-2";
    ask.mockReturnValue(new Promise(() => {}));
    open(client);
    expect(screen.queryByText(/DR-7K3M9QXA ·/)).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("Loading requests…");
  });
});

describe("A list that changes while it is read", () => {
  it("keeps the notice and its button while it asks again after a failure", async () => {
    ask.mockRejectedValue(new ApiError("down", 500));
    open();
    const again = await screen.findByRole("button", { name: "Try again" });
    ask.mockReturnValue(new Promise(() => {}));
    fireEvent.click(again);
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(2));
    expect(screen.getByRole("button", { name: "Try again" })).toBe(again);
    expect(screen.queryByText("Loading requests…")).toBeNull();
  });

  it("shows a request once, also when a new one pushed it to the next page", async () => {
    ask.mockResolvedValueOnce({ items: [request()], more: true });
    open();
    await screen.findByRole("list", { name: "Data requests" });
    ask.mockResolvedValue({
      items: [request(), request({ reference: "DR-NEXT2222" })],
      more: false,
    });
    click("Show more");
    expect(await screen.findByText(/DR-NEXT2222 ·/)).toBeInTheDocument();
    expect(screen.getAllByText(/DR-7K3M9QXA ·/)).toHaveLength(1);
  });
});

describe("The steps of a request", () => {
  it("does not leave the words of one colleague to the next", async () => {
    const client = appClient();
    ask.mockResolvedValue({ items: [request()], more: false });
    const page = open(client);
    await screen.findByRole("list", { name: "Data requests" });
    write("We keep your passport scan.");
    session.sub = "u-2";
    page.rerender(
      <QueryClientProvider client={client}>
        <PrivacyRequestsPage />
      </QueryClientProvider>,
    );
    expect(await screen.findByLabelText(NOTE)).toHaveValue("");
  });

  it("does not close it before somebody checked who is asking", async () => {
    await show(request());
    const close = screen.getByRole("button", { name: "Close as done" });
    expect(close).toBeDisabled();
    expect(close).toHaveAccessibleDescription(/checked who is asking/);
    ask.mockResolvedValue({
      items: [request({ identity_checked_at: hours(0) })],
      more: false,
    });
    click("I checked who is asking");
    await waitFor(() =>
      expect(take).toHaveBeenCalledWith(PATH, { identity_confirmed: true }),
    );
    await waitFor(() => expect(close).toBeEnabled());
    expect(screen.queryByText(/You can close it as done once/)).toBeNull();
    await waitFor(() =>
      expect(close).toHaveAttribute("aria-disabled", "false"),
    );
    // Three letters are enough words.
    write("Yes");
    click("Close as done");
    await waitFor(() =>
      expect(take).toHaveBeenLastCalledWith(PATH, {
        status: "done",
        note: "Yes",
      }),
    );
  });

  it.each([
    ["Close as done", "done"],
    ["Refuse, with the reason above", "refused"],
  ])(
    "%s: with what was answered, and the request goes",
    async (name, status) => {
      await show(request({ identity_checked_at: hours(-1) }));
      ask.mockResolvedValue({ items: [], more: false });
      write(" Told by e-mail. ");
      click(name);
      expect(await screen.findByText(/no open requests/)).toBeInTheDocument();
      expect(take).toHaveBeenCalledExactlyOnceWith(PATH, {
        status,
        note: "Told by e-mail.",
      });
      expect(screen.queryByText(/DR-7K3M9QXA ·/)).toBeNull();
      const notice = screen.getByText(new RegExp(`DR-7K3M9QXA: Closed as`));
      expect(notice).toHaveTextContent(
        `Closed as ${status}. It is not in this list any more`,
      );
      expect(screen.queryByRole("alert")).toBeNull();
      // The button went away with the card.
      expect(notice.closest('[tabindex="-1"]')).toHaveFocus();
      click("Remove DR-7K3M9QXA from this page");
      expect(screen.queryByText(/DR-7K3M9QXA/)).toBeNull();
    },
  );

  it("passes it on when the button is pressed, not while choosing", async () => {
    await show(request());
    fireEvent.change(screen.getByLabelText("Colleague to pass it to"), {
      target: { value: "budi@example.test" },
    });
    expect(take).not.toHaveBeenCalled();
    click("Pass it on");
    await waitFor(() =>
      expect(take).toHaveBeenCalledWith(PATH, {
        assigned_to: "budi@example.test",
      }),
    );
    // For an admin the card stays, and the button has nobody to pass it to.
    expect(await screen.findByText("Passed on.")).toHaveFocus();
    const colleague = screen.getByLabelText("Colleague to pass it to");
    await waitFor(() => expect(colleague).toBeEnabled());
    // Another name is chosen: it was not passed on to them.
    fireEvent.change(colleague, { target: { value: "" } });
    fireEvent.change(colleague, { target: { value: "budi@example.test" } });
    expect(screen.queryByText("Passed on.")).toBeNull();
  });

  it("passes the note on with the request, and says so before and after", async () => {
    await show(request());
    write(" Only the phone is wrong, I called. ");
    fireEvent.change(screen.getByLabelText("Colleague to pass it to"), {
      target: { value: "budi@example.test" },
    });
    ask.mockResolvedValue({ items: [], more: false });
    expect(screen.getByLabelText(/goes along when you pass/)).toBeVisible();
    click("Pass it on");
    const notice = await screen.findByText(/DR-7K3M9QXA: Passed on, with/);
    expect(take).toHaveBeenCalledExactlyOnceWith(PATH, {
      assigned_to: "budi@example.test",
      note: "Only the phone is wrong, I called.",
    });
    expect(notice.closest('[tabindex="-1"]')).toHaveFocus();
    expect(screen.queryByText(/not saved/)).toBeNull();
  });

  it("does not pass it to who has it already, when somebody else was quicker", async () => {
    await show(request());
    fireEvent.change(screen.getByLabelText("Colleague to pass it to"), {
      target: { value: "budi@example.test" },
    });
    expect(screen.getByRole("button", { name: "Pass it on" })).toBeEnabled();
    ask.mockResolvedValue({
      items: [request({ assigned_to: "budi@example.test" })],
      more: false,
    });
    comeBack();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Pass it on" })).toBeDisabled(),
    );
    expect(screen.getByLabelText("Colleague to pass it to")).toHaveValue("");
  });

  it("chooses nobody again when the request changed hands twice", async () => {
    await show(request());
    const choice = screen.getByLabelText("Colleague to pass it to");
    fireEvent.change(choice, { target: { value: "budi@example.test" } });
    for (const holder of ["budi@example.test", "dewi@example.test"]) {
      ask.mockResolvedValue({
        items: [request({ assigned_to: holder })],
        more: false,
      });
      comeBack();
      // Whoever holds it is not in the list of who can get it.
      await waitFor(() =>
        expect(
          [...choice.querySelectorAll("option")].map(({ value }) => value),
        ).not.toContain(holder),
      );
    }
    expect(choice).toHaveValue("");
    expect(screen.getByRole("button", { name: "Pass it on" })).toBeDisabled();
  });

  it("passes on to nobody when the one chosen has left the list", async () => {
    await show(request());
    const choice = screen.getByLabelText("Colleague to pass it to");
    fireEvent.change(choice, { target: { value: "budi@example.test" } });
    team.options = team.options.slice(0, 1);
    write("Called.");
    expect(choice).toHaveValue("");
    expect(screen.getByRole("button", { name: "Pass it on" })).toBeDisabled();
  });

  it("passes on without a note too short to keep, and says it was not saved", async () => {
    await show(request());
    write("ok");
    fireEvent.change(screen.getByLabelText("Colleague to pass it to"), {
      target: { value: "budi@example.test" },
    });
    ask.mockResolvedValue({ items: [], more: false });
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    click("Pass it on");
    // The page does not jump to the line that says how it went.
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });
    focus.mockRestore();
    expect(
      await screen.findByText(/These words were not saved: ok/),
    ).toBeInTheDocument();
    expect(take).toHaveBeenCalledExactlyOnceWith(PATH, {
      assigned_to: "budi@example.test",
    });
  });

  it("closes no request by a second press when the page has moved", async () => {
    await show(request());
    write("Called, no answer.");
    let settled = (_: unknown) => {};
    still.mockReturnValue(new Promise((resolve) => (settled = resolve)));
    ask.mockResolvedValue({
      items: [request({ identity_checked_at: hours(0) })],
      more: false,
    });
    click("I checked who is asking");
    await waitFor(() => expect(still).toHaveBeenCalledOnce());
    for (const name of [
      "Close as done",
      "Refuse, with the reason above",
      "Pass it on",
    ]) {
      const button = screen.getByRole("button", { name });
      expect(button).toHaveAttribute("aria-disabled", "true");
      fireEvent.click(button);
    }
    expect(screen.getByLabelText("Colleague to pass it to")).toBeDisabled();
    expect(take).toHaveBeenCalledOnce();
    await act(async () => settled(undefined));
    click("Close as done");
    expect(take).toHaveBeenLastCalledWith(PATH, {
      status: "done",
      note: "Called, no answer.",
    });
  });

  it("asks for the reason also right after a note was saved", async () => {
    await show(request());
    write("Called, no answer.");
    click("Save the note");
    expect(await screen.findByText("Note saved.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Refuse/ })).toHaveAttribute(
        "aria-disabled",
        "false",
      ),
    );
    click("Refuse, with the reason above");
    expect(screen.getByRole("alert")).toHaveTextContent("in a few words");
    expect(take).toHaveBeenCalledOnce();
  });

  it("sends a step once, however often it is pressed", async () => {
    await show(request());
    let done = (_: unknown) => {};
    take.mockReturnValue(new Promise((resolve) => (done = resolve)));
    write("Called, no answer.");
    const save = screen.getByRole("button", { name: "Save the note" });
    act(() => {
      save.click();
      save.click();
      screen.getByRole("button", { name: "Start" }).click();
    });
    for (const name of ["Start", "I checked who is asking", "Save the note"])
      expect(screen.getByRole("button", { name })).toHaveAttribute(
        "aria-disabled",
        "true",
      );
    expect(screen.getByText("Saving…")).toBeInTheDocument();
    await act(async () => done(SAVED));
    await waitFor(() => expect(save).toHaveAttribute("aria-disabled", "false"));
    expect(take).toHaveBeenCalledOnce();
  });

  it("is still saving when the other filter is opened and closed again", async () => {
    await show(request());
    let done = (_: unknown) => {};
    take.mockReturnValue(new Promise((resolve) => (done = resolve)));
    write("Called, no answer.");
    click("Save the note");
    ask.mockResolvedValue({ items: [], more: false });
    click("Closed");
    await screen.findByText(/no closed requests/);
    ask.mockResolvedValue({ items: [request()], more: false });
    click("Open");
    expect(await screen.findByText("Saving…")).toBeInTheDocument();
    expect(screen.getByLabelText(NOTE)).toHaveAttribute("readonly");
    click("Save the note");
    await act(async () => done(SAVED));
    expect(await screen.findByText("Note saved.")).toBeInTheDocument();
    expect(take).toHaveBeenCalledOnce();
    expect(screen.queryByText(/not saved/i)).toBeNull();
  });

  it("asks for no words while another step is on its way, and forgets how the last one went", async () => {
    await show(request());
    take.mockRejectedValueOnce(new ApiError("down", 500));
    click("Start");
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("Saving…")).toBeNull());
    take.mockReturnValue(new Promise(() => {}));
    click("Start");
    expect(screen.getByText("Saving…")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    click("Save the note");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says nothing of a request that is gone while its step is on its way", async () => {
    await show(request(), request({ reference: "DR-NEXT2222" }));
    let fail = (_: unknown) => {};
    take.mockReturnValue(new Promise((_, reject) => (fail = reject)));
    fireEvent.change(screen.getAllByLabelText(NOTE)[0], {
      target: { value: "Told by e-mail." },
    });
    fireEvent.click(
      screen.getAllByRole("button", { name: "Save the note" })[0],
    );
    ask.mockResolvedValue({
      items: [request({ reference: "DR-NEXT2222" })],
      more: false,
    });
    comeBack();
    await waitFor(() => expect(screen.queryByText(/DR-7K3M9QXA/)).toBeNull());
    expect(screen.queryByText(/were not saved/)).toBeNull();
    // By the time the answer comes, the person is writing somewhere else: they stay there.
    const other = screen.getByLabelText(NOTE);
    act(() => other.focus());
    await act(async () => fail(new ApiError("down", 500)));
    expect(
      await screen.findByText(/What you wrote: Told by e-mail/),
    ).toBeInTheDocument();
    expect(other).toHaveFocus();
  });

  it("does not ask for words when a saved note is saved again at once", async () => {
    await show(request());
    write("Called, no answer.");
    click("Save the note");
    expect(await screen.findByText("Note saved.")).toBeInTheDocument();
    click("Save the note");
    expect(screen.getByText("Note saved.")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(take).toHaveBeenCalledOnce();
  });

  it("takes no second press until the page is still, on any request", async () => {
    await show(request(), request({ reference: "DR-NEXT2222" }));
    for (const field of screen.getAllByLabelText(NOTE))
      fireEvent.change(field, { target: { value: "Called, no answer." } });
    let settled = (_: unknown) => {};
    still.mockReturnValue(new Promise((resolve) => (settled = resolve)));
    ask.mockResolvedValue({
      items: [
        request({ identity_checked_at: hours(0) }),
        request({ reference: "DR-NEXT2222" }),
      ],
      more: false,
    });
    fireEvent.click(
      screen.getAllByRole("button", { name: "I checked who is asking" })[0],
    );
    await waitFor(() => expect(still).toHaveBeenCalledOnce());
    // How it went is said at once.
    expect(screen.getByText(/you checked who is asking/)).toBeInTheDocument();
    for (const button of screen.getAllByRole("button", {
      name: /^(Start|I checked who is asking|Save the note)$/,
    })) {
      expect(button).toHaveAttribute("aria-disabled", "true");
      fireEvent.click(button);
    }
    expect(take).toHaveBeenCalledOnce();
    await act(async () => settled(undefined));
    fireEvent.click(
      screen.getAllByRole("button", { name: "Save the note" })[1],
    );
    expect(take).toHaveBeenCalledTimes(2);
    expect(take).toHaveBeenLastCalledWith("u-1/DR-NEXT2222", {
      note: "Called, no answer.",
    });
  });

  it.each([false, true])(
    "lets a colleague write again as soon as the answer is there (fails: %s)",
    async (fails) => {
      await show(request());
      still.mockReturnValue(new Promise(() => {}));
      let answer = () => {};
      take.mockReturnValue(
        new Promise((resolve, reject) => {
          answer = () =>
            fails ? reject(new Error("timeout")) : resolve(SAVED);
        }),
      );
      write("Called, no answer.");
      click("Save the note");
      const field = screen.getByLabelText(NOTE);
      expect(field).toHaveAttribute("readonly");
      await act(async () => answer());
      // Letter by letter: the first one takes away how it went, and must not lock the field again.
      for (const words of ["C", "Ca", "Called again."]) {
        expect(field).not.toHaveAttribute("readonly");
        write(words);
      }
      expect(field).toHaveValue("Called again.");
      expect(screen.queryByText("Saving…")).toBeNull();
      click("Save the note");
      expect(take).toHaveBeenCalledOnce();
    },
  );

  it("leaves the keyboard where it is when nothing can be pressed", async () => {
    await show(request());
    still.mockReturnValue(new Promise(() => {}));
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    click("Start");
    // The page does not jump to the line that says how it went.
    expect(focus).toHaveBeenCalledExactlyOnceWith({ preventScroll: true });
    focus.mockRestore();
    await screen.findByText("Started.");
    const check = screen.getByRole("button", {
      name: "I checked who is asking",
    });
    check.focus();
    fireEvent.click(check);
    expect(check).toHaveFocus();
    expect(take).toHaveBeenCalledOnce();
  });

  it("keeps words written after a step when the request is gone", async () => {
    await show(request());
    let loaded = (_: unknown) => {};
    still.mockReturnValue(new Promise(() => {}));
    click("Start");
    ask.mockReturnValue(new Promise((resolve) => (loaded = resolve)));
    await screen.findByText("Started.");
    write("Told by phone.");
    await act(async () => loaded({ items: [], more: false }));
    expect(
      await screen.findByText(/These words were not saved: Told by phone/),
    ).toBeInTheDocument();
  });

  it("keeps the words while a colleague looks in another page of Kita", async () => {
    await show(request());
    write("We keep your passport scan.");
    click("Start");
    await screen.findByText(/^Started/);
    cleanup();
    await show(request());
    expect(screen.getByLabelText(NOTE)).toHaveValue(
      "We keep your passport scan.",
    );
    expect(
      screen.getByText("Started. The words below are not saved yet."),
    ).toBeInTheDocument();
  });

  it("says how a step went to who left the page meanwhile", async () => {
    await show(request());
    let fail = (_: unknown) => {};
    take.mockReturnValue(new Promise((_, reject) => (fail = reject)));
    write("Called, no answer.");
    click("Save the note");
    cleanup();
    await show(request());
    expect(screen.getByText("Saving…")).toBeInTheDocument();
    cleanup();
    await act(async () => fail(new ApiError("down", 500)));
    await show(request());
    expect(screen.getByRole("alert")).toHaveTextContent("could not confirm");
    expect(screen.getByLabelText(NOTE)).toHaveValue("Called, no answer.");
  });

  it("asks before a reload loses the words, and only then", async () => {
    const leaves = () => {
      const event = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(event);
      return !event.defaultPrevented;
    };
    await show(request());
    expect(leaves()).toBe(true);
    write("Called, no answer.");
    expect(leaves()).toBe(false);
    click("Save the note");
    expect(await screen.findByText("Note saved.")).toBeInTheDocument();
    expect(leaves()).toBe(true);
  });

  it("keeps the page and its words when the person's address is pressed, and asks nobody signed out", async () => {
    const asked = () =>
      !window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
    await show(request());
    write("Called, no answer.");
    const address = screen.getByRole("link", { name: "orang@example.test" });
    expect(address).toHaveAttribute("target", "_blank");
    fireEvent.click(address);
    expect(asked()).toBe(true);
    // The sign-in ran out by itself: nothing said so, and the words cannot be saved any more.
    session.sub = "";
    expect(asked()).toBe(false);
  });

  it("says how the last step went, not all of them", async () => {
    await show(request(), request({ reference: "DR-NEXT2222" }));
    clickOne("Start", 0);
    await screen.findByText("Started.");
    await waitFor(() =>
      expect(
        screen.getAllByRole("button", { name: "Start" })[1],
      ).toHaveAttribute("aria-disabled", "false"),
    );
    clickOne("Start", 1);
    await waitFor(() => expect(take).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByText("Saving…")).toBeNull());
    expect(screen.getAllByText("Started.")).toHaveLength(1);
  });

  it("does not give back the buttons of a newer step when an older one is still", async () => {
    await show(request());
    let settled = (_: unknown) => {};
    still.mockReturnValueOnce(new Promise((resolve) => (settled = resolve)));
    click("Start");
    await waitFor(() => expect(still).toHaveBeenCalledOnce());
    for (const sub of ["u-2", "u-1"]) {
      cleanup();
      session.sub = sub;
      await show(request());
    }
    take.mockReturnValue(new Promise(() => {}));
    click("Start");
    await act(async () => settled(undefined));
    expect(screen.getByRole("button", { name: "Start" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
  });

  it("takes spaces for no words", async () => {
    await show(request());
    write("   ");
    click("Start");
    expect(await screen.findByText("Started.")).toBeInTheDocument();
    write("  ");
    ask.mockResolvedValue({ items: [], more: false });
    comeBack();
    expect(await screen.findByText(/no open requests/)).toBeInTheDocument();
    expect(screen.queryByText(/were not saved/)).toBeNull();
  });

  it("keeps nothing of a step whose person signed out meanwhile", async () => {
    await show(request());
    let fail = (_: unknown) => {};
    take.mockReturnValue(new Promise((_, reject) => (fail = reject)));
    write("We keep your passport scan.");
    click("Save the note");
    cleanup();
    session.sub = "";
    session.changed();
    await act(async () => fail(new Error("The session changed.")));
    session.sub = "u-1";
    await show(request());
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByLabelText(NOTE)).toHaveValue("");
    expect(screen.getByRole("button", { name: "Start" })).toHaveAttribute(
      "aria-disabled",
      "false",
    );
  });

  it("does not let an old answer empty the words of a newer step", async () => {
    await show(request());
    let old = (_: unknown) => {};
    take.mockReturnValueOnce(new Promise((resolve) => (old = resolve)));
    write("First words.");
    click("Save the note");
    // Somebody else opens the page, and the first person comes back.
    for (const sub of ["u-2", "u-1"]) {
      cleanup();
      session.sub = sub;
      await show(request());
    }
    write("Second words.");
    await act(async () => old(SAVED));
    expect(screen.getByLabelText(NOTE)).toHaveValue("Second words.");
    expect(screen.queryByText("Note saved.")).toBeNull();
    // Nor does it give back the buttons while the newer step is on its way.
    take.mockReturnValue(new Promise(() => {}));
    click("Save the note");
    expect(screen.getByText("Saving…")).toBeInTheDocument();
  });

  it("forgets the words when who wrote them signs out, on whatever page", async () => {
    for (const next of ["", "u-2"]) {
      session.sub = "u-1";
      await show(request());
      write("We keep your passport scan.");
      act(() => session.changed());
      expect(screen.getByLabelText(NOTE)).toHaveValue(
        "We keep your passport scan.",
      );
      cleanup();
      session.sub = next;
      session.changed();
      session.sub = "u-1";
      await show(request());
      expect(screen.getByLabelText(NOTE)).toHaveValue("");
      cleanup();
    }
  });

  it("tells nobody how the step of another person went, nor shows their words", async () => {
    await show(request());
    let fail = (_: unknown) => {};
    take.mockReturnValue(new Promise((_, reject) => (fail = reject)));
    write("We keep your passport scan.");
    click("Save the note");
    cleanup();
    // Not even for the moment before the page knows who it is.
    const drafts: unknown[] = [];
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={appClient()}>{children}</QueryClientProvider>
    );
    renderHook(() => drafts.push(useSteps("u-2").drafts), { wrapper });
    expect(new Set(drafts.map((all) => JSON.stringify(all)))).toEqual(
      new Set(["{}"]),
    );
    session.sub = "u-2";
    await show(request({ reference: "DR-NEXT2222" }));
    await act(async () => fail(new ApiError("down", 500)));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText(/DR-7K3M9QXA/)).toBeNull();
  });

  it("takes one notice away at a time", async () => {
    await show(request(), request({ reference: "DR-NEXT2222" }));
    for (const field of screen.getAllByLabelText(NOTE))
      fireEvent.change(field, { target: { value: "Called, no answer." } });
    ask.mockResolvedValue({ items: [], more: false });
    comeBack();
    await screen.findByRole("button", { name: /^Remove DR-NEXT2222/ });
    let settled = (_: unknown) => {};
    still.mockReturnValue(new Promise((resolve) => (settled = resolve)));
    click("Remove DR-7K3M9QXA from this page");
    expect(screen.queryByText(/DR-7K3M9QXA/)).toBeNull();
    // The next one is under the pointer now.
    click("Remove DR-NEXT2222 from this page");
    expect(screen.getByText(/were not saved: Called/)).toBeInTheDocument();
    await act(async () => settled(undefined));
    click("Remove DR-NEXT2222 from this page");
    expect(screen.queryByText(/were not saved/)).toBeNull();
  });

  it("does not wait for the number in the menu", async () => {
    const client = appClient();
    const never = new QueryObserver(client, {
      queryKey: ["crm", "privacy-requests", "u-1", "count"],
      queryFn: () => new Promise(() => {}),
    }).subscribe(() => {});
    ask.mockResolvedValue({ items: [request()], more: false });
    open(client);
    await screen.findByRole("list", { name: "Data requests" });
    click("Start");
    await waitFor(() => expect(still).toHaveBeenCalledOnce());
    never();
  });

  it("does not call it saved when the answer is about something else", async () => {
    for (const answer of [{}, { reference: "DR-NEXT2222" }]) {
      await show(request());
      take.mockResolvedValue(answer);
      write("Called, no answer.");
      click("Save the note");
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "could not confirm",
      );
      expect(screen.getByLabelText(NOTE)).toHaveValue("Called, no answer.");
      cleanup();
    }
  });

  it("says how it went in the place of a request that is gone, and of that one only", async () => {
    await show(request(), request({ reference: "DR-NEXT2222" }));
    let done = (_: unknown) => {};
    take.mockReturnValue(new Promise((resolve) => (done = resolve)));
    clickOne("Start", 0);
    expect(screen.getAllByText("Saving…")).toHaveLength(1);
    const [first, second] = screen.getAllByLabelText(NOTE);
    expect(first).toHaveAttribute("readonly");
    expect(second).not.toHaveAttribute("readonly");
    ask.mockResolvedValue({
      items: [request({ reference: "DR-NEXT2222" })],
      more: false,
    });
    await act(async () => done(SAVED));
    const notice = await screen.findByText(/DR-7K3M9QXA: Started/);
    expect(notice.closest('[role="status"]')).not.toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("sends the words without the spaces around them, as many as the server takes", async () => {
    await show(request());
    expect(screen.getByLabelText(NOTE)).toHaveAttribute("maxlength", "2000");
    write("  Called, no answer.  ");
    click("Save the note");
    expect(take).toHaveBeenCalledExactlyOnceWith(PATH, {
      note: "Called, no answer.",
    });
    expect((await screen.findByText("Note saved.")).role).toBe("status");
  });

  it("calls the page still after a second", async () => {
    vi.useFakeTimers();
    const { settle } = await vi.importActual<
      typeof import("./_components/settle")
    >("./_components/settle");
    const done = vi.fn();
    void settle().then(done);
    await vi.advanceTimersByTimeAsync(999);
    expect(done).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(done).toHaveBeenCalledOnce();
  });

  it("keeps what was written on the page until it is still", async () => {
    await show(request());
    let settled = (_: unknown) => {};
    still.mockReturnValue(new Promise((resolve) => (settled = resolve)));
    take.mockRejectedValue(new ApiError("Not found", 404));
    ask.mockResolvedValue({ items: [], more: false });
    write("Called, no answer.");
    click("Save the note");
    expect(await screen.findByText(/What you wrote/)).toBeInTheDocument();
    click("Remove DR-7K3M9QXA from this page");
    expect(screen.getByText(/What you wrote/)).toBeInTheDocument();
    await act(async () => settled(undefined));
    click("Remove DR-7K3M9QXA from this page");
    expect(screen.queryByText(/What you wrote/)).toBeNull();
  });

  it("does not bring back the request as it was before the step", async () => {
    await show(request());
    let done = (_: unknown) => {};
    take.mockReturnValue(new Promise((resolve) => (done = resolve)));
    click("Start");
    ask.mockResolvedValue({ items: [], more: false });
    click("Closed");
    await screen.findByText(/no closed requests/);
    ask.mockResolvedValue({
      items: [request({ status: "in_progress" })],
      more: false,
    });
    // The list is asked before the step is saved, and its answer comes after.
    let before = (_: unknown) => {};
    ask.mockReturnValueOnce(new Promise((resolve) => (before = resolve)));
    click("Open");
    await act(async () => done(SAVED));
    await act(async () => before({ items: [request()], more: false }));
    expect(await screen.findByText("Started.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start" })).toBeNull();
  });

  it("reads no further page while a step is being saved", async () => {
    ask.mockResolvedValue({ items: [request()], more: true });
    open();
    await screen.findByRole("list", { name: "Data requests" });
    let loaded = (_: unknown) => {};
    ask.mockReturnValue(new Promise((resolve) => (loaded = resolve)));
    click("Start");
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(2));
    expect(screen.getByRole("button", { name: "Show more" })).toBeDisabled();
    await act(async () =>
      loaded({ items: [request({ status: "in_progress" })], more: true }),
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Show more" })).toBeEnabled(),
    );
    expect(screen.queryByRole("button", { name: "Start" })).toBeNull();
  });

  it("reads the number in the menu again after a step", async () => {
    const client = appClient();
    const count = ["crm", "privacy-requests", "u-1", "count"];
    client.setQueryData(count, { open: 1, late: 0 });
    ask.mockResolvedValue({ items: [request()], more: false });
    open(client);
    await screen.findByRole("list", { name: "Data requests" });
    expect(client.getQueryState(count)?.isInvalidated).toBe(false);
    click("Start");
    await screen.findByText("Started.");
    expect(client.getQueryState(count)?.isInvalidated).toBe(true);
  });

  it("gives the buttons back only with the request as it is now", async () => {
    await show(request());
    let loaded = (_: unknown) => {};
    ask.mockReturnValue(new Promise((resolve) => (loaded = resolve)));
    click("I checked who is asking");
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(2));
    expect(screen.getByText("Saved: you checked who is asking.")).toHaveFocus();
    expect(screen.getByRole("button", { name: "Start" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    await act(async () =>
      loaded({
        items: [request({ identity_checked_at: hours(0) })],
        more: false,
      }),
    );
    const save = screen.getByRole("button", { name: "Save the note" });
    await waitFor(() => expect(save).toHaveAttribute("aria-disabled", "false"));
    expect(
      screen.queryByRole("button", { name: "I checked who is asking" }),
    ).toBeNull();
    expect(screen.getByText("Saved: you checked who is asking.")).toHaveFocus();
  });

  it("empties the note once saved, and lets nobody type meanwhile", async () => {
    await show(request());
    let done = (_: unknown) => {};
    take.mockReturnValue(new Promise((resolve) => (done = resolve)));
    write("Called, no answer.");
    click("Save the note");
    const field = screen.getByLabelText(NOTE);
    await waitFor(() => expect(field).toHaveAttribute("readonly"));
    await act(async () => done(SAVED));
    await waitFor(() => expect(field).toHaveValue(""));
    expect(field).not.toHaveAttribute("readonly");
    expect(await screen.findByText("Note saved.")).toBeInTheDocument();
  });

  it("says what was saved, and that the words are not", async () => {
    await show(request());
    write("We keep your passport scan.");
    click("Start");
    expect(
      await screen.findByText("Started. The words below are not saved yet."),
    ).toBeInTheDocument();
    write("We keep your passport scan, and more.");
    expect(screen.queryByText(/Started/)).toBeNull();
  });

  it.each(["", "ok", "  a  "])(
    "sends no note without words (%j), and says why until they are written",
    async (words) => {
      await show(request());
      click("Start");
      expect(await screen.findByText("Started.")).toBeInTheDocument();
      take.mockClear();
      if (words) write(words);
      click("Save the note");
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "in a few words",
      );
      expect(screen.getByLabelText(NOTE)).toHaveAccessibleDescription(
        /in a few words/,
      );
      expect(screen.queryByText("Started.")).toBeNull();
      expect(take).not.toHaveBeenCalled();
      write("Called.");
      expect(screen.queryByRole("alert")).toBeNull();
    },
  );

  it("does not say a request was closed when it is only further down", async () => {
    await show(request());
    write("We keep your passport scan.");
    ask.mockResolvedValue({
      items: [request({ reference: "DR-NEXT2222" })],
      more: true,
    });
    comeBack();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("look further down with Show more");
    expect(alert).not.toHaveTextContent("not in this list any more");
    ask.mockResolvedValue({ items: [request()], more: false });
    click("Show more");
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(screen.getAllByLabelText(NOTE)[1]).toHaveValue(
      "We keep your passport scan.",
    );
  });

  it("keeps the words when the other filter is opened and closed again", async () => {
    await show(request());
    write("We keep your passport scan.");
    ask.mockResolvedValue({ items: [], more: false });
    click("Closed");
    expect(await screen.findByText(/no closed requests/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    ask.mockResolvedValue({ items: [request()], more: false });
    click("Open");
    expect(await screen.findByLabelText(NOTE)).toHaveValue(
      "We keep your passport scan.",
    );
  });

  it.each([
    [409, { detail: "This request is closed." }, "This request is closed."],
    [404, { detail: "Not found" }, "not yours to follow any more"],
    [408, { detail: "Timeout" }, "could not confirm that it was saved"],
    [502, undefined, "could not confirm that it was saved"],
  ])(
    "keeps the words and the reason when the request is gone (%i)",
    async (status, body, text) => {
      await show(request());
      take.mockRejectedValue(
        new ApiError(body?.detail ?? "down", status, body),
      );
      ask.mockResolvedValue({ items: [], more: false });
      write("We keep your passport scan.");
      click("Save the note");
      await screen.findByRole("button", { name: /^Remove DR-7K3M9QXA/ });
      const alert = screen.getByRole("alert");
      expect(alert).toHaveTextContent(text);
      expect(alert).toHaveTextContent("It is not in this list any more");
      expect(alert).toHaveTextContent(
        "What you wrote: We keep your passport scan.",
      );
      click("Remove DR-7K3M9QXA from this page");
      expect(screen.queryByRole("alert")).toBeNull();
    },
  );

  it("keeps half written words when a colleague closes the request", async () => {
    await show(request(), request({ reference: "DR-NEXT2222" }));
    fireEvent.change(screen.getAllByLabelText(NOTE)[0], {
      target: { value: "We keep your passport scan." },
    });
    ask.mockResolvedValue({
      items: [request({ reference: "DR-NEXT2222" })],
      more: false,
    });
    comeBack();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(
      "These words were not saved: We keep your passport scan.",
    );
    expect(screen.getByLabelText(NOTE)).toHaveValue("");
    // Who was not in that card is not moved.
    expect(document.body).toHaveFocus();
    click("Remove DR-7K3M9QXA from this page");
    expect(screen.getByRole("group", { name: "Which requests" })).toHaveFocus();
  });

  it("takes who was writing to their words when a colleague closes the request", async () => {
    await show(request());
    write("We keep your passport scan.");
    act(() => screen.getByLabelText(NOTE).focus());
    ask.mockResolvedValue({ items: [], more: false });
    comeBack();
    const words = await screen.findByText(/These words were not saved/);
    expect(words.closest('[tabindex="-1"]')).toHaveFocus();
    // Once. The request comes back and goes again while they are elsewhere: they are not moved.
    act(() => (document.activeElement as HTMLElement).blur());
    ask.mockResolvedValue({ items: [request()], more: false });
    comeBack();
    await screen.findByText(/DR-7K3M9QXA ·/);
    ask.mockResolvedValue({ items: [], more: false });
    comeBack();
    await screen.findByText(/These words were not saved/);
    expect(document.body).toHaveFocus();
  });

  it("shows the request as it is now when nobody knows if the step was saved", async () => {
    await show(request());
    take.mockRejectedValue(new TypeError("Failed to fetch"));
    ask.mockResolvedValue({
      items: [request({ status: "in_progress" })],
      more: false,
    });
    click("Start");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "could not confirm",
    );
    expect(screen.queryByRole("button", { name: "Start" })).toBeNull();
  });

  it("keeps a half written answer when saving and loading both fail", async () => {
    await show(request());
    write("We keep your passport scan.");
    take.mockRejectedValue(new ApiError("down", 500));
    ask.mockRejectedValue(new ApiError("down", 500));
    click("Save the note");
    expect(
      await screen.findByText(/Could not load the requests/),
    ).toBeInTheDocument();
    expect(screen.getByText(/could not confirm/)).toBeInTheDocument();
    const field = screen.getByLabelText(NOTE);
    expect(field).toHaveValue("We keep your passport scan.");
    await waitFor(() => expect(field).not.toHaveAttribute("readonly"));
  });
});
