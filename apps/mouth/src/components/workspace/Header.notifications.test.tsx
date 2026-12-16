import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { Header } from "./Header";

vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard",
  useRouter: () => ({ push: vi.fn() }),
}));
vi.mock("@/lib/api", () => ({
  api: { crm: { request: vi.fn(), getExpiryAlerts: vi.fn() } },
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
    mockedRequest.mockResolvedValue([] as never);
    openBell();
    expect(await screen.findByText("No notifications")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
