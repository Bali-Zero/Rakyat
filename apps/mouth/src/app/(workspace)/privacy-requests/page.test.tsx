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
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/components/providers/QueryProvider";
import { ApiError } from "@/lib/api/error-handler";
import { timeLeft, type PrivacyRequest } from "./_components/RequestCard";
import PrivacyRequestsPage from "./page";

const { ask, session } = vi.hoisted(() => ({
  ask: vi.fn(),
  session: { sub: "u-1" },
}));
vi.mock("@/lib/auth/session-identity", () => ({
  useSessionIdentity: () =>
    session.sub ? { sub: session.sub, epoch: 0 } : null,
}));
vi.mock("@/lib/crm/privacy-requests", () => ({
  PRIVACY_REQUESTS: ["crm", "privacy-requests"],
  askPrivacyRequests: ask,
}));
vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => ({
    options: [{ value: "dewi@example.test", label: "Dewi" }],
  }),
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
const comeBack = () => {
  act(() => focusManager.setFocused(false));
  act(() => focusManager.setFocused(true));
};

beforeEach(() => {
  session.sub = "u-1";
  ask.mockReset();
});
afterEach(() => {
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
