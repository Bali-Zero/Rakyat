import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Header } from "./Header";

vi.mock("next/link", () => ({
  default: ({
    children,
    href,
    ...props
  }: React.AnchorHTMLAttributes<HTMLAnchorElement> & {
    children: React.ReactNode;
    href: string;
  }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

const nav = vi.hoisted(() => ({ pathname: "/dashboard" as string | null }));

vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock("@/hooks/useCrmNotifications", () => ({
  useCrmNotifications: () => ({
    notifications: [],
    unreadCount: 0,
    isLoading: false,
    isError: false,
    clientAlertsFailed: false,
    refetch: vi.fn(),
    markAsRead: vi.fn(),
    markAllAsRead: vi.fn(),
  }),
}));

vi.mock("./TeamPortalMessageAlerts", () => ({
  TeamPortalMessageAlerts: () => null,
}));

vi.mock("./ClientUploadAlerts", () => ({
  ClientUploadAlerts: () => null,
}));

vi.mock("@/components/ui/ThemeToggle", () => ({
  ThemeToggle: () => null,
}));

function guideLinkFor(pathname: string | null): HTMLElement {
  nav.pathname = pathname;
  render(
    <Header
      userName="Contoh"
      onMobileMenuToggle={() => {}}
      isMobileMenuOpen={false}
    />,
  );
  return screen.getByLabelText("Panduan — bantuan untuk halaman ini");
}

describe("Header contextual guide help", () => {
  it.each([
    ["/accounting", "/panduan/keuangan"],
    ["/review", "/panduan/operasional"],
    ["/messages", "/panduan/operasional"],
    ["/omnichannel", "/panduan/operasional"],
    ["/clients", "/panduan/konsultan"],
    ["/clients/123", "/panduan/konsultan"],
    ["/process/new", "/panduan/konsultan"],
    ["/second-home", "/panduan/konsultan"],
    ["/partners", "/panduan/konsultan"],
    ["/obligations/register", "/panduan/pajak"],
    ["/lkpm/5", "/panduan/pajak"],
    ["/hr/leave", "/panduan/hr"],
    ["/intelligence/news-room", "/panduan/marketing"],
    ["/dashboard", "/panduan"],
    ["/panduan/konsultan", "/panduan"],
    ["/settings", "/panduan"],
  ])("on %s the help opens %s", (pathname, expected) => {
    expect(guideLinkFor(pathname)).toHaveAttribute("href", expected);
  });

  it("falls back to the index without a pathname", () => {
    expect(guideLinkFor(null)).toHaveAttribute("href", "/panduan");
  });
});
