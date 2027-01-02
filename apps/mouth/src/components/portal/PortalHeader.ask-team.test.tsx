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

import { PortalLanguageProvider, writeLanguageCookie } from "@/hooks/useLanguage";
import { routeTitles } from "@/types/navigation";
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

  it("localizes partner sub-routes in IT", async () => {
    try {
      pathname.value = "/portal/partner/commissions";
      writeLanguageCookie("it");
      render(
        <PortalLanguageProvider>
          <PortalHeader
            userName="Partner"
            variant="partner"
            onMobileMenuToggle={() => {}}
            isMobileMenuOpen={false}
          />
        </PortalLanguageProvider>,
      );
      expect(await screen.findAllByText("Commissioni")).not.toHaveLength(0);
    } finally {
      document.cookie = "bz_lang=; Max-Age=0; Path=/";
    }
  });

  it("prefers an exact routeTitles match over a translated parent prefix", async () => {
    routeTitles["/portal/partner/exact-sub"] = "Exact Subpage";
    try {
      pathname.value = "/portal/partner/exact-sub";
      writeLanguageCookie("it");
      render(
        <PortalLanguageProvider>
          <PortalHeader
            userName="Partner"
            variant="partner"
            onMobileMenuToggle={() => {}}
            isMobileMenuOpen={false}
          />
        </PortalLanguageProvider>,
      );
      expect(await screen.findAllByText("Exact Subpage")).not.toHaveLength(0);
    } finally {
      delete routeTitles["/portal/partner/exact-sub"];
      document.cookie = "bz_lang=; Max-Age=0; Path=/";
    }
  });
});
