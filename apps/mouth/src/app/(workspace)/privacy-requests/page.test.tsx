import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";
import PrivacyRequestsPage, { timeLeft, type PrivacyRequest } from "./page";

const { get, patch } = vi.hoisted(() => ({ get: vi.fn(), patch: vi.fn() }));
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

const show = async (...items: PrivacyRequest[]) => {
  get.mockResolvedValue({ items, more: false });
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <PrivacyRequestsPage />
    </QueryClientProvider>,
  );
  return screen.findByRole("list", { name: "Data requests" });
};

beforeEach(() => {
  get.mockReset();
  patch.mockReset().mockResolvedValue({});
});

describe("Data requests", () => {
  it("counts the time the law leaves", () => {
    const now = Date.parse("2027-01-16T00:00:00Z");
    expect(timeLeft("2027-01-19T00:00:00Z", now)).toBe("72 hours left");
    expect(timeLeft("2027-01-16T00:40:00Z", now)).toBe("40 minutes left");
    expect(timeLeft("2027-01-15T19:00:00Z", now)).toBe("5 hours late");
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
    expect(first).toHaveTextContent("writes in it");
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
    render(
      <QueryClientProvider client={new QueryClient()}>
        <PrivacyRequestsPage />
      </QueryClientProvider>,
    );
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
    expect(
      screen.getByRole("button", { name: "Close as done" }),
    ).toBeDisabled();
    fireEvent.click(
      screen.getByRole("button", { name: "I checked who is asking" }),
    );
    await waitFor(() =>
      expect(patch).toHaveBeenCalledWith(
        "/api/crm/privacy-requests/DR-7K3M9QXA",
        {
          identity_confirmed: true,
        },
      ),
    );
  });

  it("closes with what was answered, and passes a request to a colleague", async () => {
    await show(request({ identity_checked_at: hours(-1) }));
    fireEvent.change(screen.getByLabelText(/What you answered/), {
      target: { value: "Birth date corrected, told by e-mail." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Close as done" }));
    await waitFor(() =>
      expect(patch).toHaveBeenCalledWith(
        "/api/crm/privacy-requests/DR-7K3M9QXA",
        {
          status: "done",
          note: "Birth date corrected, told by e-mail.",
        },
      ),
    );
    fireEvent.change(screen.getByLabelText(/Pass DR-7K3M9QXA/), {
      target: { value: "budi@example.test" },
    });
    await waitFor(() =>
      expect(patch).toHaveBeenLastCalledWith(
        "/api/crm/privacy-requests/DR-7K3M9QXA",
        {
          assigned_to: "budi@example.test",
        },
      ),
    );
  });

  it("says why a step was refused", async () => {
    await show(request());
    patch.mockRejectedValue(
      new ApiError("conflict", 409, { detail: "This request is closed." }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This request is closed.",
    );
  });

  it("offers no action on a closed request", async () => {
    await show(
      request({
        status: "done",
        closed_at: hours(-1),
        identity_checked_at: hours(-2),
      }),
    );
    expect(screen.queryByRole("button", { name: "Save the note" })).toBeNull();
    expect(screen.queryByRole("combobox")).toBeNull();
  });
});
