import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Client } from "@/lib/api/crm/crm.types";
import { ClientCard } from "./ClientCard";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => ({ options: [] }),
}));

describe("ClientCard, a photo that cannot be read", () => {
  it("gives way to the initials", () => {
    render(
      <ClientCard
        client={
          {
            id: 7,
            full_name: "Client A",
            status: "active",
            has_avatar: true,
          } as unknown as Client
        }
      />,
    );
    fireEvent.error(screen.getByAltText("Client A"));
    expect(screen.queryByAltText("Client A")).not.toBeInTheDocument();
    expect(screen.getByText("CA")).toBeInTheDocument();
  });
});
