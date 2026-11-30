import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ProofReminderBanner } from "./ProofReminderBanner";

const mocks = vi.hoisted(() => ({
  request: vi.fn(),
  credentialed: vi.fn(),
  session: { sub: "viewer", epoch: 1 } as { sub: string; epoch: number } | null,
}));
vi.mock("@/lib/api", () => ({
  api: { request: mocks.request, requestWithCredential: mocks.credentialed },
}));
vi.mock("@/lib/auth/session-identity", () => ({
  useSessionIdentity: () => mocks.session,
  acceptResponse: (
    res: { sentSub: string },
    identity: { sub: string } | null,
  ) => !!identity && res.sentSub === identity.sub,
}));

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

  describe("another member's reminder", () => {
    const member = (team_member_id: string, sentSub = "viewer") => ({
      sentSub,
      data: {
        ...reply([{ id: 11, client: "Client A", service: "KITAS" }]),
        team_member_id,
      },
    });
    const settle = () => new Promise((r) => setTimeout(r, 0));
    beforeEach(() => {
      mocks.credentialed.mockReset();
      mocks.session = { sub: "viewer", epoch: 1 };
    });

    it("reads the member route, bound to the session and to that member", async () => {
      mocks.credentialed.mockResolvedValue(member("member b"));
      render(ui("member b"));
      await screen.findByTestId("proof-reminder-banner");
      expect(mocks.credentialed).toHaveBeenCalledWith(
        "/api/hr/people/member%20b/proof-reminder",
      );
      expect(mocks.request).not.toHaveBeenCalled();
    });

    it("shows nothing for an answer naming another member", async () => {
      mocks.credentialed.mockResolvedValue(member("member c"));
      render(ui("member b"));
      await waitFor(() => expect(mocks.credentialed).toHaveBeenCalled());
      await settle();
      expect(screen.queryByTestId("proof-reminder-banner")).toBeNull();
    });

    it("shows nothing for an answer read for another session", async () => {
      mocks.credentialed.mockResolvedValue(member("member b", "someone-else"));
      render(ui("member b"));
      await waitFor(() => expect(mocks.credentialed).toHaveBeenCalled());
      await settle();
      expect(screen.queryByTestId("proof-reminder-banner")).toBeNull();
    });

    it("asks nothing without a session", async () => {
      mocks.session = null;
      render(ui("member b"));
      await settle();
      expect(mocks.credentialed).not.toHaveBeenCalled();
      expect(screen.queryByTestId("proof-reminder-banner")).toBeNull();
    });
  });
});
