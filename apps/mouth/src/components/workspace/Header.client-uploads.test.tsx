import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Header } from "./Header";

vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard",
  useRouter: () => ({ push: vi.fn() }),
}));
vi.mock("@/hooks/useCrmNotifications", () => ({
  useCrmNotifications: () => ({
    notifications: [],
    unreadCount: 0,
    isLoading: false,
    markAsRead: vi.fn(),
    markAllAsRead: vi.fn(),
  }),
}));
vi.mock("@/components/ui/ThemeToggle", () => ({
  ThemeToggle: () => <span data-testid="zz-theme" />,
}));
vi.mock("./ClientUploadAlerts", () => ({
  ClientUploadAlerts: () => <span data-testid="zz-uploads" />,
}));
vi.mock("./TeamPortalMessageAlerts", () => ({
  TeamPortalMessageAlerts: () => <span data-testid="zz-messages" />,
}));

const header = () =>
  render(
    <Header
      userName="Zz Member"
      onMobileMenuToggle={vi.fn()}
      isMobileMenuOpen={false}
    />,
  );

describe("the workspace header", () => {
  it("mounts the client-papers pill right after the theme toggle and right before the portal-messages pill", () => {
    header();
    expect(screen.getByTestId("zz-theme").nextElementSibling).toBe(
      screen.getByTestId("zz-uploads"),
    );
    expect(screen.getByTestId("zz-uploads").nextElementSibling).toBe(
      screen.getByTestId("zz-messages"),
    );
  });
  it("shows the date only from lg, leaving the row's room to the pills", () => {
    header();
    const date = screen.getByText(
      /^[A-Z][a-z]+day, [A-Z][a-z]+ \d{1,2}, \d{4}$/,
    );
    expect(date).toHaveClass("hidden", "lg:block");
    expect(date).not.toHaveClass("sm:block");
  });
});
