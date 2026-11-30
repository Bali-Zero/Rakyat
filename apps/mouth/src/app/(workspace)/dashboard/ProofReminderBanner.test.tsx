import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ProofReminderBanner } from "./ProofReminderBanner";

const mocks = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("@/lib/api", () => ({ api: { request: mocks.request } }));

function ui(memberId?: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return (
    <QueryClientProvider client={client}>
      <ProofReminderBanner identity="tm-a@example.test" memberId={memberId} />
    </QueryClientProvider>
  );
}

const reply = (
  practices: { id: number; client: string; service: string }[],
) => ({
  bonus_month: "2026-11-01",
  proofs_until: "2026-12-05",
  practices,
});

describe("ProofReminderBanner", () => {
  beforeEach(() => {
    mocks.request.mockReset();
  });

  it("shows count, dates and one link per practice (plural)", async () => {
    mocks.request.mockResolvedValue(
      reply([
        { id: 11, client: "Client A", service: "KITAS" },
        { id: 12, client: "Client B", service: "PT PMA" },
      ]),
    );
    render(ui());
    const banner = await screen.findByTestId("proof-reminder-banner");
    expect(banner.textContent).toContain(
      "2 practices have no proof yet. Upload the proof by 5 Dec 2026 to count for November 2026.",
    );
    expect(
      screen.getByRole("link", { name: "Client A · KITAS" }),
    ).toHaveAttribute("href", "/process/11");
    expect(
      screen.getByRole("link", { name: "Client B · PT PMA" }),
    ).toHaveAttribute("href", "/process/12");
    expect(mocks.request).toHaveBeenCalledWith("/api/hr/me/proof-reminder");
  });

  it("uses the singular for one practice and follows the dates sent", async () => {
    mocks.request.mockResolvedValue({
      bonus_month: "2027-02-01",
      proofs_until: "2027-03-05",
      practices: [{ id: 7, client: "Client C", service: "Visa" }],
    });
    render(ui());
    const banner = await screen.findByTestId("proof-reminder-banner");
    expect(banner.textContent).toContain(
      "1 practice has no proof yet. Upload the proof by 5 Mar 2027 to count for February 2027.",
    );
  });

  it("is hidden inside the window when the person has no practice left", async () => {
    // The shape the backend sends from the 30th to the 5th to someone with nothing open: real dates, empty list.
    mocks.request.mockResolvedValue({
      bonus_month: "2026-11-01",
      proofs_until: "2026-12-05",
      practices: [],
    });
    render(ui());
    await waitFor(() => expect(mocks.request).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByTestId("proof-reminder-banner")).toBeNull();
  });

  it("is hidden outside the window", async () => {
    mocks.request.mockResolvedValue({
      bonus_month: null,
      proofs_until: null,
      practices: [],
    });
    render(ui());
    await waitFor(() => expect(mocks.request).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByTestId("proof-reminder-banner")).toBeNull();
  });

  it("is hidden when the call fails", async () => {
    mocks.request.mockImplementation(async () => {
      throw new Error("boom");
    });
    render(ui());
    await waitFor(() => expect(mocks.request).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByTestId("proof-reminder-banner")).toBeNull();
  });

  it("reads another member's reminder from the member route", async () => {
    mocks.request.mockResolvedValue(
      reply([{ id: 11, client: "Client A", service: "KITAS" }]),
    );
    render(ui("member b"));
    await screen.findByTestId("proof-reminder-banner");
    expect(mocks.request).toHaveBeenCalledWith(
      "/api/hr/people/member%20b/proof-reminder",
    );
  });
});
