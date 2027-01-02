"use client";

import React, { useState, useEffect, useCallback, useRef } from "react";
import dynamic from "next/dynamic";
import { usePathname, useRouter } from "next/navigation";
import { AppSidebar } from "@/components/workspace/AppSidebar";
import { PortalUsageTracker } from "@/components/analytics/PortalUsageTracker";
import { PortalMessageNotice } from "@/components/portal/PortalMessageNotice";
import { PortalHeader } from "@/components/portal/PortalHeader";
import { PortalErrorBoundary } from "@/components/portal/PortalErrorBoundary";
import { PrivacyChangeNotice } from "@/components/privacy/PrivacyChangeNotice";
import { ToastProvider } from "@/components/ui/toast";
import { api } from "@/lib/api";
// From its own module, not the barrel: layout.test.tsx replaces "@/lib/api"
// with a partial vi.mock, which would make ApiError undefined under test.
import { ApiError } from "@/lib/api/error-handler";
import { logger } from "@/lib/logger";
import { fetchPortalSuperuser } from "@/lib/portal/superuser";
import { partnerPortalNavigation, portalNavigation } from "@/types/navigation";
import { AdminImpersonationProvider } from "@/contexts/AdminImpersonationContext";
import {
  PortalLanguageProvider,
  detectBrowserLanguage,
  readLanguageCookie,
  useLanguage,
} from "@/hooks/useLanguage";
import {
  getPortalCopy,
  localizePortalNavigation,
  usePortalCopy,
} from "@/lib/portal/i18n";
import type { Language } from "@/lib/schemas/settings";

// Lazy: bottom nav is mobile-only and below-fold on desktop.
// Reduces parallel chunks on /portal/* — ERR_INSUFFICIENT_RESOURCES mitigation.
const PortalBottomNav = dynamic(
  () =>
    import("@/components/portal/PortalBottomNav").then((m) => ({
      default: m.PortalBottomNav,
    })),
  { ssr: false },
);

function portalLoginHref(pathname: string): string {
  return `/portal/login-upgraded?redirect=${encodeURIComponent(pathname)}`;
}

function currentPortalLocation(pathname: string): string {
  const search = typeof window === "undefined" ? "" : window.location.search;
  return `${pathname}${search}`;
}

export default function PortalLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const isPartnerPortal =
    pathname === "/portal/partner" || pathname.startsWith("/portal/partner/");
  const [loadingLang, setLoadingLang] = useState<Language>("en");
  const [isLoading, setIsLoading] = useState(true);
  const [user, setUser] = useState({
    name: "",
    email: "",
    avatar: undefined as string | undefined,
    role: "client",
  });

  useEffect(() => {
    setLoadingLang(readLanguageCookie() ?? detectBrowserLanguage());
  }, []);

  // The root pre-paint script owns the user's light/dark choice. This layout
  // only declares the product persona and supplies a light fallback for local
  // development, where no my.balizero.com hostname is available.
  useEffect(() => {
    const root = document.documentElement;
    root.dataset.product = "my";
    if (root.dataset.theme === "light") root.dataset.theme = "operative-light";
    if (root.dataset.theme === "dark") root.dataset.theme = "operative-dark";
    if (
      root.dataset.theme !== "operative-light" &&
      root.dataset.theme !== "operative-dark"
    ) {
      root.dataset.theme = "operative-light";
    }
  }, []);

  // Load user profile
  // Client routes use the portal-scoped endpoint because /api/auth/profile
  // 500s for role=client (see commit history). Partner routes use the auth
  // profile because they intentionally have no client tenant profile.
  const loadUserProfile = useCallback(async (): Promise<string | undefined> => {
    try {
      const storedProfile = api.getUserProfile();
      if (storedProfile) {
        const userName =
          storedProfile.name ||
          (storedProfile.email ? storedProfile.email.split("@")[0] : "User");
        setUser({
          name: userName,
          email: storedProfile.email || "",
          avatar: storedProfile.avatar,
          role: storedProfile.role || "client",
        });
        return storedProfile.role;
      }

      if (isPartnerPortal) {
        const authProfile = await api.getProfile();
        const userName =
          authProfile.name ||
          (authProfile.email ? authProfile.email.split("@")[0] : "User");
        setUser({
          name: userName,
          email: authProfile.email || "",
          avatar: authProfile.avatar,
          role: authProfile.role || "client",
        });
        return authProfile.role;
      }

      const portalProfile = await api.portal.getProfile();
      const userName =
        portalProfile.fullName ||
        (portalProfile.email ? portalProfile.email.split("@")[0] : "User");
      setUser({
        name: userName,
        email: portalProfile.email || "",
        avatar: undefined,
        role: "client",
      });
      return "client";
    } catch (error) {
      logger.error(
        "Failed to load profile",
        { component: "PortalLayout", action: "loadUserProfile" },
        error as Error,
      );
      throw error;
    }
  }, [isPartnerPortal]);

  // Check authentication and load data
  // Uses cookie-based auth check (not localStorage) for cross-domain SSO support.
  // When user logs in on kita.balizero.com, the httpOnly cookie on .balizero.com
  // is shared with my.balizero.com, but localStorage is NOT shared across subdomains.
  useEffect(() => {
    const checkAuth = async () => {
      setIsLoading(true);

      // First check localStorage (fast path for same-domain)
      const token = api.getToken();
      if (token) {
        try {
          const role = await loadUserProfile();
          if (role === "partner" && !isPartnerPortal) {
            router.replace("/portal/partner/dashboard");
            return;
          }
        } catch (error) {
          // Branch on the HTTP status, never on the message text. This read
          // `error.message.includes("401")`, which is also true of "Practice
          // 4012 not found" — so a 404 could sign a client out of the portal.
          if (error instanceof ApiError && error.statusCode === 401) {
            router.replace(portalLoginHref(currentPortalLocation(pathname)));
            return;
          }
        }
        setIsLoading(false);
        return;
      }

      // No localStorage token — try cookie-based auth (cross-domain SSO).
      // The httpOnly cookie is sent automatically via credentials: "include".
      try {
        if (isPartnerPortal) {
          const authProfile = await api.getProfile();
          if (!authProfile?.email) throw new Error("Invalid auth profile");
          const userName =
            authProfile.name || authProfile.email.split("@")[0] || "User";
          setUser({
            name: userName,
            email: authProfile.email,
            avatar: authProfile.avatar,
            role: authProfile.role || "client",
          });
          setIsLoading(false);
          return;
        }

        const portalProfile = await api.portal.getProfile();
        // An id is the signed-in answer: many client records have no e-mail.
        if (typeof portalProfile?.id === "number") {
          const userName =
            portalProfile.fullName ||
            (portalProfile.email ? portalProfile.email.split("@")[0] : "User");
          setUser({
            name: userName,
            email: portalProfile.email || "",
            avatar: undefined,
            role: "client",
          });
          setIsLoading(false);
          return;
        }
      } catch {
        if (!isPartnerPortal) {
          const { isSuperuser, email } = await fetchPortalSuperuser(
            api.getToken(),
          );
          if (isSuperuser) {
            // Cookie-only superusers from kita have no client tenant; their
            // expected 422 is resolved by the impersonation bar's client picker.
            setUser({
              name: email?.split("@")[0] || "Superuser",
              email: email ?? "",
              avatar: undefined,
              role: "superuser",
            });
            setIsLoading(false);
            return;
          }
        }
      }

      router.replace(portalLoginHref(currentPortalLocation(pathname)));
      return;
    };

    const timeoutId = setTimeout(checkAuth, 100);
    return () => clearTimeout(timeoutId);
  }, [isPartnerPortal, loadUserProfile, pathname, router]);

  // Handle logout
  const handleLogout = async () => {
    try {
      await api.logout();
    } catch (error) {
      logger.error(
        "Logout error",
        { component: "PortalLayout", action: "logout" },
        error as Error,
      );
    } finally {
      router.replace("/portal/login-upgraded");
    }
  };

  // Show loading state BEFORE mounting PortalLanguageProvider so no protected
  // /api/portal/settings request runs prior to auth completion.
  if (isLoading) {
    return (
      <div
        className="bz-product-my min-h-screen flex items-center justify-center"
        style={{ background: "var(--bz-base)" }}
      >
        <div className="flex flex-col items-center gap-4">
          <div
            className="w-10 h-10 border-2 border-t-transparent rounded-full animate-spin"
            style={{
              borderColor: "var(--bz-accent-warm)",
              borderTopColor: "transparent",
            }}
          />
          <p className="text-sm" style={{ color: "var(--bz-text-2)" }}>
            {getPortalCopy(loadingLang).sidebar.loading}
          </p>
        </div>
      </div>
    );
  }

  const wrappedPortal = (
    <PortalLanguageProvider>
      <PortalAuthenticatedShell
        pathname={pathname}
        isPartnerPortal={isPartnerPortal}
        user={user}
        onLogout={handleLogout}
      >
        {children}
      </PortalAuthenticatedShell>
    </PortalLanguageProvider>
  );

  if (isPartnerPortal) return wrappedPortal;

  return (
    <AdminImpersonationProvider>{wrappedPortal}</AdminImpersonationProvider>
  );
}

function PortalAuthenticatedShell({
  children,
  pathname,
  isPartnerPortal,
  user,
  onLogout,
}: {
  children: React.ReactNode;
  pathname: string;
  isPartnerPortal: boolean;
  user: {
    name: string;
    email: string;
    avatar: string | undefined;
    role: string;
  };
  onLogout: () => void;
}) {
  const copy = usePortalCopy();
  const { language } = useLanguage();
  const mobileSidebarRef = useRef<HTMLDivElement | null>(null);
  const mobileMenuToggleRef = useRef<HTMLButtonElement | null>(null);
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  // The message box of these two pages ends at the bottom bar of a phone.
  const inMessages = ["/portal/chat", "/portal/messages"].includes(pathname);

  // Handle mobile menu toggle
  const handleMobileMenuToggle = () => {
    setIsMobileMenuOpen((prev) => !prev);
  };

  // Close mobile menu on route change (never clobber an immediate tap on mount).
  const prevPathnameRef = useRef(pathname);
  useEffect(() => {
    if (prevPathnameRef.current !== pathname) {
      prevPathnameRef.current = pathname;
      setIsMobileMenuOpen(false);
    }
  }, [pathname]);

  // Mobile sidebar dialog: Esc to close + focus trap + return focus to toggle.
  useEffect(() => {
    if (!isMobileMenuOpen) return;

    const root = mobileSidebarRef.current;
    const focusables = root
      ? Array.from(
          root.querySelectorAll<HTMLElement>(
            'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"]), input:not([disabled]), select:not([disabled])',
          ),
        )
      : [];
    focusables[0]?.focus();

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setIsMobileMenuOpen(false);
        return;
      }
      if (e.key !== "Tab" || focusables.length === 0) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      const active = document.activeElement as HTMLElement | null;
      if (e.shiftKey && active === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && active === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      mobileMenuToggleRef.current?.focus();
    };
  }, [isMobileMenuOpen]);

  const localizedNav = localizePortalNavigation(
    isPartnerPortal ? partnerPortalNavigation : portalNavigation,
    copy,
  );
  const portalLabels = {
    brandSubtitle: isPartnerPortal
      ? copy.sidebar.partnerPortal
      : copy.sidebar.clientPortal,
    roleLabel: isPartnerPortal
      ? copy.sidebar.partnerPortal
      : copy.sidebar.clientPortal,
    logoutLabel: copy.sidebar.logout,
  };

  return (
    <ToastProvider>
      <PortalUsageTracker />
      <a href="#portal-main-content" className="bz-skip-link">
        {copy.sidebar.skipToMain}
      </a>
      <div
        className="bz-product-my min-h-screen"
        style={{ background: "var(--bz-base)" }}
      >
        {/* Desktop Sidebar */}
        <div className="hidden md:block">
          <AppSidebar
            user={{
              ...user,
              role: isPartnerPortal ? "partner" : "client",
              team: isPartnerPortal ? "Partner Portal" : "Client Portal",
            }}
            navigationConfig={localizedNav}
            portalLabels={portalLabels}
            isPortal={true}
            onLogout={onLogout}
          />
        </div>

        {/* Mobile Sidebar Overlay */}
        {isMobileMenuOpen && (
          <>
            <div
              className="fixed inset-0 bg-black/50 z-[60] md:hidden"
              onClick={() => setIsMobileMenuOpen(false)}
              aria-hidden="true"
            />
            <div
              ref={mobileSidebarRef}
              role="dialog"
              aria-modal="true"
              aria-label={
                isPartnerPortal
                  ? copy.sidebar.partnerNavAria
                  : copy.sidebar.clientNavAria
              }
              className="fixed inset-y-0 left-0 z-[70] md:hidden"
              style={{ width: "var(--bz-sidebar-width, 216px)" }}
            >
              <AppSidebar
                id="workspace-mobile-nav"
                user={{
                  ...user,
                  role: isPartnerPortal ? "partner" : "client",
                  team: isPartnerPortal ? "Partner Portal" : "Client Portal",
                }}
                navigationConfig={localizedNav}
                portalLabels={portalLabels}
                isPortal={true}
                onLogout={onLogout}
              />
            </div>
          </>
        )}

        {/* Main Content */}
        <div className="md:ml-[216px] min-h-screen flex flex-col">
          {/* Header */}
          <PortalHeader
            userName={user.name}
            variant={isPartnerPortal ? "partner" : "client"}
            onMobileMenuToggle={handleMobileMenuToggle}
            isMobileMenuOpen={isMobileMenuOpen}
            mobileMenuToggleRef={mobileMenuToggleRef}
          />

          {/* Page Content */}
          <main
            id="portal-main-content"
            tabIndex={-1}
            className="flex-1 p-[var(--bz-product-page-gap)] pb-28 md:pb-[var(--bz-product-page-gap)]"
          >
            {!isPartnerPortal && (
              <>
                {!inMessages && (
                  <PrivacyChangeNotice locale={language} portal />
                )}
                <PortalMessageNotice />
              </>
            )}
            <PortalErrorBoundary section="Portal">
              {children}
            </PortalErrorBoundary>
          </main>

          {/* Portal Footer */}
          <footer
            className="md:ml-0 flex flex-col sm:flex-row items-center justify-between gap-2 px-4 md:px-10 py-[18px] text-[12px] border-t border-[var(--bz-border)] text-[var(--tx-secondary)]"
            // R19 footer band. The token is the sibling token window's to
            // define; until it lands the band sits on the page base.
            style={{ background: "var(--bz-footer, var(--bz-base))" }}
          >
            <span>© {new Date().getFullYear()} Bali Zero</span>
            <span>
              <a href="/privacy" className="hover:underline">
                {copy.sidebar.privacyPolicy}
              </a>
              <a href="/terms" className="ml-4 hover:underline">
                {copy.sidebar.termsOfService}
              </a>
            </span>
          </footer>
        </div>

        {/* Mobile Bottom Nav */}
        <PortalBottomNav variant={isPartnerPortal ? "partner" : "client"} />
      </div>
    </ToastProvider>
  );
}
