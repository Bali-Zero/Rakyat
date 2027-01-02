// Navigation types for Zerosphere

import type { NavAccess } from "@/lib/auth/nav-access";

export interface NavItem {
  title: string;
  href: string;
  // Portal rails only: the workspace rail is text-only.
  icon?: string;
  badge?: number;
  external?: boolean; // Opens in new tab / external subdomain
  // Who is offered the item (lib/auth/nav-access.ts::canSeeNavItem). Absent
  // means every team member. The server still enforces access on every
  // route; this only decides the offer.
  access?: NavAccess;
}

export interface NavSection {
  title?: string;
  // Workspace rail only: the group folds behind its title, closed until the
  // member opens it (remembered per browser) or lands on one of its pages.
  collapsible?: boolean;
  items: NavItem[];
}

// Workspace rail. Each member sees only the items their `access` admits, and
// a section left with no visible item is not rendered at all. ADMIN stays
// last so the rail of a non-admin simply ends one group earlier.
export const navigation: NavSection[] = [
  {
    title: "DESK",
    items: [
      { title: "Dashboard", href: "/dashboard" },
      { title: "Review", href: "/review" },
    ],
  },
  {
    title: "CLIENT WORK",
    items: [
      { title: "Clients", href: "/clients" },
      { title: "Process", href: "/process" },
      { title: "Renewals", href: "/renewals" },
      { title: "Messages", href: "/messages" },
      { title: "WhatsApp assistant", href: "/bot" },
    ],
  },
  {
    title: "COMPLIANCE",
    items: [
      { title: "Obligations", href: "/obligations", access: "admin" },
      { title: "LKPM", href: "/lkpm", access: "lkpm" },
      // No `access`: a request goes to whoever follows that client.
      { title: "Data requests", href: "/privacy-requests" },
    ],
  },
  {
    title: "COMPANY",
    items: [
      { title: "Partners", href: "/partners" },
      { title: "Accounting", href: "/accounting", access: "accounting" },
    ],
  },
  {
    title: "WORKSPACE",
    items: [
      {
        title: "Intelligence Center",
        href: "/intelligence",
        access: "intelligence",
      },
      {
        title: "Playbook 2027",
        href: "/layanan",
      },
      {
        title: "Knowledge",
        href: "https://knowledge.balizero.com",
        external: true,
      },
      {
        title: "Email",
        // The Zoho mailbox itself. An existing Zoho session lands straight in
        // the inbox; without one, Zoho bounces through its login and returns
        // here via ?serviceurl=%2Fzm%2F.
        href: "https://mail.zoho.com/zm/",
        external: true,
      },
      { title: "My HR", href: "/hr" },
      { title: "Settings", href: "/settings" },
    ],
  },
  {
    title: "ADMIN",
    collapsible: true,
    items: [
      { title: "Second Home", href: "/second-home", access: "admin" },
      { title: "GARUDA VOA", href: "/garuda-voa", access: "admin" },
      {
        title: "Funnel Analytics",
        href: "/analytics/funnel",
        access: "admin",
      },
      {
        title: "Team Activity",
        href: "/admin/team-activity",
        access: "admin",
      },
      {
        title: "Intelligence Analytics",
        href: "/intelligence/analytics",
        access: "admin",
      },
    ],
  },
];

// Portal navigation configuration
export const portalNavigation: NavSection[] = [
  {
    items: [
      { title: "Dashboard", href: "/portal", icon: "Home" },
      { title: "Process", href: "/portal/process", icon: "FolderOpen" },
      { title: "Vault", href: "/portal/vault", icon: "Archive" },
      { title: "Messages", href: "/portal/messages", icon: "MessageCircle" },
    ],
  },
  {
    title: "Services",
    items: [
      { title: "Companies", href: "/portal/companies", icon: "Building2" },
      { title: "Visa", href: "/portal/visa", icon: "Briefcase" },
      { title: "Taxes", href: "/portal/taxes", icon: "FileText" },
      { title: "LKPM", href: "/portal/lkpm", icon: "ClipboardCheck" },
      { title: "Billing", href: "/portal/billing", icon: "Receipt" },
    ],
  },
  {
    title: "Account",
    items: [
      { title: "Profile", href: "/portal/profile", icon: "UserCircle" },
      { title: "Family", href: "/portal/family", icon: "Users" },
      { title: "Settings", href: "/portal/settings", icon: "Settings" },
    ],
  },
];

export const partnerPortalNavigation: NavSection[] = [
  {
    items: [
      {
        title: "Dashboard",
        href: "/portal/partner/dashboard",
        icon: "Home",
      },
      {
        title: "Referrals",
        href: "/portal/partner/referrals",
        icon: "Users",
      },
      {
        title: "Commissions",
        href: "/portal/partner/commissions",
        icon: "Receipt",
      },
      {
        title: "Profile",
        href: "/portal/partner/profile",
        icon: "UserCircle",
      },
    ],
  },
];

// Route titles for breadcrumbs and page titles
export const routeTitles: Record<string, string> = {
  "/dashboard": "Dashboard",
  "/intelligence": "Intelligence Center",
  "/intelligence/visa-oracle": "Visa Oracle",
  "/intelligence/news-room": "News Room",
  "/chat": "Zantara AI",
  "/clients": "Clients",
  "/clients/new": "New Client",
  "/process": "Process",
  "/process/new": "New Process",
  "/renewals": "Renewals",
  "/messages": "Client messages",
  "/bot": "WhatsApp assistant",
  "/second-home": "Second Home",
  "/second-home/new": "New Second Home Case",
  "/review": "Document Review",
  "/obligations": "Obligations",
  "/obligations/register": "Compliance register",
  "/privacy-requests": "Data requests",
  "/partners": "Partners",
  "/partners/new": "New Partner",
  "/hr": "HR / Payroll",
  "/hr/bonuses": "Bonuses",
  "/hr/payroll": "Payroll",
  "/hr/leave": "Leave Management",
  "/hr/leave/request": "Request Leave",
  "/hr/settings": "HR Settings",
  "/analytics/funnel": "Funnel Analytics",
  "/accounting": "Accounting",
  "/garuda-voa": "GARUDA VOA",
  "/admin/team-activity": "Team Activity",
  "/admin/related-subjects": "Related Subjects",
  "/admin/assistants": "Assistants",
  "/intelligence/analytics": "Intelligence Analytics",
  "/layanan": "Playbook Layanan 2027",
  "/settings": "Settings",
  // Portal routes
  "/portal": "Dashboard",
  "/portal/process": "Process",
  "/portal/vault": "Vault",
  "/portal/messages": "Messages",
  "/portal/chat": "Messages",
  "/portal/companies": "Companies",
  "/portal/company": "Companies",
  "/portal/family": "Family",
  "/portal/matters": "Matters",
  "/portal/partner": "Partner",
  "/portal/visa": "Visa Status",
  "/portal/taxes": "Taxes",
  "/portal/profile": "Profile",
  "/portal/settings": "Settings",
  "/lkpm": "LKPM Reports",
  "/portal/lkpm": "Investment Reports",
  "/portal/billing": "Billing",
};
