"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Banknote,
  ChartNoAxesCombined,
  Gift,
  Calendar,
  Lock,
  Percent,
  Receipt,
  Settings,
  LayoutDashboard,
  Newspaper,
} from "lucide-react";
import { api } from "@/lib/api";
import { useHrCapabilities } from "@/lib/hr/use-hr-capabilities";
import { isOwner } from "@/lib/auth/owner";
import { useEditorialAccess } from "@/lib/hr/use-editorial-access";
import { SubNav, type SubNavItem } from "@balizero/core";

type NavItem = SubNavItem & {
  adminOnly: boolean;
  accountingOnly?: boolean;
  ownerOnly?: boolean;
  /** Enabled editorial contributors and reviewers. */
  editorialOnly?: boolean;
  impactOnly?: boolean;
};

// "My HR" is the one personal and People page. The rest is an HR admin's tool: a member
// reaches the leave request form and a payslip from "My HR" (those routes stay open to them),
// not from the navigation. "Add employee" lives inside the people side of My HR.
const allNavItems: NavItem[] = [
  { href: "/hr/me", label: "My HR", icon: LayoutDashboard, adminOnly: false },
  {
    href: "/hr/impact",
    label: "My impact",
    icon: ChartNoAxesCombined,
    adminOnly: false,
    impactOnly: true,
  },
  { href: "/hr/bonuses", label: "Bonuses", icon: Gift, adminOnly: true },
  {
    href: "/hr/editorial",
    label: "Editorial",
    icon: Newspaper,
    adminOnly: false,
    editorialOnly: true,
  },
  { href: "/hr/payroll", label: "Payroll", icon: Banknote, adminOnly: true },
  { href: "/hr/leave", label: "Leave", icon: Calendar, adminOnly: true },
  { href: "/hr/settings", label: "Settings", icon: Settings, adminOnly: true },
  {
    href: "/accounting",
    label: "Accounting",
    icon: Receipt,
    adminOnly: false,
    accountingOnly: true,
  },
  {
    href: "/hr/owner-cashout",
    label: "Owner Cashout",
    icon: Lock,
    adminOnly: false,
    ownerOnly: true,
  },
  {
    href: "/hr/owner-cashout/agent",
    label: "Agent margin",
    icon: Percent,
    adminOnly: false,
    ownerOnly: true,
  },
];

export default function HRLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { capabilities } = useHrCapabilities();
  const [isOwnerUser, setIsOwnerUser] = useState(false);
  const { access: editorial, loaded: editorialLoaded } = useEditorialAccess();
  const showEditorial =
    editorialLoaded && (editorial.can_contribute || editorial.can_review);

  useEffect(() => {
    api
      .getProfile()
      .then((user) => setIsOwnerUser(isOwner(user?.email)))
      .catch(() => {});
  }, []);

  // Until the server answers, every member sees the member view and nothing more.
  const navItems = allNavItems.filter((item) => {
    if (item.impactOnly && capabilities.impact_view !== true) return false;
    if (item.adminOnly && !capabilities.hr_admin) return false;
    if (item.accountingOnly && !capabilities.accounting_admin) return false;
    if (item.ownerOnly && !isOwnerUser) return false;
    if (item.editorialOnly && !showEditorial) return false;
    return true;
  });

  const subNav = { items: navItems, pathname, rootHref: "/hr", linkAs: Link };

  return (
    <div className="flex flex-col md:flex-row h-full">
      {/* Desktop sidebar */}
      <nav className="w-56 border-r border-[var(--bz-border)] p-4 space-y-1 hidden md:block flex-shrink-0">
        <h2 className="text-sm font-semibold text-[var(--bz-text-2)] uppercase tracking-wider mb-4 px-3">
          HR / Payroll
        </h2>
        <SubNav {...subNav} variant="sidebar" />
      </nav>

      {/* Mobile navigation */}
      <nav className="md:hidden flex gap-1 overflow-x-auto px-4 py-2 border-b border-[var(--bz-border)] flex-shrink-0 [&::-webkit-scrollbar]:hidden [-ms-overflow-style:none] [scrollbar-width:none]">
        <SubNav {...subNav} variant="chips" />
      </nav>

      {/* Main Content */}
      <div className="flex-1 overflow-auto p-6">{children}</div>
    </div>
  );
}
