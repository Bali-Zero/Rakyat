"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";
import {
  Archive,
  Building2,
  Home,
  MessageCircle,
  Users,
  FolderOpen,
  UserCircle,
  Settings,
  LogOut,
  Briefcase,
  FileText,
  ExternalLink,
  ClipboardCheck,
  BotMessageSquare,
  Receipt,
  ChevronRight,
} from "lucide-react";
import { BZLogo } from "@balizero/core/components/BZLogo";
import { navigation, NavSection, NavItem } from "@/types/navigation";
import { cn } from "@/lib/utils";
import { canSeeNavItem, type NavViewer } from "@/lib/auth/nav-access";
import { useHrCapabilities } from "@/lib/hr/use-hr-capabilities";
import { useRailIntentPrefetch } from "./useRailIntentPrefetch";

// Icons of the portal rails (the workspace rail is text-only).
const iconMap: Record<string, React.ElementType> = {
  Archive,
  Building2,
  Home,
  MessageCircle,
  Users,
  FolderOpen,
  UserCircle,
  Settings,
  Briefcase,
  FileText,
  ClipboardCheck,
  Receipt,
};

const RAIL_GROUPS_KEY = "kita.rail.open-groups";

interface AppSidebarProps {
  id?: string;
  user: {
    name: string;
    email: string;
    role?: string;
    team?: string;
    avatar?: string;
  };
  reviewCount?: number;
  /** Messages to clients that wait for this member. */
  messageCount?: number;
  /** Open requests of people about their own data. */
  privacyCount?: number;
  onLogout: () => void;
  navigationConfig?: NavSection[];
  isPortal?: boolean;
  ariaLabel?: string;
  onZantaraToggle?: () => void;
  isZantaraOpen?: boolean;
  /**
   * Prefetches a route (the layout passes router.prefetch). Given, the
   * workspace rail prefetches an item when the pointer rests on it or it
   * takes focus. The workspace layout hands it over only once its gate has
   * cleared; the portal never does.
   */
  prefetchRoute?: (href: string) => void;
  /** Optional localized strings for the portal rail (`isPortal` only). */
  portalLabels?: {
    brandSubtitle?: string;
    roleLabel?: string;
    logoutLabel?: string;
  };
}

export function AppSidebar({
  id,
  user,
  reviewCount = 0,
  messageCount = 0,
  privacyCount = 0,
  onLogout,
  navigationConfig,
  isPortal = false,
  ariaLabel = "Primary",
  onZantaraToggle,
  isZantaraOpen = false,
  prefetchRoute,
  portalLabels,
}: AppSidebarProps) {
  const pathname = usePathname();
  // Never on the portal, whatever it is handed (see the Link comment below).
  const intent = useRailIntentPrefetch(isPortal ? undefined : prefetchRoute);
  // The server's own answer about accounting access (the same read the HR
  // layout uses). The client portal never asks: its rails carry no `access`.
  const { capabilities } = useHrCapabilities({ enabled: !isPortal });
  const viewer: NavViewer = {
    email: user.email,
    role: user.role,
    accountingAdmin: capabilities.accounting_admin,
  };
  // Only what this member is offered; a section left empty disappears.
  const nav = (navigationConfig || navigation)
    .map((section) => ({
      ...section,
      items: section.items.filter((item) => canSeeNavItem(item.access, viewer)),
    }))
    .filter((section) => section.items.length > 0);

  // The longest visible href the path sits under: on /intelligence/analytics
  // that is "Intelligence Analytics", not also "Intelligence Center".
  const activeHref = nav
    .flatMap((section) => section.items)
    .map((item) => item.href)
    .filter((href) =>
      href === "/dashboard" || href === "/portal"
        ? pathname === href
        : !!pathname && (pathname === href || pathname.startsWith(`${href}/`)),
    )
    .sort((a, b) => b.length - a.length)[0];

  // Collapsible groups (today: ADMIN) start closed so a long admin rail fits
  // the screen. The member's choice is remembered per browser; storage can
  // be unavailable (private window, blocked site data), so it is best-effort.
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({});
  useEffect(() => {
    try {
      const stored = window.localStorage.getItem(RAIL_GROUPS_KEY);
      const parsed: unknown = stored ? JSON.parse(stored) : null;
      // Anything but a plain object (null, an array, a string left by an
      // older build) is ignored: indexing it would throw and take the rail down.
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed))
        setOpenGroups(parsed as Record<string, boolean>);
    } catch {
      // Unreadable storage: every collapsible group stays closed.
    }
  }, []);
  const toggleGroup = (title: string, nextOpen: boolean) => {
    setOpenGroups((previous) => {
      const next = { ...previous, [title]: nextOpen };
      try {
        window.localStorage.setItem(RAIL_GROUPS_KEY, JSON.stringify(next));
      } catch {
        // Not remembered, still toggled for this visit.
      }
      return next;
    });
  };

  // Shared border/hairline colour for the workspace rail (K1c-bis): the
  // portal keeps its warm-paper --bz-border unchanged.
  const railEdgeColor = isPortal ? "var(--bz-border)" : "var(--nav-edge)";

  const renderNavItem = (item: NavItem) => {
    const Icon = (item.icon && iconMap[item.icon]) || Home;
    const active = item.href === activeHref;
    const badge =
      item.href === "/review"
        ? reviewCount
        : item.href === "/messages"
          ? messageCount
          : item.href === "/privacy-requests"
            ? privacyCount
            : (item.badge ?? 0);

    // R19 kita rail v2 (K1c-bis): the workspace rail is now permanently ink
    // (globals.css --nav-rail-bg, invariant across light/dark — "the rail
    // is ink in BOTH themes"). A copper LEFT RULE still marks the active
    // item, now 3px per the frozen render; the row is text-only (no
    // icon, no number), 13px and indented a step under its group title. The portal branch immediately below is untouched:
    // paper, an icon, 40px rows.
    const workspaceClassName = cn(
      "flex items-center gap-[9px] h-[32px] [@media(hover:none)]:h-11 pl-[18px] pr-[9px] mb-[2px] border-l-[3px] text-[13px] font-semibold transition-colors group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--nav-rule)]",
      active
        ? "font-bold border-[var(--nav-rule)] bg-[var(--nav-active-wash)]"
        : "border-transparent hover:bg-[var(--nav-active-wash)] hover:text-[var(--nav-fg)]",
    );
    // R19 portal rail: hairline paper, 40px rows, copper left rule on active.
    const portalClassName = cn(
      "flex items-center gap-2.5 h-10 px-2.5 rounded-[0.25rem] mb-[2px] text-[14px] font-medium border-l-2 transition-colors group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--border-focus)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--bz-base)]",
      active
        ? "text-[var(--tx-pure)] bg-[var(--bz-card)] border-[var(--bz-copper)]"
        : "text-[var(--tx-secondary)] border-transparent hover:bg-[var(--bz-card)] hover:text-[var(--tx-pure)]",
    );
    const sharedClassName = isPortal ? portalClassName : workspaceClassName;
    const workspaceStyle = active
      ? { color: "var(--nav-fg)" }
      : { color: "var(--nav-fg-muted)" };
    const sharedStyle = isPortal ? undefined : workspaceStyle;

    const portalContent = (
      <>
        <Icon
          size={15}
          className="flex-shrink-0"
          style={{ opacity: active ? 1 : 0.65 }}
        />
        <span className="flex-1 leading-relaxed">{item.title}</span>
        {item.external && (
          <ExternalLink
            size={9}
            style={{ color: "var(--bz-text-3)", opacity: 0.5 }}
          />
        )}
        {badge > 0 && (
          <span className="ml-auto text-[10px] font-[650] text-[var(--bz-copper)] tabular-nums">
            {badge > 99 ? "99+" : badge}
          </span>
        )}
      </>
    );

    const workspaceContent = (
      <>
        <span className="flex-1 leading-relaxed">
          {item.title}
          {item.external && (
            <>
              <span
                aria-hidden="true"
                className="ml-[5px] text-[11px] opacity-90"
              >
                ↗
              </span>
              <span className="sr-only"> (opens in a new tab)</span>
            </>
          )}
        </span>
        {badge > 0 && (
          // The rail copper reads 4.89:1 on the bare ink, but only 4.12:1
          // once the row takes its 6% paper hover wash — and 17px/450 is not
          // large text. So the badge lifts to paper on hover, the same place
          // the row's own label goes, rather than staying copper on a ground
          // that has moved under it.
          <span
            className={cn(
              "tabular-nums",
              active
                ? "text-[var(--nav-fg)]"
                : "text-[var(--nav-rule)] group-hover:text-[var(--nav-fg)]",
            )}
            style={{
              fontFamily: "var(--font-serif)",
              fontWeight: 500,
              fontSize: "17px",
            }}
          >
            {badge > 99 ? "99+" : badge}
          </span>
        )}
      </>
    );

    const sharedContent = isPortal ? portalContent : workspaceContent;

    if (item.external) {
      return (
        <a
          key={item.href}
          href={item.href}
          target="_blank"
          rel="noopener noreferrer"
          className={sharedClassName}
          style={sharedStyle}
        >
          {sharedContent}
        </a>
      );
    }

    return (
      <Link
        key={item.href}
        href={item.href}
        // No speculative prefetch on either surface. Portal: protected RSC
        // prefetches can race auth hydration in WebKit. Workspace: the rail
        // puts ~13 links in the viewport, and their route prefetches
        // (/dashboard, /intelligence, /clients, ...) competed with the open
        // page's own data on first load (measured 2026-11-18 on
        // /clients/{id}). Explicit clicks keep client-side navigation.
        // Instead, the workspace rail prefetches on intent: a pointer that
        // rests on a row, or focus, for RAIL_INTENT_DELAY_MS (no-op on the
        // portal and on the current page).
        prefetch={false}
        onPointerEnter={active ? undefined : () => intent.schedule(item.href)}
        onPointerLeave={active ? undefined : intent.cancel}
        onFocus={active ? undefined : () => intent.schedule(item.href)}
        onBlur={active ? undefined : intent.cancel}
        className={sharedClassName}
        style={sharedStyle}
      >
        {sharedContent}
      </Link>
    );
  };

  const renderNavSection = (section: NavSection, index: number) => {
    const workspaceTitleClassName =
      "text-[11px] font-bold uppercase tracking-[0.12em] pt-[9px] px-[11px] pb-1";

    if (isPortal) {
      return (
        <div key={index}>
          {section.title && (
            <div className="text-[9px] font-[650] uppercase tracking-[.16em] text-[var(--tx-secondary)] px-3 pt-[18px] pb-2">
              {section.title}
            </div>
          )}
          {section.items.map(renderNavItem)}
        </div>
      );
    }

    // One visible row is not worth a fold: it falls through to the single-row
    // rendering below, like any other group.
    if (section.collapsible && section.title && section.items.length > 1) {
      const title = section.title;
      // A group holding the current page is open whatever was remembered, so
      // the active row is never hidden behind a closed title.
      const holdsActive = section.items.some(
        (item) => item.href === activeHref,
      );
      const open = holdsActive || openGroups[title] === true;
      const panelId = `${id ?? "rail"}-group-${index}`;
      return (
        <div key={index}>
          <button
            type="button"
            aria-expanded={open}
            aria-controls={panelId}
            onClick={() => toggleGroup(title, !open)}
            className={cn(
              workspaceTitleClassName,
              "flex w-full items-center justify-between text-left [@media(hover:none)]:min-h-11 hover:bg-[var(--nav-active-wash)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--nav-rule)]",
            )}
            style={{ color: "var(--nav-rule)" }}
          >
            {title}
            <ChevronRight
              size={13}
              aria-hidden="true"
              className={cn("transition-transform", open && "rotate-90")}
            />
          </button>
          <div id={panelId} hidden={!open}>
            {open && section.items.map(renderNavItem)}
          </div>
        </div>
      );
    }

    return (
      <div key={index}>
        {/* A title over a single row is noise: a one-item group shows the
            row alone, set off by the same gap a title would take. */}
        {section.title &&
          (section.items.length > 1 ? (
            <div
              className={workspaceTitleClassName}
              style={{ color: "var(--nav-rule)" }}
            >
              {section.title}
            </div>
          ) : (
            <div aria-hidden="true" className="pt-[9px]" />
          ))}
        {section.items.map(renderNavItem)}
      </div>
    );
  };

  return (
    <aside
      id={id}
      aria-label={ariaLabel}
      className={cn(
        "fixed left-0 top-0 z-40 h-screen flex flex-col border-r transition-all duration-300",
        isPortal ? "bg-[var(--bz-base)]" : "bg-[var(--nav-rail-bg)]",
      )}
      style={{
        width: "var(--bz-sidebar-width, 216px)",
        borderColor: railEdgeColor,
      }}
    >
      {/* Logo Header */}
      <div
        className={cn(
          "border-b flex items-center",
          isPortal ? "px-[18px]" : "justify-center px-3",
        )}
        style={{
          height: isPortal
            ? "var(--bz-header-height, 64px)"
            : "var(--bz-header-height, 48px)",
          borderColor: railEdgeColor,
        }}
      >
        <Link
          href={isPortal ? "/portal" : "/dashboard"}
          // Same rule as the rail items: no speculative prefetch.
          prefetch={false}
          aria-label="Bali Zero — workspace home"
          className={cn(
            "flex items-center transition-opacity hover:opacity-80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2",
            // Both the ring AND its offset have to answer to the ground the
            // ring sits on. --border-focus is the paper-ground copper #a44b36,
            // which reads 2.46:1 against the ink rail and fails SC 1.4.11's
            // 3:1 for a focus indicator; --nav-rule is the rail's own copper
            // and reads 4.89:1 there.
            isPortal
              ? "gap-2.5 rounded-[0.25rem] focus-visible:ring-[var(--border-focus)] focus-visible:ring-offset-[var(--bz-base)]"
              : "justify-center rounded-full focus-visible:ring-[var(--nav-rule)] focus-visible:ring-offset-[var(--nav-rail-bg)]",
          )}
        >
          {isPortal ? (
            <BZLogo variant="full" size={28} priority />
          ) : (
            // The same round Bali Zero logo the public homepage header shows
            // (components/r19/home/Entry.tsx), sized for the 48px rail header.
            <Image
              src="/assets/r19/logo.webp"
              alt="Bali Zero"
              width={40}
              height={40}
              className="rounded-full"
              priority
            />
          )}
          {isPortal && (
            <span className="flex flex-col leading-none">
              <span className="text-[17px] font-medium tracking-[-0.01em] text-[var(--tx-pure)] [font-family:var(--font-serif)]">
                Bali Zero
              </span>
              <span className="mt-[5px] text-[9px] font-[650] uppercase tracking-[.16em] text-[var(--tx-secondary)]">
                {portalLabels?.brandSubtitle ?? "Client portal"}
              </span>
            </span>
          )}
        </Link>
      </div>

      {/* Navigation */}
      <nav aria-label={ariaLabel} className="flex-1 overflow-y-auto px-2 py-3">
        {nav.map(renderNavSection)}
      </nav>

      {/* User Profile Footer */}
      <div className="border-t p-2.5" style={{ borderColor: railEdgeColor }}>
        {/* Zantara toggle button */}
        {onZantaraToggle && (
          <button
            onClick={onZantaraToggle}
            className={cn(
              "flex items-center gap-2.5 w-full px-2.5 py-[7px] mb-1.5 border-l-2 text-[11.5px] font-medium uppercase tracking-[0.5px] transition-colors focus-visible:outline-none focus-visible:ring-2",
              isPortal
                ? "focus-visible:ring-[var(--bz-copper)]"
                : "focus-visible:ring-[var(--nav-rule)]",
              isZantaraOpen
                ? isPortal
                  ? "bg-[var(--bz-card)] border-[var(--bz-copper)]"
                  : "bg-[var(--nav-active-wash)] border-[var(--nav-rule)]"
                : isPortal
                  ? "border-transparent hover:bg-[var(--bz-card)]"
                  : "border-transparent hover:bg-[var(--nav-active-wash)]",
            )}
            style={{
              color: isZantaraOpen
                ? isPortal
                  ? "var(--tx-pure)"
                  : "var(--nav-fg)"
                : isPortal
                  ? "var(--tx-secondary)"
                  : "var(--nav-fg-muted)",
            }}
            aria-label="Zantara ⌘J, toggle Zantara AI"
          >
            <BotMessageSquare
              size={15}
              className="flex-shrink-0"
              style={{ opacity: isZantaraOpen ? 1 : 0.65 }}
            />
            <span className="flex-1 leading-relaxed text-left">Zantara</span>
            <span
              className="text-[11px] font-medium tracking-[0.1em]"
              style={{
                color: isPortal ? "var(--tx-secondary)" : "var(--nav-fg-muted)",
              }}
            >
              ⌘J
            </span>
          </button>
        )}

        <div
          className={cn(
            "flex items-center gap-2.5 px-1.5 py-1.5 rounded-lg cursor-pointer transition-colors",
            // --surface-raised is the warm CARD (#fffcf7 light): on the ink
            // rail that hover would flash a paper block. The rail hovers
            // with its own 6% paper wash, the portal keeps the card.
            isPortal
              ? "hover:bg-[var(--surface-raised)]"
              : "hover:bg-[var(--nav-active-wash)]",
          )}
        >
          <div className="relative flex-shrink-0">
            {user.avatar ? (
              <Image
                src={user.avatar}
                alt={user.name}
                width={28}
                height={28}
                className="rounded-[8px]"
              />
            ) : (
              <div
                className={
                  isPortal
                    ? "w-8 h-8 rounded-full flex items-center justify-center text-[11px] font-[650] text-[var(--tx-pure)]"
                    : "w-[28px] h-[28px] rounded-[8px] flex items-center justify-center text-[10px] font-bold"
                }
                // The render's rail avatar is a 14% paper wash carrying paper
                // text; --bz-wash is the warm #eae3d8, which would sit on the
                // ink rail as a bright cream chip. The portal keeps it.
                style={
                  isPortal
                    ? { background: "var(--bz-wash, var(--bz-elevated))" }
                    : {
                        background:
                          "color-mix(in srgb, var(--nav-fg) 14%, transparent)",
                        color: "var(--nav-fg)",
                      }
                }
              >
                {user.name?.[0]?.toUpperCase() || "U"}
              </div>
            )}
          </div>
          <div className="flex-1 min-w-0">
            <div
              className={
                isPortal
                  ? "text-[13px] font-semibold leading-[1.2] text-[var(--tx-pure)] truncate"
                  : "text-[11.5px] font-semibold uppercase tracking-[0.3px] truncate"
              }
              style={isPortal ? undefined : { color: "var(--nav-fg)" }}
            >
              {user.name}
            </div>
            <div
              className={
                isPortal
                  ? "text-[11px] text-[var(--tx-secondary)]"
                  : "text-[9.5px] uppercase tracking-[0.5px]"
              }
              style={isPortal ? undefined : { color: "var(--nav-fg-muted)" }}
            >
              {isPortal
                ? (portalLabels?.roleLabel ?? "Client Portal")
                : user.role || user.team || "Team"}
            </div>
          </div>
        </div>
        <button
          onClick={onLogout}
          className={cn(
            "flex items-center gap-2 w-full mt-1 px-2.5 py-1.5 text-[10px] font-medium uppercase tracking-[0.5px] rounded-lg transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2",
            // See the brand link above: --border-focus is a paper-ground
            // copper and fails 3:1 on the ink rail.
            isPortal
              ? "focus-visible:ring-[var(--border-focus)] focus-visible:ring-offset-[var(--bz-base)]"
              : "focus-visible:ring-[var(--nav-rule)] focus-visible:ring-offset-[var(--nav-rail-bg)]",
          )}
          style={{
            color: isPortal ? "var(--bz-text-2)" : "var(--nav-fg-muted)",
          }}
          onMouseEnter={(e) =>
            (e.currentTarget.style.color = isPortal
              ? "var(--bz-text-1)"
              : "var(--nav-fg)")
          }
          onMouseLeave={(e) =>
            (e.currentTarget.style.color = isPortal
              ? "var(--bz-text-2)"
              : "var(--nav-fg-muted)")
          }
        >
          <LogOut size={13} />
          <span>{isPortal ? (portalLabels?.logoutLabel ?? "Logout") : "Logout"}</span>
        </button>
      </div>
    </aside>
  );
}
