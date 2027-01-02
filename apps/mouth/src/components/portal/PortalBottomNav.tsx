"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  CircleDollarSign,
  FolderOpen,
  Home,
  MessageCircle,
  User,
  Users,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { usePortalUnreadMessages } from "@/hooks/usePortalUnreadMessages";
import { usePortalCopy } from "@/lib/portal/i18n";

interface PortalBottomNavProps {
  readonly variant?: "client" | "partner";
}

export function PortalBottomNav({ variant = "client" }: PortalBottomNavProps) {
  const pathname = usePathname();
  const { data: unreadCount } = usePortalUnreadMessages(variant === "client");
  const copy = usePortalCopy();

  const tabs =
    variant === "partner"
      ? [
          {
            name: copy.nav.home,
            href: "/portal/partner/dashboard",
            icon: Home,
          },
          {
            name: copy.nav.referrals,
            href: "/portal/partner/referrals",
            icon: Users,
          },
          {
            name: copy.nav.commissions,
            href: "/portal/partner/commissions",
            icon: CircleDollarSign,
          },
          {
            name: copy.nav.profile,
            href: "/portal/partner/profile",
            icon: User,
          },
        ]
      : [
          { name: copy.nav.home, href: "/portal", icon: Home },
          { name: copy.nav.vault, href: "/portal/vault", icon: FolderOpen },
          {
            name: copy.nav.messages,
            href: "/portal/messages",
            icon: MessageCircle,
            badge: unreadCount,
          },
          { name: copy.nav.profile, href: "/portal/profile", icon: User },
        ];

  // Only show on mobile
  return (
    <nav
      aria-label={copy.nav.ariaLabel}
      className="fixed bottom-0 left-0 right-0 border-t border-[var(--bz-border)] bg-[var(--bz-bottom-nav-bg)] backdrop-blur-[20px] md:hidden z-50 safe-area-bottom"
    >
      <div className="flex items-center justify-around h-16">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const isActive =
            pathname === tab.href ||
            (tab.href !== "/portal" && pathname?.startsWith(tab.href));
          const showBadge = (tab.badge ?? 0) > 0;
          return (
            <Link
              key={tab.href}
              href={tab.href}
              // Mobile links are still mounted when CSS hides this nav on
              // desktop, so prevent protected RSC prefetches in every profile.
              prefetch={false}
              aria-current={isActive ? "page" : undefined}
              className={cn(
                "flex flex-col items-center justify-center gap-[5px] w-full h-full min-h-11 transition-colors relative",
                isActive
                  ? "text-[var(--tx-pure)]"
                  : "text-[var(--tx-secondary)] hover:text-[var(--tx-pure)]",
              )}
            >
              <div className="relative">
                <Icon
                  className={cn(
                    "w-5 h-5",
                    isActive && "text-[var(--bz-copper)]",
                  )}
                />
                {showBadge && (
                  <span className="absolute -top-1.5 -right-1.5 min-w-[16px] h-4 px-1 flex items-center justify-center rounded-full bg-[var(--bz-copper)] text-white text-[9px] font-[650] tabular-nums">
                    {(tab.badge ?? 0) > 99 ? "99+" : tab.badge}{" "}
                  </span>
                )}
              </div>
              <span className="text-[9px] font-[650] uppercase tracking-[.1em]">
                {tab.name}
              </span>
            </Link>
          );
        })}
      </div>
    </nav>
  );
}
