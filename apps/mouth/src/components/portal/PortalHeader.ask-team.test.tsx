import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import React from "react";

const pathname = vi.hoisted(() => ({ value: "/portal/visa" }));
const trackPortalHelp = vi.hoisted(() => vi.fn());

vi.mock("next/navigation", () => ({
  usePathname: () => pathname.value,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));
vi.mock("next/dynamic", () => ({ default: () => () => null }));
vi.mock("@/components/ui/ThemeToggle", () => ({ ThemeToggle: () => null }));
vi.mock("@/lib/portal-analytics", () => ({ trackPortalHelp }));
vi.mock("@/lib/portal-usage-context", () => ({
  readPortalUsageContext: () => ({ role: "client", impersonating: false }),
}));

import { PortalHeader } from "./PortalHeader";

function renderHeader(variant: "client" | "partner" = "client") {
  return render(
    <PortalHeader
      userName="Client"
      variant={variant}
      onMobileMenuToggle={() => {}}
      isMobileMenuOpen={false}
    />,
  );
}

describe("PortalHeader — Ask the team help icon", () => {
  beforeEach(() => {
    pathname.value = "/portal/visa";
    trackPortalHelp.mockClear();
  });

  it("opens Messages with the current page and sends help_ask_team_click", () => {
    renderHeader();
    const ask = screen.getByRole("link", { name: "Ask the team" });
    expect(ask).toHaveAttribute("href", "/portal/messages?about=visa");
    fireEvent.click(ask);
    expect(trackPortalHelp).toHaveBeenCalledWith(
      { event: "help_ask_team_click" },
      expect.any(Function),
    );
  });

  it("is absent on Messages and in the partner portal", () => {
    pathname.value = "/portal/messages";
    const { unmount } = renderHeader();
    expect(screen.queryByRole("link", { name: "Ask the team" })).toBeNull();
    unmount();
    pathname.value = "/portal/visa";
    renderHeader("partner");
    expect(screen.queryByRole("link", { name: "Ask the team" })).toBeNull();
  });
});
