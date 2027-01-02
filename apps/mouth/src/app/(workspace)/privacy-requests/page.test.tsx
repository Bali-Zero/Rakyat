import {
  focusManager,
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
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";
import { timeLeft, type PrivacyRequest } from "./_components/RequestCard";
import PrivacyRequestsPage from "./page";

const { get, patch, session } = vi.hoisted(() => ({
  get: vi.fn(),
  patch: vi.fn(),
  session: { sub: "u-1" },
}));
vi.mock("@/lib/auth/session-identity", () => ({
  useSessionIdentity: () => ({ sub: session.sub, epoch: 0 }),
}));
vi.mock("@/lib/api", () => ({ api: { get, patch } }));
vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => ({
    options: [
      { value: "dewi@example.test", label: "Dewi" },
      { value: "budi@example.test", label: "Budi" },
    ],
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
  get.mockResolvedValue({ items, more: false });
  open();
  return screen.findByRole("list", { name: "Data requests" });
};
const click = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));
const write = (value: string) =>
  fireEvent.change(screen.getByLabelText(/What you answered/), {
    target: { value },
  });
const PATH = "/api/crm/privacy-requests/DR-7K3M9QXA";

beforeEach(() => {
  session.sub = "u-1";
  get.mockReset();
  patch.mockReset().mockResolvedValue({});
});

describe("Data requests", () => {
  it("counts the time the law leaves", () => {
    const now = Date.parse("2027-01-16T00:00:00Z");
    expect(timeLeft("2027-01-19T00:00:00Z", now)).toBe("72 hours left");
    expect(timeLeft("2027-01-16T00:40:00Z", now)).toBe("40 minutes left");
    expect(timeLeft("2027-01-15T19:00:00Z", now)).toBe("5 hours late");
    expect(timeLeft("2027-01-15T23:59:40Z", now)).toBe(
      "less than a minute late",
    );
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
    expect(first).toHaveTextContent("followed by Dewi");
    expect(first).toHaveTextContent("writes in Italian");
    expect(
      within(first).getByRole("link", {
        name: "Maybe this client: Contoh Orang",
      }),
    ).toHaveAttribute("href", "/clients/101");
    expect(late).toHaveTextContent(/hours late/);
  });

  it("shows the requests after the first page too", async () => {
    get.mockReset();
    get
      .mockResolvedValueOnce({ items: [request()], more: true })
      .mockResolvedValueOnce({
        items: [request({ reference: "DR-NEXT2222" })],
        more: false,
      });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Show more" }));
    expect(await screen.findByText(/DR-NEXT2222 ·/)).toBeInTheDocument();
    expect(screen.getByText(/DR-7K3M9QXA ·/)).toBeInTheDocument();
    expect(get).toHaveBeenLastCalledWith(
      "/api/crm/privacy-requests?state=open&offset=1",
    );
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  });

  it("does not let a request close before somebody checks who is asking", async () => {
    await show(request());
    const close = screen.getByRole("button", { name: "Close as done" });
    expect(close).toBeDisabled();
    expect(close).toHaveAccessibleDescription(/Check who is asking/);
    click("I checked who is asking");
    await waitFor(() =>
      expect(patch).toHaveBeenCalledWith(PATH, { identity_confirmed: true }),
    );
  });

  it("closes, or refuses, with what was answered", async () => {
    await show(request({ identity_checked_at: hours(-1) }));
    write("Birth date corrected, told by e-mail.");
    click("Close as done");
    await waitFor(() =>
      expect(patch).toHaveBeenLastCalledWith(PATH, {
        status: "done",
        note: "Birth date corrected, told by e-mail.",
      }),
    );
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    write("Not the same person.");
    click("Refuse, with the reason above");
    await waitFor(() =>
      expect(patch).toHaveBeenLastCalledWith(PATH, {
        status: "refused",
        note: "Not the same person.",
      }),
    );
  });

  it("passes a request on only when the button is pressed, not while choosing", async () => {
    await show(request());
    fireEvent.change(screen.getByLabelText("Colleague to pass it to"), {
      target: { value: "budi@example.test" },
    });
    expect(patch).not.toHaveBeenCalled();
    click("Pass it on");
    await waitFor(() =>
      expect(patch).toHaveBeenCalledWith(PATH, {
        assigned_to: "budi@example.test",
      }),
    );
  });

  it("empties the note once saved, and sends no note without words", async () => {
    await show(request());
    write("  a  ");
    click("Save the note");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "in a few words",
    );
    expect(patch).not.toHaveBeenCalled();
    write("Called, no answer.");
    click("Save the note");
    await waitFor(() =>
      expect(screen.getByLabelText(/What you answered/)).toHaveValue(""),
    );
    expect(patch).toHaveBeenCalledExactlyOnceWith(PATH, {
      note: "Called, no answer.",
    });
  });

  it("says why a step was refused, and shows what the other colleague did", async () => {
    await show(request());
    patch.mockRejectedValue(
      new ApiError("conflict", 409, { detail: "This request is closed." }),
    );
    const asked = get.mock.calls.length;
    click("Start");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This request is closed.",
    );
    expect(get.mock.calls.length).toBeGreaterThan(asked);
  });

  it("keeps a half written answer when saving and loading both fail", async () => {
    await show(request());
    write("We keep your passport scan.");
    patch.mockRejectedValue(new ApiError("down", 500));
    click("Save the note");
    expect(await screen.findByRole("alert")).toHaveTextContent("Not saved");
    get.mockRejectedValue(new ApiError("down", 500));
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    expect(
      await screen.findByText(/Could not load the requests/),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/What you answered/)).toHaveValue(
      "We keep your passport scan.",
    );
    focusManager.setFocused(undefined);
  });

  it("asks again every time it is opened, and shows nobody the list of another", async () => {
    const client = appClient();
    get.mockResolvedValue({ items: [], more: false });
    const first = open(client);
    expect(await screen.findByText(/no open requests/)).toBeInTheDocument();
    first.unmount();
    get.mockResolvedValue({ items: [request()], more: false });
    const second = open(client);
    expect(await screen.findByText(/DR-7K3M9QXA ·/)).toBeInTheDocument();
    second.unmount();
    session.sub = "u-2";
    get.mockReturnValue(new Promise(() => {}));
    open(client);
    expect(screen.queryByText(/DR-7K3M9QXA ·/)).toBeNull();
  });

  it("offers no action on a closed request", async () => {
    await show(
      request({
        status: "done",
        closed_at: hours(-1),
        identity_checked_at: hours(-2),
      }),
    );
    click("Closed");
    await waitFor(() =>
      expect(get).toHaveBeenLastCalledWith(
        "/api/crm/privacy-requests?state=closed&offset=0",
      ),
    );
    expect(await screen.findByText(/DR-7K3M9QXA · Done/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save the note" })).toBeNull();
    expect(screen.queryByRole("combobox")).toBeNull();
  });
});
