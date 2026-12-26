import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Client } from "@/lib/api/crm/crm.types";
import { ClientCard } from "./ClientCard";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => ({ options: [] }),
}));

afterEach(() => vi.useRealTimers());

describe("ClientCard, the passport's last day", () => {
  // The last day is 1 Jan 2027 in Bali: from 31 Dec 16:00Z to 1 Jan 16:00Z.
  it.each([
    ["2026-12-31T15:59:00Z", /1d left/],
    ["2026-12-31T16:01:00Z", /expires today/i],
    ["2027-01-01T15:59:00Z", /expires today/i],
    ["2027-01-01T16:01:00Z", /1d ago/],
  ])("at %s it reads %s", (now, text) => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date(now) });
    render(
      <ClientCard
        client={
          {
            id: 7,
            full_name: "Client A",
            status: "active",
            passport_expiry: "2027-01-01",
          } as unknown as Client
        }
      />,
    );
    expect(screen.getAllByText(text).length).toBeGreaterThan(0);
  });
});
