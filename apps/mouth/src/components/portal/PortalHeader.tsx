"use client";

/**
 * PortalHeader Component
 *
 * Header dedicato per il client portal con notifiche integrate
 */

import React from "react";
import dynamic from "next/dynamic";
import { usePathname } from "next/navigation";
import { Menu, X, ChevronLeft, CircleHelp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { routeTitles } from "@/types/navigation";
import { cn } from "@/lib/utils";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { usePortalDateFormat } from "@/lib/format/usePortalDateFormat";
import { askTeamHref } from "@/lib/portal/ask-team-context";
import { trackPortalHelp } from "@/lib/portal-analytics";
import { readPortalUsageContext } from "@/lib/portal-usage-context";
import { usePortalCopy, type PortalCopy } from "@/lib/portal/i18n";
import { PortalLanguageSwitcher } from "./PortalLanguageSwitcher";

const ROUTE_KEY_BY_PATH: Record<string, keyof PortalCopy["header"]["routes"]> =
  {
    "/portal": "dashboard",
    "/portal/process": "process",
    "/portal/vault": "vault",
    "/portal/messages": "messages",
    "/portal/chat": "messages",
    "/portal/companies": "companies",
    "/portal/company": "companies",
    "/portal/family": "family",
    "/portal/matters": "matters",
    "/portal/partner": "partner",
    "/portal/partner/dashboard": "dashboard",
    "/portal/partner/referrals": "referrals",
    "/portal/partner/commissions": "commissions",
    "/portal/partner/profile": "profile",
    "/portal/visa": "visa",
    "/portal/taxes": "taxes",
    "/portal/profile": "profile",
    "/portal/settings": "settings",
    "/portal/lkpm": "lkpm",
    "/portal/billing": "billing",
  };

// Lazy: notifications + impersonation are not first-paint critical.
// Reduces parallel chunks on /portal/* — ERR_INSUFFICIENT_RESOURCES mitigation.
const PortalNotificationsPopover = dynamic(
  () =>
    import("./PortalNotifications").then((m) => ({
      default: m.PortalNotificationsPopover,
    })),
  { ssr: false },
);
const SuperuserImpersonationBar = dynamic(
  () =>
    import("./SuperuserImpersonationBar").then((m) => ({
      default: m.SuperuserImpersonationBar,
    })),
  { ssr: false },
);

interface PortalHeaderProps {
  userName: string;
  variant?: "client" | "partner";
  onMobileMenuToggle: () => void;
  isMobileMenuOpen: boolean;
  showBackButton?: boolean;
  onBack?: () => void;
  customTitle?: string;
  mobileMenuToggleRef?: React.RefObject<HTMLButtonElement | null>;
}

export function PortalHeader({
  userName,
  variant = "client",
  onMobileMenuToggle,
  isMobileMenuOpen,
  showBackButton = false,
  onBack,
  customTitle,
  mobileMenuToggleRef,
}: PortalHeaderProps) {
  const pathname = usePathname();
  const { formatDate: formatDateLocale } = usePortalDateFormat();
  const copy = usePortalCopy();
  // Help icon: opens Messages with this page as an editable draft.
  const askHref = askTeamHref(pathname);

  // Get page title from pathname
  const getPageTitle = () => {
    if (customTitle) return customTitle;

    if (!pathname) return copy.header.routes.dashboard;
    if (Object.prototype.hasOwnProperty.call(ROUTE_KEY_BY_PATH, pathname)) {
      return copy.header.routes[ROUTE_KEY_BY_PATH[pathname]];
    }
    // Check exact routeTitles match before parent translated prefix fallback
    if (Object.prototype.hasOwnProperty.call(routeTitles, pathname)) {
      return routeTitles[pathname];
    }
    const routeKeyMatch = Object.entries(ROUTE_KEY_BY_PATH)
      .filter(
        ([route]) => route !== "/portal" && pathname.startsWith(`${route}/`),
      )
      .sort(([a], [b]) => b.length - a.length)[0];
    if (routeKeyMatch) return copy.header.routes[routeKeyMatch[1]];
    // Check dynamic routes by specificity so /portal does not shadow /portal/*
    const match = Object.entries(routeTitles)
      .filter(([route]) => route !== "/" && pathname.startsWith(route))
      .sort(([a], [b]) => b.length - a.length)[0];
    return match?.[1] ?? copy.header.routes.dashboard;
  };

  // Get greeting based on time
  const getGreeting = () => {
    const hour = new Date().getHours();
    if (hour < 12) return copy.header.goodMorning;
    if (hour < 18) return copy.header.goodAfternoon;
    return copy.header.goodEvening;
  };

  // Format current date
  const formatDate = () => {
    const options: Intl.DateTimeFormatOptions = {
      weekday: "long",
      day: "numeric",
      month: "long",
    };
    return formatDateLocale(new Date(), options);
  };

  return (
    <header className="sticky top-0 z-30 w-full bg-[var(--portal-header-bg)] backdrop-blur-[24px] border-b border-[var(--bz-border)]">
      <div className="flex items-center justify-between gap-2 h-[var(--bz-header-height,64px)] px-4 md:px-6">
        {/* Left Section */}
        <div className="flex min-w-0 flex-1 items-center gap-2 sm:gap-3">
          {/* Back Button */}
          {showBackButton && onBack && (
            <Button
              variant="ghost"
              size="icon"
              onClick={onBack}
              aria-label={copy.header.goBack}
              className="h-10 w-10 shrink-0 rounded-[0.25rem] hover:bg-[var(--background-elevated)]"
            >
              <ChevronLeft className="w-5 h-5 text-[var(--foreground)]" />
            </Button>
          )}

          {/* Mobile Menu Button */}
          <button
            ref={mobileMenuToggleRef}
            type="button"
            onClick={onMobileMenuToggle}
            className={cn(
              "h-10 w-10 shrink-0 grid place-items-center rounded-[0.25rem] text-[var(--tx-secondary)] hover:bg-[var(--background-elevated)] hover:text-[var(--tx-pure)] transition-colors md:hidden",
            )}
            aria-label={
              isMobileMenuOpen ? copy.header.closeMenu : copy.header.openMenu
            }
            aria-controls="workspace-mobile-nav"
            aria-expanded={isMobileMenuOpen}
          >
            {isMobileMenuOpen ? (
              <X className="w-5 h-5 text-[var(--foreground)]" />
            ) : (
              <Menu className="w-5 h-5 text-[var(--foreground)]" />
            )}
          </button>

          {/* Page Title (not h1 — page masthead owns the single document h1) */}
          <div className="hidden sm:block">
            <p className="text-[20px] font-medium leading-[1.1] text-[var(--tx-pure)] tracking-[-0.01em] [font-family:var(--font-serif)]">
              {getPageTitle()}
            </p>
            <p className="text-[12px] text-[var(--tx-secondary)] mt-[3px]">
              {formatDate()}
              <span
                aria-hidden="true"
                className="text-[var(--bz-copper)] px-[5px]"
              >
                ·
              </span>
              {getGreeting()}, {userName.split(" ")[0] || "there"}
            </p>
          </div>

          {/* Mobile Page Title */}
          <p className="sm:hidden truncate text-[18px] font-medium text-[var(--tx-pure)] tracking-[-0.01em] [font-family:var(--font-serif)]">
            {getPageTitle()}
          </p>
        </div>

        {/* Right Section */}
        <div className="flex shrink-0 items-center gap-1 sm:gap-2">
          <PortalLanguageSwitcher />
          <ThemeToggle />
          {variant === "client" && (
            <>
              {askHref && (
                <a
                  href={askHref}
                  onClick={() =>
                    trackPortalHelp(
                      { event: "help_ask_team_click" },
                      readPortalUsageContext,
                    )
                  }
                  aria-label={copy.header.askTeam}
                  title={copy.header.askTeam}
                  className="h-10 w-10 grid place-items-center rounded-[0.25rem] text-[var(--tx-secondary)] hover:bg-[var(--background-elevated)] hover:text-[var(--tx-pure)] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]"
                >
                  <CircleHelp className="w-5 h-5" aria-hidden="true" />
                </a>
              )}
              {/* Superuser impersonation (renders null for non-superusers) */}
              <SuperuserImpersonationBar />
              {/* Notifications */}
              <PortalNotificationsPopover />
            </>
          )}
        </div>
      </div>
    </header>
  );
}
