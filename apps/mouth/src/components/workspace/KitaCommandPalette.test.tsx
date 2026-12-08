import { render, screen } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { KitaCommandPalette } from "./KitaCommandPalette";

const profile = vi.hoisted(() => ({ current: null as { email?: string; role?: string } | null }));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/i18n", () => ({ useTranslation: () => ({ t: (k: string) => k }) }));
vi.mock("@/lib/api", () => ({ api: { getUserProfile: () => profile.current } }));
vi.mock("@balizero/core", () => ({
  CommandPalette: ({ actions }: { actions: { id: string; label: string }[] }) => (
    <ul>
      {actions.map((a) => (
        <li key={a.id}>{a.label}</li>
      ))}
    </ul>
  ),
}));

describe("KitaCommandPalette accounting action", () => {
  beforeEach(() => {
    profile.current = { email: "someone@example.com", role: "admin" };
  });

  it("is labelled Accounting for an accounting admin and never says Weekly Cashout", () => {
    render(<KitaCommandPalette />);
    expect(screen.getByText("Accounting")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("Weekly Cashout");
  });

  it("is absent for a non-admin", () => {
    profile.current = { email: "someone@example.com", role: "staff" };
    render(<KitaCommandPalette />);
    expect(screen.queryByText("Accounting")).toBeNull();
  });
});
