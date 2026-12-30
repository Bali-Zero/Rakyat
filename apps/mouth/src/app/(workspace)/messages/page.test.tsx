import {
  focusManager,
  onlineManager,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useClientMessageCount } from "@/hooks/useClientMessageCount";
import { ApiError } from "@/lib/api/error-handler";
import type { ClientMessage, ClientMessages } from "@/lib/api/crm/crm.types";
import { decide } from "./decide";
import * as layout from "./layout";
import { write as keep } from "./memory";
import ClientMessagesPage from "./page";

const NOT_READY =
  "Not sent: your mailbox is not ready. Connect it if this page asks for it, or try again in a minute.";

const { crm, toast, session } = vi.hoisted(() => ({
  session: { sub: "u-1" as string | null },
  crm: {
    getClientMessages: vi.fn(),
    getMailboxConnectUrl: vi.fn(),
    approveAndSendClientDraft: vi.fn(),
    dismissClientDraft: vi.fn(),
  },
  toast: { success: vi.fn(), error: vi.fn() },
}));

vi.mock("@/lib/api", () => ({ api: { crm } }));
vi.mock("@/lib/auth/session-identity", () => ({
  useSessionIdentity: () => session.sub && { sub: session.sub, epoch: 0 },
  readSessionIdentity: () => session.sub && { sub: session.sub, epoch: 0 },
}));
vi.mock("sonner", () => ({ toast }));

const message = (over: Partial<ClientMessage> = {}): ClientMessage => ({
  draft_id: 1,
  client_id: 101,
  practice_id: 501,
  client_name: "Anna Example",
  to: "anna@example.test",
  cc: "supervisor@example.test",
  kind: "invoice",
  facts: "invoice:INV-1:2300000",
  service: "C1 Tourism Visa",
  subject: "Invoice INV-1",
  body: "Dear Anna,\n\na friendly reminder.",
  language: "en",
  lead: "rio@example.test",
  lead_name: "Rio",
  mine: true,
  state: "ready",
  ...over,
});

const second = message({
  draft_id: 2,
  client_id: 102,
  client_name: "Ben Example",
});

function show(
  messages: ClientMessage[],
  over: Partial<ClientMessages> = {},
  menu: ReactNode = null,
) {
  let left = messages;
  const answer = () => ({
    sender: "rio@example.test",
    mailbox: "ready",
    can_connect: true,
    messages: left,
    ...over,
  });
  crm.getClientMessages.mockImplementation(async () => answer());
  const gone = (status: string) => async (_client: number, draft: number) => {
    left = left.filter((m) => m.draft_id !== draft);
    return { status };
  };
  crm.approveAndSendClientDraft.mockImplementation(gone("sent"));
  crm.dismissClientDraft.mockImplementation(gone("dismissed"));
  // As the app's own: it retries every action once unless told not to.
  const client = new QueryClient({
    defaultOptions: {
      queries: { refetchOnWindowFocus: false },
      mutations: { retry: 1, retryDelay: 0 },
    },
  });
  const page = (at: "messages" | "elsewhere" = "messages") => (
    <QueryClientProvider client={client}>
      {menu}
      {at === "messages" && <ClientMessagesPage />}
    </QueryClientProvider>
  );
  const view = render(page());
  return {
    ...view,
    go: (at: "messages" | "elsewhere") => {
      clock += 1000;
      view.rerender(page(at));
    },
    // A refresh in the background, whatever the server answers.
    askAgain: () => act(() => client.refetchQueries({ type: "active" })),
    // What a refresh in the background brings.
    refresh: (now: ClientMessage[]) => {
      left = now;
      crm.getClientMessages.mockImplementation(async () => answer());
      return act(() => client.refetchQueries({ type: "active" }));
    },
  };
}

const write = (label: "Subject" | "Message", value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

const button = (name: string | RegExp) => screen.getByRole("button", { name });

let clock = 0;

/** A click of somebody who took the time to read. */
const press = (element: HTMLElement) => {
  clock += 1000;
  fireEvent.click(element);
};

/** An answer that comes when the test says so. */
function later() {
  let settle = { yes: () => {}, no: (_error: Error) => {} };
  const answer = new Promise<{ status: string }>((yes, no) => {
    settle = { yes: () => yes({ status: "sent" }), no };
  });
  return { answer, ...settle };
}

const asksBeforeLeaving = () => {
  const event = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(event);
  return event.defaultPrevented;
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(performance, "now").mockImplementation(() => (clock += 1));
  // As a new tab: nothing kept from the test before.
  keep("nobody", 0, null);
  session.sub = "u-1";
  window.history.replaceState(null, "", "/messages");
});

const Count = () => (
  <output data-testid="count">{useClientMessageCount()}</output>
);

describe("client messages", () => {
  it("moves the number in the menu with what is on screen", async () => {
    show([message(), second], {}, <Count />);
    await screen.findByLabelText("Message");
    const count = screen.getByTestId("count");
    await waitFor(() => expect(count).toHaveTextContent("2"));
    const { answer, yes } = later();
    crm.approveAndSendClientDraft.mockReturnValue(answer);
    press(button("Send"));
    await waitFor(() => expect(count).toHaveTextContent("1"));
    crm.getClientMessages.mockReturnValue(new Promise(() => {}));
    await act(async () => yes());
    expect(count).toHaveTextContent("1");
    press(button(/Ben Example/));
    press(button("Not needed"));
    await waitFor(() => expect(count).toHaveTextContent("0"));
  });

  it("leaves the menu to its own question until there is a list", async () => {
    let answer = (_: { messages: ClientMessage[] }) => {};
    crm.getClientMessages
      .mockReturnValueOnce(new Promise((yes) => (answer = yes)))
      .mockReturnValueOnce(new Promise(() => {}));
    show([], {}, <Count />);
    await waitFor(() => expect(crm.getClientMessages).toHaveBeenCalledTimes(2));
    await act(async () => answer({ messages: [message(), second] }));
    await waitFor(() =>
      expect(screen.getByTestId("count")).toHaveTextContent("2"),
    );
  });

  it("puts the number right when a decision ends after the person left the page", async () => {
    const { go } = show([message(), second], {}, <Count />);
    await screen.findByLabelText("Message");
    const count = screen.getByTestId("count");
    const { answer, no } = later();
    crm.approveAndSendClientDraft.mockReturnValue(answer);
    press(button("Send"));
    await waitFor(() => expect(count).toHaveTextContent("1"));
    go("elsewhere");
    await act(async () =>
      no(new ApiError("409", 409, { detail: "facts_changed" })),
    );
    await waitFor(() => expect(count).toHaveTextContent("2"));
  });

  it("is rendered per request and never published as a static payload", () => {
    expect(layout.dynamic).toBe("force-dynamic");
  });

  it("opens the first message and says from whom, to whom and who is copied", async () => {
    show([message(), second]);
    expect(await screen.findByLabelText("Subject")).toHaveValue(
      "Invoice INV-1",
    );
    expect(screen.getByText("rio@example.test")).toBeInTheDocument();
    expect(screen.getByText("anna@example.test")).toBeInTheDocument();
    expect(screen.getByText("supervisor@example.test")).toBeInTheDocument();
    expect(screen.getAllByLabelText("Message")).toHaveLength(1);
    expect(
      screen.getAllByText("Invoice not paid yet · C1 Tourism Visa"),
    ).toHaveLength(2);
  });

  it("sends the corrected words by email and opens no other message", async () => {
    show([message(), second]);
    fireEvent.change(await screen.findByLabelText("Message"), {
      target: { value: "Dear Anna, my own words." },
    });
    press(button("Send"));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Sent to Anna Example."),
    );
    expect(crm.approveAndSendClientDraft).toHaveBeenCalledExactlyOnceWith(
      101,
      1,
      {
        by_email: true,
        facts: "invoice:INV-1:2300000",
        subject: "Invoice INV-1",
        body: "Dear Anna, my own words.",
      },
    );
    expect(screen.queryByText("Anna Example")).not.toBeInTheDocument();
    expect(button(/Ben Example/)).toHaveAttribute("aria-expanded", "false");
  });

  it("keeps the same message open when a new one comes before it", async () => {
    const { refresh } = show([message()]);
    await screen.findByLabelText("Message");
    write("Message", "my own words");
    await refresh([second, message()]);
    expect(await screen.findByText("Ben Example")).toBeInTheDocument();
    expect(button(/Anna Example/)).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByLabelText("Message")).toHaveValue("my own words");
    press(button("Send"));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Sent to Anna Example."),
    );
    expect(crm.approveAndSendClientDraft).toHaveBeenCalledOnce();
  });

  it.each([["Send"], ["Not needed"]])(
    "lets no second click of a double one decide (%s)",
    async (name) => {
      show([message(), second]);
      await screen.findByLabelText("Message");
      press(button(/Ben Example/));
      const click = (detail: number) =>
        act(async () => {
          fireEvent.click(button(name), { detail });
        });
      await click(1);
      clock += 900;
      await click(1);
      // Open for long, and the page moved under the hand.
      clock += 60_000;
      await click(2);
      expect(crm.approveAndSendClientDraft).not.toHaveBeenCalled();
      expect(crm.dismissClientDraft).not.toHaveBeenCalled();
      await click(1);
      expect(toast.success).toHaveBeenCalledOnce();
    },
  );

  describe("within a second of a change on the page", () => {
    const top = vi.fn(() => 100);
    const check = message({ state: "check" });
    const click = (name: string) =>
      act(async () => {
        fireEvent.click(button(name), { detail: 1 });
      });
    beforeEach(() => {
      vi.spyOn(HTMLElement.prototype, "offsetTop", "get").mockImplementation(
        top,
      );
    });
    afterEach(() => {
      top.mockReturnValue(100);
    });

    it.each([
      ["other buttons", [message()], [check], "It was sent"],
      ["a message less below", [check, second], [check], "It was sent"],
      ["no reason any more", [check], [{ ...check, kind: null }], /aside/],
    ])("no click decides: %s", async (_, before, after, name) => {
      const { refresh } = show(before);
      await screen.findByLabelText("Message");
      clock += 60_000;
      const shown = document.body.textContent;
      await refresh(after);
      await waitFor(() => expect(document.body.textContent).not.toBe(shown));
      const it = screen.getByRole("button", { name }).textContent!;
      await click(it);
      expect(crm.approveAndSendClientDraft).not.toHaveBeenCalled();
      expect(crm.dismissClientDraft).not.toHaveBeenCalled();
      clock += 1000;
      await click(it);
      expect(toast.success).toHaveBeenCalledOnce();
    });

    it("no click decides: a line above the buttons that goes", async () => {
      show([check]);
      await screen.findByLabelText("Message");
      const answer = await crm.getClientMessages.getMockImplementation()!();
      let list = (_: typeof answer) => {};
      crm.getClientMessages.mockReturnValueOnce(
        new Promise((arrive) => (list = arrive)),
      );
      crm.approveAndSendClientDraft.mockRejectedValueOnce(new Error("timeout"));
      press(button("It was sent"));
      await screen.findByText(/This message may have changed/);
      clock += 60_000;
      list(answer);
      await waitFor(() =>
        expect(screen.queryByText(/This message may have changed/)).toBeNull(),
      );
      await click("It is not there, send it");
      expect(crm.approveAndSendClientDraft).toHaveBeenCalledOnce();
      clock += 1000;
      await click("It is not there, send it");
      expect(crm.approveAndSendClientDraft).toHaveBeenCalledTimes(2);
    });

    it("no click closes the only copy of their own words", async () => {
      const { refresh } = show([message()]);
      await screen.findByLabelText("Message");
      write("Message", "my own words");
      clock += 60_000;
      await refresh([]);
      await screen.findByText(/before you sent it/);
      await click("Close");
      expect(screen.getByText(/my own words/)).toBeVisible();
      clock += 1000;
      await click("Close");
      expect(screen.queryByText(/my own words/)).toBeNull();
    });

    it("no click decides when only the place changed, and one does when nothing did", async () => {
      const { askAgain } = show([check]);
      await screen.findByLabelText("Message");
      const listArrives = async () => {
        await askAgain();
        await act(() => new Promise((done) => setTimeout(done)));
      };
      clock += 60_000;
      top.mockReturnValue(39);
      await listArrives();
      await click("It is not there, send it");
      expect(crm.approveAndSendClientDraft).not.toHaveBeenCalled();
      clock += 60_000;
      await listArrives();
      await click("It is not there, send it");
      expect(crm.approveAndSendClientDraft).toHaveBeenCalledOnce();
    });

    it.each([
      ["Use the new one", "Rp 500.000 are open"],
      ["Keep mine", "my own words"],
    ])("no click settles their own words: %s", async (name, kept) => {
      const { refresh } = show([message()]);
      await screen.findByLabelText("Message");
      write("Message", "my own words");
      clock += 60_000;
      await refresh([message({ facts: "f2", body: "Rp 500.000 are open" })]);
      await screen.findByText("You had written:", { exact: false });
      await click(name);
      expect(screen.getByText(/You had written:/)).toBeVisible();
      expect(button("Send")).toBeDisabled();
      clock += 1000;
      await click(name);
      expect(screen.queryByText(/You had written:/)).toBeNull();
      expect(screen.getByLabelText("Message")).toHaveValue(kept);
    });
  });

  it("sets a message aside without sending anything", async () => {
    show([message()]);
    press(await screen.findByRole("button", { name: "Not needed" }));
    expect(
      await screen.findByText("Nothing waits for you."),
    ).toBeInTheDocument();
    expect(crm.dismissClientDraft).toHaveBeenCalledExactlyOnceWith(101, 1);
    expect(crm.approveAndSendClientDraft).not.toHaveBeenCalled();
    expect(toast.success).toHaveBeenCalledWith("Set aside.");
  });

  it("asks for the documents before it can be sent", async () => {
    show([
      message({ kind: "documents", body: "we still need:\n\n- \n\nThank you" }),
    ]);
    const words = await screen.findByLabelText("Message");
    expect(button("Send")).toBeDisabled();
    expect(words).toHaveAccessibleDescription(
      "Write the documents you need after the dash.",
    );
    fireEvent.change(words, {
      target: { value: "we still need:\n\n- passport scan\n\nThank you" },
    });
    expect(button("Send")).toBeEnabled();
  });

  it("points to the client page when there is no address", async () => {
    show([message({ to: null })]);
    expect(
      await screen.findByRole("link", { name: "Add it on the client page" }),
    ).toHaveAttribute("href", "/clients/101");
    expect(button("Send")).toBeDisabled();
  });

  it("never offers to send twice what may already have left", async () => {
    show([message({ state: "check" })]);
    expect(await screen.findByText(/may already have left/)).toHaveTextContent(
      /An email to Anna Example .* may not be the ones below/,
    );
    expect(screen.getByText(/this is the message for today/)).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Send" }),
    ).not.toBeInTheDocument();
    press(button("It was sent"));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Noted as sent."),
    );
    // It only records: no word goes with it.
    expect(crm.approveAndSendClientDraft.mock.calls[0][2]).toEqual({
      by_email: true,
      confirm_manual_sent: true,
    });
  });

  it.each([
    ["on its way", { state: "sending" }, { state: "ready" }, "Send"],
    [
      "without a reason",
      { state: "check", kind: null },
      { state: "check" },
      "It is not there, send it",
    ],
  ] as const)(
    "asks to read the words that replace those of a message %s",
    async (_, before, after, name) => {
      const { refresh } = show([
        message({ facts: "", body: "Old", ...before }),
      ]);
      await screen.findByDisplayValue("Old");
      await refresh([message({ facts: "new", body: "New", ...after })]);
      await screen.findByDisplayValue("New");
      expect(button(name)).toBeDisabled();
      press(button("I have read it"));
      expect(button(name)).toBeEnabled();
      // From here on the facts tell again, also where the words do not.
      await refresh([message({ facts: "newer", body: "New", ...after })]);
      await waitFor(() => expect(button(name)).toBeDisabled());
    },
  );

  it("does not take for read what it showed while a message was on its way", async () => {
    const { refresh } = show([message()]);
    await screen.findByLabelText("Message");
    await refresh([sending]);
    await screen.findByText(/This message is being sent/);
    const { subject, body } = sending;
    await refresh([message({ subject, body, facts: "new" })]);
    expect(await screen.findByText(/Read it once more/)).toBeInTheDocument();
    expect(button("Send")).toBeDisabled();
  });

  it("leaves a correction alone when only the words under it are written again", async () => {
    const { refresh } = show([message()]);
    await screen.findByLabelText("Message");
    write("Message", "Mine");
    await refresh([message({ body: "Written again", client_name: "Anna E." })]);
    await screen.findByText("Anna E.");
    expect(screen.getByLabelText("Message")).toHaveValue("Mine");
    expect(button("Send")).toBeEnabled();
  });

  it.each([
    ["from the team to theirs", { mine: true }],
    ["to another lead", { lead: "sam@example.test", lead_name: "Sam" }],
  ])(
    "asks to read again a message that changed as it moved %s",
    async (_, moved) => {
      const theirs = {
        mine: false,
        lead: "amy@example.test",
        lead_name: "Amy",
      };
      const sams = message({
        ...theirs,
        draft_id: 3,
        lead: "sam@example.test",
        lead_name: "Sam",
      });
      const { refresh } = show([message(theirs), sams]);
      press(await screen.findByRole("button", { name: /^Amy/ }));
      press(button(/Anna Example/));
      expect(button("Send")).toBeEnabled();
      await refresh([
        sams,
        message({ ...theirs, ...moved, facts: "new", body: "New" }),
      ]);
      await screen.findByDisplayValue("New");
      expect(button("Send")).toBeDisabled();
      clock += 1000;
      press(button("Send"));
      expect(crm.approveAndSendClientDraft).not.toHaveBeenCalled();
      press(button("I have read it"));
      expect(button("Send")).toBeEnabled();
      // The group it went to opened for it, and folds like any other.
      if ("lead" in moved) {
        press(button(/^Sam/));
        expect(screen.queryByLabelText("Message")).toBeNull();
      }
    },
  );

  const sentAlready = new ApiError("409", 409, {
    detail: "Draft is already in status 'sent'",
  });
  const goneAlready = new ApiError("409", 409, { detail: "reason_gone" });
  it.each([
    ["it had left already", [sentAlready], true],
    ["a send before it may have left", [new Error("down"), sentAlready], true],
    ["that is not known any more", [new Error("down"), goneAlready], true],
    ["it was refused", [goneAlready], false],
  ])(
    "says whether the words may have left when their message goes: %s",
    async (_, answers, mayHave) => {
      const { refresh } = show([message()]);
      await screen.findByLabelText("Message");
      write("Message", "my own words");
      for (const [i, no] of answers.entries()) {
        await waitFor(() => expect(button("Send")).toBeEnabled());
        crm.approveAndSendClientDraft.mockRejectedValueOnce(no);
        press(button("Send"));
        await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(i + 1));
        // The server had not taken it yet when it wrote this list.
        await refresh(i + 1 < answers.length ? [message()] : [second]);
      }
      expect(await screen.findByText("Ben Example")).toBeInTheDocument();
      expect(screen.getByText(/my own words/)).toBeInTheDocument();
      expect(
        screen.queryAllByText(/Maybe it left with your words/),
      ).toHaveLength(mayHave ? 1 : 0);
      expect(screen.queryAllByText(/before you sent it/)).toHaveLength(
        mayHave ? 0 : 1,
      );
    },
  );

  it.each([
    ["Send", {}, /do not know yet whether it left/],
    ["Send", { status: "queued" }, /do not know yet whether it left/],
    ["Not needed", {}, /do not know whether it was saved/],
    ["Not needed", { status: "sent" }, /do not know whether it was saved/],
  ])(
    "takes %s for done only when the server says so (%j)",
    async (name, answer, told) => {
      show([message()]);
      await screen.findByLabelText("Message");
      write("Message", "my own words");
      crm.approveAndSendClientDraft.mockResolvedValue(answer);
      crm.dismissClientDraft.mockResolvedValue(answer);
      press(button(name));
      await waitFor(() =>
        expect(toast.error).toHaveBeenCalledExactlyOnceWith(
          expect.stringMatching(told),
        ),
      );
      expect(toast.success).not.toHaveBeenCalled();
      expect(screen.getByLabelText("Message")).toHaveValue("my own words");
    },
  );

  it("believes no list asked for before a send ended, also when the clock stands still", async () => {
    const { refresh } = show([message()]);
    await screen.findByLabelText("Message");
    const { answer, yes } = later();
    crm.approveAndSendClientDraft.mockReturnValue(answer);
    press(button("Send"));
    vi.spyOn(performance, "now").mockReturnValue(clock);
    await refresh([message()]);
    const asked = crm.getClientMessages.mock.calls.length;
    crm.getClientMessages.mockReturnValue(new Promise(() => {}));
    await act(async () => yes());
    expect(screen.queryByText("Anna Example")).toBeNull();
    expect(crm.getClientMessages).toHaveBeenCalledTimes(asked + 1);
  });

  it("sends again only when the person says it is not there", async () => {
    show([message({ state: "check" })]);
    press(
      await screen.findByRole("button", { name: "It is not there, send it" }),
    );
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Sent to Anna Example."),
    );
    expect(crm.approveAndSendClientDraft.mock.calls[0][2]).toMatchObject({
      force_retry_after_reconciliation: true,
    });
  });

  it("does not offer a second send once the reason is gone", async () => {
    show([message({ state: "check", kind: null })]);
    await screen.findByRole("button", { name: "It was sent" });
    expect(button("It is not there, set it aside")).toBeEnabled();
    // The words to look for; nobody knows here from whom and to whom they went.
    expect(screen.getByText(/may already have left/)).toHaveTextContent(
      /these are its subject and its words/,
    );
    expect(screen.queryByText("anna@example.test")).toBeNull();
    expect(screen.queryByText(/the message for today/)).toBeNull();
    expect(
      screen.queryByRole("button", { name: /send it/ }),
    ).not.toBeInTheDocument();
  });

  it.each([
    [
      409,
      "reason_gone",
      "No longer needed: the case changed after this was written.",
    ],
    [409, "mailbox_missing", NOT_READY],
    [400, "Zoho Mail is not connected for this staff account", NOT_READY],
    [
      502,
      "Failed to verify Zoho Mail connection before dispatch; draft marked send_failed",
      NOT_READY,
    ],
    [
      409,
      "Draft is already in status 'approved_sending'",
      "We do not know yet whether it left. If it needs you again, the list will say so.",
    ],
    [
      409,
      "Draft is already in status 'sent'",
      "Not sent again: this message was already being handled.",
    ],
    [
      422,
      "Client does not have a valid email address on file",
      "Not sent. Check the client's email address, the subject and the message.",
    ],
    [403, "no", "Not sent. Open the message again and retry."],
    [
      502,
      "email_delivery_uncertain_verify_sent_first",
      "We do not know yet whether it left. If it needs you again, the list will say so.",
    ],
    [
      409,
      "draft_claim_superseded_verify_zoho_sent",
      "We do not know yet whether it left. If it needs you again, the list will say so.",
    ],
  ])(
    "says plainly why it was not sent (%i %s)",
    async (status, detail, told) => {
      show([message()]);
      await screen.findByLabelText("Message");
      crm.approveAndSendClientDraft.mockRejectedValue(
        new ApiError(detail, status, { detail }),
      );
      press(button("Send"));
      await waitFor(() => expect(toast.error).toHaveBeenCalledWith(told));
      expect(crm.getClientMessages).toHaveBeenCalledTimes(2);
    },
  );

  it("says which field is empty", async () => {
    show([message()]);
    const subject = await screen.findByLabelText("Subject");
    write("Subject", " ");
    expect(subject).toHaveAccessibleDescription("Write the subject.");
    expect(button("Send")).toBeDisabled();
    write("Subject", "Invoice");
    write("Message", "");
    expect(screen.getByLabelText("Message")).toHaveAccessibleDescription(
      "Write the message.",
    );
    expect(button("Send")).toBeDisabled();
  });

  it("asks to read again a message that changed while it was open", async () => {
    const { refresh } = show([message()]);
    await screen.findByLabelText("Message");
    await refresh([message({ facts: "new", body: "Rp 500.000 are open" })]);
    expect(await screen.findByText(/Read it once more/)).toBeInTheDocument();
    expect(screen.getByLabelText("Message")).toHaveValue("Rp 500.000 are open");
    expect(button("Send")).toBeDisabled();
    press(button("I have read it"));
    press(button("Send"));
    await waitFor(() =>
      expect(crm.approveAndSendClientDraft).toHaveBeenCalled(),
    );
    expect(crm.approveAndSendClientDraft.mock.calls[0][2]).toMatchObject({
      facts: "new",
      body: "Rp 500.000 are open",
    });
  });

  it.each([
    ["Use the new one", "Rp 500.000 are open"],
    ["Keep mine", "my own words"],
  ])(
    "never loses a correction without a word when the facts change (%s)",
    async (choice, body) => {
      const { refresh } = show([message()]);
      await screen.findByLabelText("Message");
      write("Message", "my own words");
      await refresh([message({ facts: "new", body: "Rp 500.000 are open" })]);
      expect(await screen.findByText(/my own words/)).toBeInTheDocument();
      expect(button("Send")).toBeDisabled();
      press(button(choice));
      expect(screen.getByLabelText("Message")).toHaveValue(body);
      press(button("Send"));
      await waitFor(() =>
        expect(crm.approveAndSendClientDraft).toHaveBeenCalled(),
      );
      expect(crm.approveAndSendClientDraft.mock.calls[0][2]).toMatchObject({
        facts: "new",
        body,
      });
    },
  );

  it("keeps a correction while the person looks at another page, and warns before a reload", async () => {
    const { go } = show([message()]);
    await screen.findByLabelText("Message");
    expect(asksBeforeLeaving()).toBe(false);
    write("Message", "my own words");
    expect(asksBeforeLeaving()).toBe(true);
    go("elsewhere");
    expect(asksBeforeLeaving()).toBe(true);
    go("messages");
    expect(await screen.findByLabelText("Message")).toHaveValue("my own words");
  });

  it("shows nothing of one person to the next", async () => {
    const { go } = show([message()]);
    await screen.findByLabelText("Message");
    write("Message", "my own words");
    session.sub = "u-2";
    crm.getClientMessages.mockReturnValue(new Promise(() => {}));
    go("messages");
    expect(screen.queryByText("Anna Example")).not.toBeInTheDocument();
    expect(crm.getClientMessages).toHaveBeenLastCalledWith("u-2");
    session.sub = null;
    go("messages");
    expect(screen.getByText(/Sign in/)).toBeInTheDocument();
    session.sub = "u-1";
    crm.getClientMessages.mockResolvedValue({
      sender: "rio@example.test",
      mailbox: "ready",
      can_connect: true,
      messages: [message()],
    });
    go("messages");
    expect(await screen.findByLabelText("Message")).toHaveValue(message().body);
  });

  const sending = message({
    state: "sending",
    facts: "",
    subject: "As sent",
    body: "The words that leave.",
  });

  it("shows a message on its way, wherever it was sent from, with nothing to decide", async () => {
    const { refresh } = show([sending]);
    expect(
      await screen.findByText(/This message is being sent/),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Message")).toHaveValue(
      "The words that leave.",
    );
    expect(screen.getByLabelText("Message")).toHaveAttribute("readonly");
    expect(button("Sending…")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Not needed" })).toBeNull();
    // It did not leave: with the same words there is nothing to read twice.
    const { subject, body } = sending;
    await refresh([message({ subject, body })]);
    expect(await screen.findByRole("button", { name: "Send" })).toBeEnabled();
    // Who is copied is a fact too, and no word of the message says it.
    await refresh([message({ subject, body, facts: "new" })]);
    await waitFor(() => expect(button("Send")).toBeDisabled());
    await refresh([]);
    expect(
      await screen.findByText("Nothing waits for you."),
    ).toBeInTheDocument();
  });

  it("keeps a message on its way through another page, whatever the last list says", async () => {
    const { go, refresh } = show([message(), second]);
    await screen.findByLabelText("Message");
    const { answer, yes } = later();
    crm.approveAndSendClientDraft.mockReturnValue(answer);
    const send = button("Send");
    press(send);
    press(send);
    expect(await screen.findByText(/is being sent/)).toBeInTheDocument();
    // No address that may not be the one in use.
    expect(screen.queryByText("supervisor@example.test")).toBeNull();
    // Nothing of the person's is in it: the list remembers the rest.
    expect(asksBeforeLeaving()).toBe(false);
    go("elsewhere");
    go("messages");
    expect(await screen.findByText(/is being sent/)).toBeInTheDocument();
    // A list read just before the server took it still says ready.
    await refresh([message(), second]);
    expect(button("Sending…")).toBeDisabled();
    expect(crm.approveAndSendClientDraft).toHaveBeenCalledOnce();
    // The others are free meanwhile.
    press(button(/Ben Example/));
    expect(button("Send")).toBeEnabled();
    await act(async () => yes());
    expect(toast.success).toHaveBeenCalledWith("Sent to Anna Example.");
    // The person went on to Ben: it stays open.
    expect(button(/Ben Example/)).toHaveAttribute("aria-expanded", "true");
  });

  it("never tries a send twice, and offers no second one until a new list says so", async () => {
    const { refresh } = show([message(), second]);
    await screen.findByLabelText("Message");
    crm.approveAndSendClientDraft.mockRejectedValue(new Error("timeout"));
    crm.getClientMessages.mockRejectedValue(new Error("down"));
    press(button("Send"));
    await waitFor(() => expect(toast.error).toHaveBeenCalledOnce());
    expect(crm.approveAndSendClientDraft).toHaveBeenCalledOnce();
    expect(
      await screen.findByText(/could not be refreshed: it may be out of date/),
    ).toBeInTheDocument();
    expect(button("Sending…")).toBeDisabled();
    crm.approveAndSendClientDraft.mockResolvedValue({ status: "sent" });
    press(button(/Ben Example/));
    press(button("Send"));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Sent to Ben Example."),
    );
    // Another send that went well does not free Anna's.
    press(button(/Anna Example/));
    expect(
      await screen.findByRole("button", { name: "Sending…" }),
    ).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
    await refresh([message({ state: "check" })]);
    expect(
      await screen.findByText(/may already have left/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/could not be refreshed/)).toBeNull();
  });

  it("reads the list more often while something is on its way", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { refresh } = show([sending]);
      await screen.findByText(/This message is being sent/);
      await act(() => vi.advanceTimersByTimeAsync(16_000));
      expect(crm.getClientMessages).toHaveBeenCalledTimes(2);
      await refresh([message()]);
      await act(() => vi.advanceTimersByTimeAsync(60_000));
      expect(crm.getClientMessages).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it("reads the list and the number in the menu on coming back to the tab", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      show([message(), second], {}, <Count />);
      await screen.findByLabelText("Message");
      const asked = crm.getClientMessages.mock.calls.length;
      const comeBack = () =>
        act(async () => {
          focusManager.setFocused(false);
          focusManager.setFocused(true);
        });
      await comeBack();
      expect(crm.getClientMessages).toHaveBeenCalledTimes(asked);
      // Nobody asks while the tab is not looked at.
      act(() => focusManager.setFocused(false));
      await act(() => vi.advanceTimersByTimeAsync(60 * 60_000));
      expect(crm.getClientMessages).toHaveBeenCalledTimes(asked);
      await comeBack();
      expect(crm.getClientMessages).toHaveBeenCalledTimes(asked + 2);
    } finally {
      focusManager.setFocused(undefined);
      vi.useRealTimers();
    }
  });

  it("keeps the number as young as a list that is read more often", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      show([sending], {}, <Count />);
      await screen.findByText(/This message is being sent/);
      await act(() => vi.advanceTimersByTimeAsync(70_000));
      const asked = crm.getClientMessages.mock.calls.length;
      await act(async () => {
        focusManager.setFocused(false);
        focusManager.setFocused(true);
      });
      expect(crm.getClientMessages).toHaveBeenCalledTimes(asked);
    } finally {
      focusManager.setFocused(undefined);
      vi.useRealTimers();
    }
  });

  it("gives the corrected words back after a send that did not go", async () => {
    const { refresh } = show([message()]);
    await screen.findByLabelText("Message");
    write("Message", "my own words");
    crm.approveAndSendClientDraft.mockRejectedValue(new Error("timeout"));
    crm.getClientMessages.mockRejectedValue(new Error("down"));
    press(button("Send"));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(await screen.findByText(/is being sent/)).toBeInTheDocument();
    // Nobody knows yet: a reload would lose the only copy.
    expect(asksBeforeLeaving()).toBe(true);
    await refresh([message({ state: "check" })]);
    expect(await screen.findByText(/may already have left/)).toBeVisible();
    expect(screen.getByLabelText("Message")).toHaveValue("my own words");
    expect(asksBeforeLeaving()).toBe(true);
    // Settled elsewhere: whether these words left was never seen here.
    await refresh([]);
    expect(
      await screen.findByText(
        /If it is not there, a colleague settled it or looks after it now, or it is no longer needed/,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/my own words/)).toBeInTheDocument();
    press(button("Close"));
    expect(asksBeforeLeaving()).toBe(false);
  });

  it("asks once, whoever asks twice before the first answer", async () => {
    const { answer, yes } = later();
    crm.approveAndSendClientDraft.mockReturnValue(answer);
    const wanted = { message: message(), decision: "send" as const };
    const words = { subject: "Subject", body: "Body" };
    const first = decide("u-1", { ...wanted, ...words });
    await decide("u-1", { ...wanted, ...words });
    yes();
    await first;
    expect(crm.approveAndSendClientDraft).toHaveBeenCalledOnce();
    expect(toast.success).toHaveBeenCalledOnce();
  });

  it("asks nobody else before a reload about words that are not theirs", async () => {
    show([message()]);
    await screen.findByLabelText("Message");
    write("Message", "my own words");
    expect(asksBeforeLeaving()).toBe(true);
    session.sub = "u-2";
    expect(asksBeforeLeaving()).toBe(false);
  });

  it("keeps a correction for the same person after the session expired", async () => {
    const { go } = show([message()]);
    await screen.findByLabelText("Message");
    write("Message", "my own words");
    session.sub = null;
    go("messages");
    expect(screen.getByText(/Sign in/)).toBeInTheDocument();
    expect(asksBeforeLeaving()).toBe(true);
    session.sub = "u-1";
    go("messages");
    expect(await screen.findByLabelText("Message")).toHaveValue("my own words");
  });

  it.each(["sent", "failed"])(
    "tells the next person nothing about a send that ends after the change (%s)",
    async (how) => {
      const { go } = show([message()]);
      await screen.findByLabelText("Message");
      const { answer, yes, no } = later();
      crm.approveAndSendClientDraft.mockReturnValue(answer);
      press(button("Send"));
      await waitFor(() =>
        expect(crm.approveAndSendClientDraft).toHaveBeenCalledOnce(),
      );
      session.sub = "u-2";
      go("messages");
      expect(await screen.findByLabelText("Message")).toBeInTheDocument();
      expect(button("Send")).toBeEnabled();
      const reads = crm.getClientMessages.mock.calls.length;
      await act(async () => (how === "sent" ? yes() : no(new Error("down"))));
      expect(toast.success).not.toHaveBeenCalled();
      expect(toast.error).not.toHaveBeenCalled();
      expect(button("Send")).toBeEnabled();
      expect(crm.getClientMessages).toHaveBeenCalledTimes(reads);
    },
  );

  it.each(["Send", "Not needed"])(
    "decides nothing with the session of somebody else (%s)",
    async (what) => {
      const { refresh } = show([message()]);
      await screen.findByLabelText("Message");
      write("Message", "my own words");
      // Another tab signed them in, and this page does not know yet.
      session.sub = "u-2";
      await act(async () => press(button(what)));
      session.sub = "u-1";
      expect(crm.approveAndSendClientDraft).not.toHaveBeenCalled();
      expect(crm.dismissClientDraft).not.toHaveBeenCalled();
      expect(toast.success).not.toHaveBeenCalled();
      expect(screen.getByLabelText("Message")).toHaveValue("my own words");
      expect(button("Send")).toBeEnabled();
      // Nothing was tried with these words.
      await refresh([]);
      expect(await screen.findByText(/before you sent it/)).toBeVisible();
    },
  );

  it("shows what the person wrote when the message leaves the list", async () => {
    const { refresh } = show([message()]);
    await screen.findByLabelText("Message");
    write("Message", "my own words");
    await refresh([]);
    expect(
      await screen.findByText(/message to Anna Example left your list/),
    ).toBeInTheDocument();
    expect(screen.getByText(/my own words/)).toBeInTheDocument();
    expect(screen.queryByText("Nothing waits for you.")).toBeNull();
    expect(asksBeforeLeaving()).toBe(true);
    press(button("Close"));
    expect(screen.getByText("Nothing waits for you.")).toBeInTheDocument();
    expect(asksBeforeLeaving()).toBe(false);
  });

  it("does not say Sending while it sets a message aside", async () => {
    show([message()]);
    await screen.findByLabelText("Message");
    crm.dismissClientDraft.mockReturnValue(new Promise(() => {}));
    press(button("Not needed"));
    // Closed, and it says why.
    expect(await screen.findByText("Saving…")).toBeInTheDocument();
    expect(button("Send")).toBeDisabled();
    expect(screen.queryByText("Sending…")).toBeNull();
  });

  it("records that a message was sent even when its words were emptied", async () => {
    show([message({ state: "check" })]);
    await screen.findByLabelText("Message");
    write("Message", "");
    press(button("It was sent"));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Noted as sent."),
    );
    expect(crm.approveAndSendClientDraft.mock.calls[0][2]).not.toHaveProperty(
      "body",
    );
  });

  it("says when the message asked for is not in the list, and opens no other", async () => {
    window.history.replaceState(null, "", "/messages?draft=77");
    show([message()]);
    // It may be a colleague's: nobody is told to dismiss it without knowing.
    expect(
      await screen.findByText(
        /is not in your list.* If you know that it is no longer needed, and the client's page still shows Dismiss/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Message")).not.toBeInTheDocument();
    press(button(/Anna Example/));
    expect(screen.queryByText(/is not in your list/)).toBeNull();
  });

  it("shows the words that are leaving, whatever a list says meanwhile", async () => {
    const { refresh } = show([message()]);
    await screen.findByLabelText("Message");
    write("Message", "my own words");
    const { answer, no } = later();
    crm.approveAndSendClientDraft.mockReturnValue(answer);
    press(button("Send"));
    await screen.findByText(/is being sent/);
    const today = message({
      state: "check",
      facts: "invoice:INV-1:500000",
      body: "Rp 500.000 are open",
    });
    await refresh([today, second]);
    // The new list is on screen.
    expect(await screen.findByText("Ben Example")).toBeInTheDocument();
    expect(screen.getByText(/is being sent/)).toBeInTheDocument();
    expect(screen.getByLabelText("Message")).toHaveValue("my own words");
    // Nor when the answer never comes, until a new list is read.
    crm.getClientMessages.mockRejectedValue(new Error("down"));
    await act(async () => no(new Error("timeout")));
    expect(await screen.findByText(/could not be refreshed/)).toBeVisible();
    expect(screen.getByLabelText("Message")).toHaveValue("my own words");
    await refresh([today]);
    expect(await screen.findByText(/may already have left/)).toBeVisible();
    expect(screen.getByLabelText("Message")).toHaveValue("Rp 500.000 are open");
  });

  it("says that it could not read the messages when there is no network", async () => {
    onlineManager.setOnline(false);
    try {
      const { go } = show([message()]);
      await screen.findByLabelText("Message");
      go("elsewhere");
      await new Promise((later) => setTimeout(later, 0));
      crm.getClientMessages.mockRejectedValue(new Error("offline"));
      go("messages");
      expect(await screen.findByText(/did not load/)).toBeInTheDocument();
    } finally {
      onlineManager.setOnline(true);
    }
  });

  it("keeps a send on screen when a list leaves it out, its answer never comes and no list follows", async () => {
    const { refresh } = show([message()]);
    await screen.findByLabelText("Message");
    const { answer, no } = later();
    crm.approveAndSendClientDraft.mockReturnValue(answer);
    press(button("Send"));
    await screen.findByText(/is being sent/);
    await refresh([]);
    crm.getClientMessages.mockRejectedValue(new Error("down"));
    clock += 1000;
    await act(async () => no(new Error("timeout")));
    expect(await screen.findByText(/could not be refreshed/)).toBeVisible();
    expect(screen.getByText(/is being sent/)).toBeInTheDocument();
    expect(screen.queryByText("Nothing waits for you.")).toBeNull();
    clock += 1000;
    await refresh([]);
    expect(
      await screen.findByText("Nothing waits for you."),
    ).toBeInTheDocument();
  });

  it("asks for the list again after a refusal, also when the last refresh had failed", async () => {
    const { askAgain } = show([message()]);
    await screen.findByLabelText("Message");
    const works = crm.getClientMessages.getMockImplementation()!;
    crm.getClientMessages.mockRejectedValue(new Error("down"));
    await askAgain();
    expect(await screen.findByText(/could not be refreshed/)).toBeVisible();
    crm.getClientMessages.mockImplementation(works);
    crm.approveAndSendClientDraft.mockRejectedValue(
      new ApiError("refused", 422, { detail: "refused" }),
    );
    press(button("Send"));
    await waitFor(() => expect(toast.error).toHaveBeenCalledOnce());
    await waitFor(() => expect(button("Send")).toBeEnabled());
    expect(screen.queryByText(/could not be refreshed/)).toBeNull();
  });

  it("keeps the list on screen when a refresh fails", async () => {
    const { askAgain } = show([message()]);
    await screen.findByLabelText("Message");
    crm.getClientMessages.mockRejectedValue(new Error("down"));
    await askAgain();
    expect(
      await screen.findByText(/could not be refreshed: it may be out of date/),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Message")).toBeInTheDocument();
  });

  it("shows the new words after a refusal for changed facts", async () => {
    show([message()]);
    fireEvent.change(await screen.findByLabelText("Message"), {
      target: { value: "Rp 2.300.000 are open" },
    });
    crm.approveAndSendClientDraft.mockRejectedValue(
      new ApiError("facts_changed", 409, { detail: "facts_changed" }),
    );
    crm.getClientMessages.mockResolvedValue({
      sender: "rio@example.test",
      mailbox: "ready",
      can_connect: true,
      messages: [
        message({ facts: "invoice:INV-1:500000", body: "Rp 500.000 are open" }),
      ],
    });
    press(button("Send"));
    await waitFor(() =>
      expect(screen.getByLabelText("Message")).toHaveValue(
        "Rp 500.000 are open",
      ),
    );
    expect(toast.error).toHaveBeenCalledWith(
      "Not sent: something changed since you opened it. Read it again before you send it.",
    );
  });

  it.each(["facts_changed", "Draft is already in status 'sent'"])(
    "keeps Send closed after a refusal until a new list arrives (%s)",
    async (detail) => {
      const { refresh } = show([message()]);
      await screen.findByLabelText("Message");
      crm.approveAndSendClientDraft.mockRejectedValue(
        new ApiError(detail, 409, { detail }),
      );
      crm.getClientMessages.mockRejectedValue(new Error("down"));
      press(button("Send"));
      expect(
        await screen.findByText(/This message may have changed/),
      ).toBeInTheDocument();
      expect(await screen.findByText(/could not be refreshed/)).toBeVisible();
      expect(button("Send")).toBeDisabled();
      expect(screen.getByLabelText("Message")).toHaveAttribute("readonly");
      await refresh([message()]);
      await waitFor(() => expect(button("Send")).toBeEnabled());
      expect(screen.queryByText(/This message may have changed/)).toBeNull();
    },
  );

  it.each([
    ["It was sent", "approveAndSendClientDraft"],
    ["It is not there, set it aside", "dismissClientDraft"],
  ] as const)(
    "does not say that nothing changed when the answer never came (%s)",
    async (name, call) => {
      show([message({ state: "check" })]);
      await screen.findByLabelText("Message");
      crm[call].mockRejectedValue(new Error("timeout"));
      press(button(name));
      await waitFor(() =>
        expect(toast.error).toHaveBeenCalledWith(
          "We do not know whether it was saved. If the message is still here, try again.",
        ),
      );
    },
  );

  it("does not go on saying Sending after an answer that nothing left", async () => {
    const { refresh } = show([message()]);
    await screen.findByLabelText("Message");
    const { answer, no } = later();
    crm.approveAndSendClientDraft.mockReturnValue(answer);
    press(button("Send"));
    await screen.findByText(/is being sent/);
    // The list, read meanwhile, says so too; the next one cannot be read.
    await refresh([sending]);
    crm.getClientMessages.mockRejectedValue(new Error("down"));
    const detail = "Zoho did not answer; draft marked send_failed";
    await act(async () => no(new ApiError(detail, 502, { detail })));
    expect(
      await screen.findByText(/This message may have changed/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/is being sent/)).toBeNull();
    expect(screen.queryByText(/Something changed/)).toBeNull();
    expect(button("Send")).toBeDisabled();
    await refresh([message()]);
    await waitFor(() => expect(button("Send")).toBeEnabled());
  });

  it("says nothing about lost words while their send is under way", async () => {
    const { refresh } = show([message()]);
    await screen.findByLabelText("Message");
    write("Message", "my own words");
    const { answer, yes } = later();
    crm.approveAndSendClientDraft.mockReturnValue(answer);
    press(button("Send"));
    await screen.findByText(/is being sent/);
    // The server is done before its answer gets here: the words stay until it comes.
    await refresh([second]);
    expect(await screen.findByText("Ben Example")).toBeInTheDocument();
    expect(screen.getByText(/is being sent/)).toBeInTheDocument();
    expect(screen.getByLabelText("Message")).toHaveValue("my own words");
    expect(screen.queryByText(/Maybe it left with your words/)).toBeNull();
    await act(async () => yes());
    expect(toast.success).toHaveBeenCalledWith("Sent to Anna Example.");
    expect(screen.queryByText(/Maybe it left with your words/)).toBeNull();
    expect(asksBeforeLeaving()).toBe(false);
  });

  it("opens the message asked for from a client's page, in the team too", async () => {
    window.history.replaceState(null, "", "/messages?draft=9");
    show([
      message(),
      message({
        draft_id: 9,
        mine: false,
        lead: "b@example.test",
        lead_name: "Budi",
        client_name: "Asked For",
      }),
    ]);
    expect(await screen.findByLabelText("Message")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Asked For/, expanded: true }),
    ).toBeInTheDocument();
    expect(window.location.search).toBe("");
  });

  it("offers the mailbox connection once, and keeps sending closed until then", async () => {
    show([message()], { mailbox: "missing" });
    expect(
      await screen.findByText(/Connect your mailbox once/),
    ).toHaveTextContent("rio@example.test");
    expect(button("Connect my mailbox")).toBeEnabled();
    expect(button("Send")).toBeDisabled();
    // A correction written now would be lost on the way to Zoho and back.
    expect(screen.getByLabelText("Message")).toHaveAttribute("readonly");
    expect(screen.getByText(/Connect your mailbox first/)).toBeInTheDocument();
    expect(button("Not needed")).toBeEnabled();
  });

  it.each([
    ["the same person", "u-1", 1],
    ["somebody else", "u-2", 0],
    ["who went to another page", "elsewhere", 0],
  ])(
    "opens Zoho only for who asked and is there (%s)",
    async (_who, then, times) => {
      const original = window.location;
      const assign = vi.fn();
      const { go } = show([message()], { mailbox: "missing" });
      await screen.findByText(/Connect your mailbox once/);
      let answer = (_: { auth_url: string }) => {};
      crm.getMailboxConnectUrl.mockReturnValue(
        new Promise((yes) => (answer = yes)),
      );
      press(button("Connect my mailbox"));
      expect(crm.getMailboxConnectUrl).toHaveBeenCalledExactlyOnceWith("u-1");
      if (then === "elsewhere") go("elsewhere");
      else session.sub = then;
      Object.defineProperty(window, "location", {
        configurable: true,
        writable: true,
        value: { assign },
      });
      try {
        await act(async () =>
          answer({ auth_url: "https://zoho.example.test" }),
        );
        expect(assign).toHaveBeenCalledTimes(times);
        // Asked about their unsaved words, they may have stayed.
        if (then !== "elsewhere")
          expect(button("Connect my mailbox")).toBeEnabled();
      } finally {
        Object.defineProperty(window, "location", {
          configurable: true,
          writable: true,
          value: original,
        });
      }
    },
  );

  it("offers no dead link while mailboxes cannot be connected", async () => {
    show([message()], { mailbox: "missing", can_connect: false });
    expect(
      await screen.findByText(/cannot be connected yet/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Connect my mailbox" }),
    ).not.toBeInTheDocument();
  });

  it.each([
    ["connected", "ready", /Your mailbox is connected/],
    [
      "other",
      "missing",
      /A different mailbox was signed in. Sign in as rio@example.test/,
    ],
    ["failed", "missing", /was not connected/],
  ] as const)(
    "reads how the connection ended (%s) and cleans the address",
    async (value, mailbox, told) => {
      window.history.replaceState(null, "", `/messages?mailbox=${value}`);
      show([message()], { mailbox });
      expect(await screen.findByText(told)).toBeInTheDocument();
      expect(window.location.search).toBe("");
    },
  );

  it("keeps the team folded under each lead for a supervisor", async () => {
    show([
      message(),
      message({
        draft_id: 3,
        client_name: "Cleo Example",
        mine: false,
        lead: "zed@example.test",
        lead_name: "Zed",
      }),
      message({
        draft_id: 4,
        client_name: "Dan Example",
        mine: false,
        lead: "amy@example.test",
        lead_name: "Amy",
      }),
    ]);
    const team = await screen.findByRole("region", { name: "Your team" });
    expect(
      within(team)
        .getAllByRole("heading", { level: 3 })
        .map((h) => h.textContent),
    ).toEqual(["Amy1 message", "Zed1 message"]);
    expect(screen.queryByText("Cleo Example")).not.toBeInTheDocument();
    press(button(/Zed/));
    expect(screen.getByText("Cleo Example")).toBeInTheDocument();
  });

  it("says so when the messages do not load", async () => {
    crm.getClientMessages.mockRejectedValue(new Error("down"));
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ClientMessagesPage />
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The messages did not load.",
    );
  });
});
