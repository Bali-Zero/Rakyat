import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { tokenFor } from "@/lib/auth/session-test-utils";
import { notifySessionChanged } from "@/lib/auth/session-signal";
import { Header } from "./Header";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard",
  useRouter: () => ({ push }),
}));
const sentSub = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({
  api: {
    crm: { request: vi.fn(), getExpiryAlerts: vi.fn() },
    requestWithCredential: async (path: string) => ({
      data: await mockedRequest(path),
      sentSub: sentSub(),
    }),
  },
}));
vi.mock("@/lib/logger");
vi.mock("@/components/ui/ThemeToggle", () => ({ ThemeToggle: () => null }));
vi.mock("./ClientUploadAlerts", () => ({ ClientUploadAlerts: () => null }));
vi.mock("./TeamPortalMessageAlerts", () => ({
  TeamPortalMessageAlerts: () => null,
}));

const expiry = (n: number) => ({
  client_id: 900000 + n,
  entity_type: "client",
  entity_id: n,
  entity_name: `Person ${n}`,
  document_type: "passport",
  expiry_date: "2027-01-01",
  days_until_expiry: 30,
  alert_color: "yellow",
});
const bellRow = (id: number, alertType: string, message: string) => ({
  id,
  client_id: 900100 + id,
  alert_type: alertType,
  status: "pending",
  message,
  created_at: "2026-06-01T10:00:00.000Z",
  sent_at: null,
});

const mockedExpiry = vi.mocked(api.crm.getExpiryAlerts);
const mockedRequest = vi.mocked(api.crm.request);

beforeEach(() => {
  localStorage.setItem("auth_token", tokenFor("staff"));
  sentSub.mockReturnValue("staff");
});
afterEach(() => {
  localStorage.removeItem("auth_token");
});

const openBell = () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <Header
        userName="Zz Member"
        onMobileMenuToggle={vi.fn()}
        isMobileMenuOpen={false}
      />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Notifications" }));
  return client;
};
const rows = () =>
  within(screen.getByTestId("notification-list")).getAllByRole("button");

describe("the header notification bell", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("puts the handoff and the portal upload above many expiry alerts", async () => {
    mockedExpiry.mockResolvedValue(
      Array.from({ length: 15 }, (_, i) => expiry(i + 1)) as never,
    );
    mockedRequest.mockResolvedValue([
      bellRow(1, "wa_human_handoff", "Zz wants a human"),
      bellRow(2, "portal_document_upload", "Zz uploaded a paper"),
    ] as never);
    openBell();
    await screen.findByText("Zz wants a human");
    expect(rows()[0]).toHaveTextContent("Zz wants a human");
    expect(rows()[1]).toHaveTextContent("Zz uploaded a paper");
    expect(rows()[2]).toHaveTextContent("Person 1 - passport");
  });

  it("puts unread rows before read ones, newest first in each group", async () => {
    mockedExpiry.mockResolvedValue([expiry(1)] as never);
    const row = (id: number, status: string, day: string) => ({
      ...bellRow(id, "wa_human_handoff", `Zz row ${id}`),
      status,
      created_at: `2026-06-${day}T10:00:00.000Z`,
    });
    mockedRequest.mockResolvedValue([
      row(1, "sent", "02"),
      row(2, "sent", "04"),
      row(3, "pending", "01"),
      row(4, "pending", "03"),
    ] as never);
    openBell();
    await screen.findByText("Zz row 1");
    expect(rows().map((r) => r.textContent)).toEqual([
      expect.stringContaining("Zz row 4"),
      expect.stringContaining("Zz row 3"),
      expect.stringContaining("Person 1 - passport"),
      expect.stringContaining("Zz row 2"),
      expect.stringContaining("Zz row 1"),
    ]);
  });

  it("lists as many rows as the badge counts", async () => {
    mockedExpiry.mockResolvedValue(
      Array.from({ length: 50 }, (_, i) => expiry(i + 1)) as never,
    );
    mockedRequest.mockResolvedValue(
      Array.from({ length: 20 }, (_, i) =>
        bellRow(i + 1, "portal_document_upload", `Zz paper ${i + 1}`),
      ) as never,
    );
    openBell();
    await screen.findByText("Notifications (70)");
    expect(rows()).toHaveLength(70);
  });

  it("says it could not load, not that there is nothing", async () => {
    mockedExpiry.mockRejectedValue(new Error("500"));
    mockedRequest.mockResolvedValue([] as never);
    openBell();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load notifications",
    );
    expect(screen.queryByText("No notifications")).not.toBeInTheDocument();
  });

  it("keeps the old list and says it may be out of date when a refresh fails", async () => {
    mockedExpiry.mockResolvedValue([expiry(1)] as never);
    mockedRequest.mockResolvedValue([] as never);
    const client = openBell();
    await screen.findByText("Person 1 - passport");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    mockedExpiry.mockRejectedValue(new Error("500"));
    await client.refetchQueries({ queryKey: ["crm", "notifications"] });
    expect(await screen.findByRole("alert")).toHaveTextContent("out of date");
    expect(screen.getByText("Person 1 - passport")).toBeInTheDocument();
  });

  it("shows the expiry alerts and says the client alerts did not load", async () => {
    mockedExpiry.mockResolvedValue([expiry(1)] as never);
    mockedRequest.mockRejectedValue(new Error("500"));
    openBell();
    await screen.findByText("Person 1 - passport");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Could not load client alerts",
    );
  });

  it("does not say there is nothing when only the client alerts failed", async () => {
    mockedExpiry.mockResolvedValue([] as never);
    mockedRequest.mockRejectedValue(new Error("500"));
    openBell();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load client alerts",
    );
    expect(screen.queryByText("No notifications")).not.toBeInTheDocument();
  });

  it("loads again on Retry", async () => {
    mockedExpiry.mockRejectedValueOnce(new Error("500"));
    mockedExpiry.mockResolvedValue([expiry(1)] as never);
    mockedRequest.mockResolvedValue([] as never);
    openBell();
    fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Person 1 - passport")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("says there is nothing when the fetch succeeded empty", async () => {
    mockedExpiry.mockResolvedValue([] as never);
    mockedRequest.mockImplementation(async (path) =>
      path.endsWith("whatsapp?summary=true")
        ? { pending: 0, latest_at: null }
        : [],
    );
    openBell();
    expect(await screen.findByText("No notifications")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("WhatsApp pending work", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockedExpiry.mockResolvedValue([] as never);
  });

  it("clears the summary on logout and makes no cookie-only request", async () => {
    mockedRequest.mockImplementation(async (path) =>
      path.endsWith("whatsapp?summary=true")
        ? { pending: 4, latest_at: "2026-12-15T02:00:00Z" }
        : [],
    );
    openBell();
    await screen.findByText(/4 conversations need a reply/);
    localStorage.removeItem("auth_token");
    act(() => notifySessionChanged());
    expect(
      screen.queryByText(/4 conversations need a reply/),
    ).not.toBeInTheDocument();
    expect(
      mockedRequest.mock.calls.filter(([p]) =>
        p.endsWith("whatsapp?summary=true"),
      ),
    ).toHaveLength(1);
  });

  it("hides a count returned for a different login", async () => {
    sentSub.mockReturnValue("other");
    mockedRequest.mockImplementation(async (path) =>
      path.endsWith("whatsapp?summary=true")
        ? { pending: 4, latest_at: "2026-12-15T02:00:00Z" }
        : [],
    );
    openBell();
    await screen.findByText(/WhatsApp count unavailable/);
    expect(
      screen.queryByText(/4 conversations need a reply/),
    ).not.toBeInTheDocument();
  });

  it("keeps the desk above a full list across read acknowledgements and a newly due older case", async () => {
    let pending = 1;
    const latest_at = "2026-12-15T02:00:00Z";
    mockedRequest.mockImplementation(async (path) =>
      path.endsWith("whatsapp?summary=true")
        ? { pending, latest_at }
        : Array.from({ length: 150 }, (_, i) =>
            bellRow(i + 1, "portal_document_upload", "Document"),
          ),
    );
    const client = openBell();
    const link = await screen.findByRole("button", {
      name: /1 conversation needs a reply/,
    });
    expect(screen.getByTestId("notification-list").contains(link)).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Mark all read" }));
    expect(
      screen.getByLabelText("WhatsApp follow-up pending"),
    ).toBeInTheDocument();
    pending = 2;
    await act(async () => {
      await client.refetchQueries({
        queryKey: ["crm", "notifications", "whatsapp"],
      });
    });
    fireEvent.click(
      await screen.findByRole("button", {
        name: /2 conversations need a reply/,
      }),
    );
    expect(push).toHaveBeenCalledWith("/bot");
    expect(
      screen.getByLabelText("WhatsApp follow-up pending"),
    ).toBeInTheDocument();
  });

  it.each([
    { pending: 1, latest_at: null },
    { pending: 0, latest_at: "2026-12-15T02:00:00Z" },
    { pending: -1, latest_at: null },
    { pending: 1, latest_at: "not a timestamp" },
  ])("isolates inconsistent summary data (case %s)", async (payload) => {
    mockedRequest.mockImplementation(async (path) =>
      path.endsWith("whatsapp?summary=true")
        ? payload
        : [bellRow(2, "portal_document_upload", "Visible alert")],
    );
    openBell();
    expect(
      await screen.findByText(/WhatsApp count unavailable/),
    ).toBeInTheDocument();
    expect(await screen.findByText("Visible alert")).toBeInTheDocument();
    expect(
      screen.queryByLabelText("WhatsApp follow-up pending"),
    ).not.toBeInTheDocument();
  });

  it("an unavailable WhatsApp count does not report other alerts as lost", async () => {
    mockedRequest.mockImplementation(async (path) => {
      if (path.endsWith("whatsapp?summary=true"))
        throw new Error("Unavailable");
      return [bellRow(1, "portal_document_upload", "A paper")];
    });
    openBell();
    expect(await screen.findByText("A paper")).toBeInTheDocument();
    expect(
      await screen.findByText(/WhatsApp count unavailable/),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/Could not load client alerts/),
    ).not.toBeInTheDocument();
  });

  it("a slow WhatsApp count leaves the other alerts available", async () => {
    mockedRequest.mockImplementation(async (path) =>
      path.endsWith("whatsapp?summary=true")
        ? new Promise(() => {})
        : [bellRow(1, "portal_document_upload", "Another paper")],
    );
    openBell();
    expect(await screen.findByText("Another paper")).toBeInTheDocument();
  });
});
