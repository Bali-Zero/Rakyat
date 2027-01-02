import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getCapabilities, type HrCapabilities } from "@/lib/api/hr/hr";
import { AppSidebar } from "./AppSidebar";
import { navigation } from "@/types/navigation";

vi.mock("next/link", () => ({
  default: ({
    children,
    href,
    prefetch,
    ...props
  }: React.AnchorHTMLAttributes<HTMLAnchorElement> & {
    children: React.ReactNode;
    href: string;
    prefetch?: boolean;
  }) => (
    <a
      href={href}
      data-prefetch={prefetch === false ? "false" : undefined}
      {...props}
    >
      {children}
    </a>
  ),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard",
}));

vi.mock("@/lib/api/hr/hr", () => ({
  getCapabilities: vi.fn(),
}));

const mockedGetCapabilities = vi.mocked(getCapabilities);

function capabilities(accounting_admin: boolean): HrCapabilities {
  return {
    hr_admin: false,
    accounting_admin,
    has_employee_record: false,
    people_scope: null,
    hr_edit: false,
    hr_card_write: false,
    hr_payroll_write: false,
  };
}

const openAdminGroup = () => {
  const toggle = screen.queryByRole("button", { name: "ADMIN" });
  if (toggle && toggle.getAttribute("aria-expanded") === "false")
    fireEvent.click(toggle);
};

beforeEach(() => {
  window.localStorage.clear();
  mockedGetCapabilities.mockReset();
  mockedGetCapabilities.mockResolvedValue(capabilities(false));
});

describe("AppSidebar", () => {
  it("marks the active workspace item with the R19 copper left rule, not a fill", () => {
    // Was: a --bz-sidebar-active-fill background with color "#fff". On R19
    // paper that is white text on a copper fill, and copper is never a fill
    // (concept-K §3). The rule moved to the left border; the assertion moved
    // with it rather than being deleted.
    //
    // Re-pinned for K1c-bis v2: the workspace rail itself is now the fixed
    // ink background (--nav-rail-bg), so the active marker's tokens moved
    // from the warm-paper set (--bz-copper / --bz-card / --tx-pure) to the
    // rail set (--nav-rule / --nav-active-wash / --nav-fg) — same shape
    // (left rule + wash + brighter text), different palette.
    render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={[
          {
            items: [
              { title: "Dashboard", href: "/dashboard", icon: "Home" },
              { title: "Clients", href: "/clients", icon: "Home" },
            ],
          },
        ]}
      />,
    );

    const active = screen.getByRole("link", { name: "Dashboard" });
    expect(active.className).toContain("border-[var(--nav-rule)]");
    expect(active.className).toContain("bg-[var(--nav-active-wash)]");
    expect(active).toHaveStyle({ color: "var(--nav-fg)" });
    // The fill it replaces must not come back.
    expect(active.className).not.toContain("--bz-sidebar-active-fill");
    expect(active.getAttribute("style") ?? "").not.toContain("#fff");
  });

  it("does not give an inactive workspace item the copper rule (innocence)", () => {
    // Re-pinned alongside the active-marker test above: the token moved
    // from --bz-copper to --nav-rule, so the innocence check follows it.
    render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={[
          {
            items: [
              { title: "Dashboard", href: "/dashboard", icon: "Home" },
              { title: "Clients", href: "/clients", icon: "Home" },
            ],
          },
        ]}
      />,
    );

    const inactive = screen.getByRole("link", { name: "Clients" });
    expect(inactive.className).toContain("border-transparent");
    expect(inactive.className).not.toContain("border-[var(--nav-rule)]");
    expect(inactive).toHaveStyle({ color: "var(--nav-fg-muted)" });
  });

  it("disables speculative prefetch for protected portal navigation", () => {
    render(
      <AppSidebar
        user={{ name: "Portal User", email: "portal@example.test" }}
        onLogout={() => undefined}
        isPortal
        navigationConfig={[
          {
            items: [
              { title: "Processes", href: "/portal/process", icon: "Home" },
            ],
          },
        ]}
      />,
    );

    expect(screen.getByRole("link", { name: "Processes" })).toHaveAttribute(
      "data-prefetch",
      "false",
    );
    expect(
      screen.getByRole("link", { name: "Bali Zero — workspace home" }),
    ).toHaveAttribute("data-prefetch", "false");
  });

  it("disables speculative prefetch on workspace rail links and the home link", () => {
    render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={[
          {
            items: [
              { title: "Dashboard", href: "/dashboard", icon: "Home" },
              {
                title: "Intelligence Center",
                href: "/intelligence",
                icon: "Activity",
              },
              { title: "Clients", href: "/clients", icon: "Users" },
            ],
          },
        ]}
      />,
    );

    for (const name of ["Dashboard", "Intelligence Center", "Clients"]) {
      expect(screen.getByRole("link", { name })).toHaveAttribute(
        "data-prefetch",
        "false",
      );
    }
    expect(
      screen.getByRole("link", { name: "Bali Zero — workspace home" }),
    ).toHaveAttribute("data-prefetch", "false");
  });

  it("renders the six rail group labels in order (the probe can produce a positive)", () => {
    const { container } = render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={navigation}
      />,
    );
    const labels = [
      "DESK",
      "CLIENT WORK",
      "COMPLIANCE",
      "COMPANY",
      "WORKSPACE",
      "ADMIN",
    ];
    const text = container.textContent ?? "";
    const positions = labels.map((label) => text.indexOf(label));
    expect(positions.every((pos) => pos >= 0)).toBe(true);
    expect(positions).toEqual([...positions].sort((a, b) => a - b));
  });

  it("does not render the six rail labels for a config that doesn't carry them (innocence)", () => {
    render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={[
          {
            title: "Custom Group",
            items: [{ title: "Thing", href: "/thing", icon: "Home" }],
          },
        ]}
      />,
    );
    for (const label of [
      "DESK",
      "CLIENT WORK",
      "COMPLIANCE",
      "COMPANY",
      "WORKSPACE",
      "ADMIN",
    ]) {
      expect(screen.queryByText(label)).not.toBeInTheDocument();
    }
  });

  it("the workspace rail carries no number on any row", () => {
    const { container } = render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={navigation}
      />,
    );
    const rows = [...container.querySelectorAll("nav a[href]")];
    expect(rows.length).toBeGreaterThan(0);
    for (const a of rows)
      expect(/^\d/.test(a.textContent?.trim() ?? "")).toBe(false);
  });

  it("the workspace rail is text-only: no row carries an icon", () => {
    const { container } = render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={navigation}
      />,
    );
    const rows = [...container.querySelectorAll("nav a[href]")];
    expect(rows.length).toBeGreaterThan(0);
    for (const a of rows) expect(a.querySelector("svg")).toBeNull();
  });

  it("shows how many client messages wait, beside Messages only", () => {
    const { container } = render(
      <AppSidebar
        user={{ name: "Rio", email: "rio@example.test" }}
        messageCount={3}
        onLogout={() => undefined}
      />,
    );
    const numbered = [...container.querySelectorAll("nav a[href]")].filter(
      (a) => a.textContent?.includes("3"),
    );
    expect(numbered.map((a) => a.getAttribute("href"))).toEqual(["/messages"]);
  });

  it("shows how many data requests are open, beside Data requests only", () => {
    const { container } = render(
      <AppSidebar
        user={{ name: "Rio", email: "rio@example.test" }}
        privacyCount={3}
        onLogout={() => undefined}
      />,
    );
    const numbered = [...container.querySelectorAll("nav a[href]")].filter(
      (a) => a.textContent?.includes("3"),
    );
    expect(numbered.map((a) => a.getAttribute("href"))).toEqual([
      "/privacy-requests",
    ]);
  });

  it("shows no zero when no client message waits", () => {
    render(
      <AppSidebar
        user={{ name: "Rio", email: "rio@example.test" }}
        messageCount={0}
        onLogout={() => undefined}
      />,
    );
    expect(screen.getByRole("link", { name: "Messages" })).toHaveTextContent(
      /^Messages$/,
    );
  });

  it("the portal rail keeps its lucide icon and takes no ordinal (innocence)", () => {
    const { container } = render(
      <AppSidebar
        user={{ name: "Portal User", email: "portal@example.test" }}
        onLogout={() => undefined}
        isPortal
        navigationConfig={[
          {
            title: "Services",
            items: [
              { title: "Visa", href: "/portal/visa", icon: "Briefcase" },
              {
                title: "Billing",
                href: "/portal/billing",
                icon: "Receipt",
                badge: 4,
              },
            ],
          },
        ]}
      />,
    );
    const visa = screen.getByRole("link", { name: "Visa" });
    // The icon is the portal's row glyph and it is still there.
    expect(visa.querySelector("svg")).not.toBeNull();
    // And no row carries a two-digit ordinal.
    for (const a of container.querySelectorAll("nav a[href]"))
      expect(/^\d\d$/.test(a.textContent?.trim().slice(0, 2) ?? "")).toBe(
        false,
      );
    // The portal badge keeps its own copper, not the rail's --nav-rule.
    const billing = screen.getByRole("link", { name: /Billing/ });
    expect(billing.innerHTML).toContain("text-[var(--bz-copper)]");
    expect(billing.innerHTML).not.toContain("--nav-rule");
    // The portal group label keeps the portal's own type, not the rail's.
    expect(screen.getByText("Services").className).toContain(
      "text-[var(--tx-secondary)]",
    );
  });

  it("the active row takes the copper rule and the active wash", () => {
    render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={[
          {
            items: [
              { title: "Dashboard", href: "/dashboard", icon: "Home" },
              { title: "Clients", href: "/clients", icon: "Home" },
            ],
          },
        ]}
      />,
    );
    const active = screen.getByRole("link", { name: "Dashboard" });
    expect(active.className).toContain("bg-[var(--nav-active-wash)]");
    expect(active.className).toContain("border-[var(--nav-rule)]");
  });

  it("an inactive row takes neither the rule nor the wash (innocence)", () => {
    render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={[
          {
            items: [
              { title: "Dashboard", href: "/dashboard", icon: "Home" },
              { title: "Clients", href: "/clients", icon: "Home" },
            ],
          },
        ]}
      />,
    );
    const inactive = screen.getByRole("link", { name: "Clients" });
    // Split into exact class tokens: a substring check would also match the
    // legitimate hover:bg-[var(--nav-active-wash)] class every inactive row
    // carries, which is not the same as the wash applying at rest.
    const classes = inactive.className.split(/\s+/);
    expect(classes).not.toContain("bg-[var(--nav-active-wash)]");
    expect(classes).not.toContain("border-[var(--nav-rule)]");
  });

  it("an external item carries the visible arrow and the hidden new-tab text", () => {
    render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={[
          {
            items: [
              {
                title: "Knowledge",
                href: "https://knowledge.balizero.com",
                icon: "BookOpen",
                external: true,
              },
              { title: "Dashboard", href: "/dashboard", icon: "Home" },
            ],
          },
        ]}
      />,
    );
    const external = screen.getByRole("link", { name: /Knowledge/ });
    // Both this row and "Dashboard" below carry an aria-hidden ordinal glyph
    // too, so the arrow is picked out by its own text, not by "first
    // aria-hidden node".
    const arrow = Array.from(
      external.querySelectorAll('[aria-hidden="true"]'),
    ).find((el) => el.textContent === "↗");
    expect(arrow).toBeDefined();
    expect(external.querySelector(".sr-only")?.textContent).toContain(
      "opens in a new tab",
    );
  });

  it("an internal item carries neither the arrow nor the hidden text (innocence)", () => {
    render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={[
          {
            items: [
              {
                title: "Knowledge",
                href: "https://knowledge.balizero.com",
                icon: "BookOpen",
                external: true,
              },
              { title: "Dashboard", href: "/dashboard", icon: "Home" },
            ],
          },
        ]}
      />,
    );
    const internal = screen.getByRole("link", { name: "Dashboard" });
    // Dashboard still carries its own aria-hidden ordinal glyph (it is not
    // ownerOnly) — the innocence claim is specifically about the arrow.
    const arrow = Array.from(
      internal.querySelectorAll('[aria-hidden="true"]'),
    ).find((el) => el.textContent === "↗");
    expect(arrow).toBeUndefined();
    expect(internal.querySelector(".sr-only")).toBeNull();
  });

  it("the workspace rail paints var(--nav-rail-bg)", () => {
    const { container } = render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={[
          { items: [{ title: "Dashboard", href: "/dashboard", icon: "Home" }] },
        ]}
      />,
    );
    expect(container.querySelector("aside")?.className).toContain(
      "bg-[var(--nav-rail-bg)]",
    );
  });

  it("the portal rail still paints var(--bz-base), proving the portal branch was not dragged along (innocence)", () => {
    const { container } = render(
      <AppSidebar
        user={{ name: "Portal User", email: "portal@example.test" }}
        onLogout={() => undefined}
        isPortal
        navigationConfig={[
          { items: [{ title: "Dashboard", href: "/portal", icon: "Home" }] },
        ]}
      />,
    );
    const asideClassName = container.querySelector("aside")?.className ?? "";
    expect(asideClassName).toContain("bg-[var(--bz-base)]");
    expect(asideClassName).not.toContain("nav-rail-bg");
  });
});

describe("AppSidebar workspace logo (kita visual refresh)", () => {
  it("uses the homepage Bali Zero logo asset in the workspace rail", () => {
    render(
      <AppSidebar
        user={{ name: "Test", email: "t@example.test" }}
        onLogout={() => undefined}
      />,
    );
    const link = screen.getByRole("link", {
      name: "Bali Zero — workspace home",
    });
    expect(link).toHaveAttribute("href", "/dashboard");
    const img = link.querySelector("img");
    expect(img).not.toBeNull();
    expect(img!.getAttribute("src") ?? "").toContain("logo.webp");
    expect(img!.getAttribute("src") ?? "").not.toContain("balizero-logo-clean");
  });
});

describe("AppSidebar accounting entry", () => {
  const renderSidebar = (email = "member@example.test") =>
    render(
      <AppSidebar
        user={{ name: "Member", email }}
        onLogout={() => undefined}
        navigationConfig={navigation}
      />,
    );

  it("an accounting admin sees Accounting under COMPANY, linking /accounting", async () => {
    mockedGetCapabilities.mockResolvedValue(capabilities(true));
    const { container } = renderSidebar();
    const link = await screen.findByRole("link", { name: "Accounting" });
    expect(link).toHaveAttribute("href", "/accounting");
    const text = container.textContent ?? "";
    expect(text.indexOf("COMPANY")).toBeLessThan(text.indexOf("Accounting"));
    expect(text.indexOf("Accounting")).toBeLessThan(text.indexOf("WORKSPACE"));
  });

  it("someone who is not an accounting admin has no Accounting link", async () => {
    renderSidebar();
    await waitFor(() => expect(mockedGetCapabilities).toHaveBeenCalled());
    expect(
      screen.queryByRole("link", { name: "Accounting" }),
    ).not.toBeInTheDocument();
  });

  it("before the capabilities answer there is no Accounting link", () => {
    mockedGetCapabilities.mockReturnValue(new Promise(() => undefined));
    renderSidebar();
    expect(
      screen.queryByRole("link", { name: "Accounting" }),
    ).not.toBeInTheDocument();
  });

  it("when the capabilities request fails there is no Accounting link", async () => {
    mockedGetCapabilities.mockRejectedValue(new Error("boom"));
    renderSidebar();
    await waitFor(() => expect(mockedGetCapabilities).toHaveBeenCalled());
    await Promise.resolve();
    expect(
      screen.queryByRole("link", { name: "Accounting" }),
    ).not.toBeInTheDocument();
  });

  describe("the owner", () => {
    const OWNER = "zero@balizero.com";
    const states: [string, () => void][] = [
      [
        "pending",
        () =>
          mockedGetCapabilities.mockReturnValue(new Promise(() => undefined)),
      ],
      [
        "answered false",
        () => mockedGetCapabilities.mockResolvedValue(capabilities(false)),
      ],
      [
        "rejected",
        () => mockedGetCapabilities.mockRejectedValue(new Error("boom")),
      ],
    ];

    it.each(states)(
      "sees Accounting under COMPANY from the first render, capabilities %s",
      async (_name, arrange) => {
        arrange();
        const { container } = renderSidebar(OWNER);
        const link = screen.getByRole("link", { name: "Accounting" });
        expect(link).toHaveAttribute("href", "/accounting");
        const text = container.textContent ?? "";
        expect(text.indexOf("COMPANY")).toBeLessThan(
          text.indexOf("Accounting"),
        );
        expect(text.indexOf("Accounting")).toBeLessThan(
          text.indexOf("WORKSPACE"),
        );
        await Promise.resolve();
      },
    );

    it("is offered every item of the config, each exactly once", () => {
      const { container } = renderSidebar(OWNER);
      openAdminGroup();
      const rendered = [...container.querySelectorAll("nav a[href]")]
        .map(
          (a) =>
            `${a.textContent?.replace(/\s*↗.*$/, "")}|${a.getAttribute("href")}`,
        )
        .sort();
      const expected = navigation
        .flatMap((section) => section.items)
        .map((item) => `${item.title}|${item.href}`)
        .sort();
      expect(rendered).toEqual(expected);
      expect(rendered.filter((r) => r.endsWith("|/accounting"))).toHaveLength(
        1,
      );
    });
  });

  it("the client portal never asks for HR capabilities", () => {
    render(
      <AppSidebar
        user={{ name: "Portal User", email: "portal@example.test" }}
        onLogout={() => undefined}
        isPortal
        navigationConfig={[
          { items: [{ title: "Home", href: "/portal", icon: "Home" }] },
        ]}
      />,
    );
    expect(mockedGetCapabilities).not.toHaveBeenCalled();
  });
});

describe("AppSidebar per-member rail", () => {
  const hrefs = (email: string, role?: string) => {
    const { container, unmount } = render(
      <AppSidebar
        user={{ name: "Member", email, role }}
        onLogout={() => undefined}
        navigationConfig={navigation}
      />,
    );
    openAdminGroup();
    const list = [...container.querySelectorAll("nav a[href]")].map((a) =>
      a.getAttribute("href"),
    );
    const text = container.textContent ?? "";
    unmount();
    return { list, text };
  };

  const EVERYONE = [
    "/dashboard",
    "/review",
    "/clients",
    "/process",
    "/renewals",
    "/messages",
    "/bot",
    "/privacy-requests",
    "/partners",
    "https://knowledge.balizero.com",
    "https://mail.zoho.com/zm/",
    "/hr",
    "/panduan",
    "/settings",
  ];

  it("a plain member is offered the common items and nothing else", () => {
    const { list, text } = hrefs("member@example.test", "Junior Consultant");
    expect(list).toEqual(EVERYONE);
    // Sections left empty are not rendered at all.
    expect(text).not.toContain("COMPLIANCE");
    expect(text).not.toContain("ADMIN");
    // COMPANY is down to Partners alone: the row stays, its title does not.
    expect(text).not.toContain("COMPANY");
  });

  it("a staff viewer the backend admits to LKPM is offered LKPM", () => {
    expect(hrefs("ari.firda@balizero.com", "Team Leader").list).toContain(
      "/lkpm",
    );
  });

  it("an LKPM assignee gets LKPM on top of the common items, and no Obligations", () => {
    const { list } = hrefs("kadek.tax@balizero.com", "Tax Lead");
    expect(list).toEqual([
      ...EVERYONE.slice(0, EVERYONE.indexOf("/bot") + 1),
      "/lkpm",
      ...EVERYONE.slice(EVERYONE.indexOf("/bot") + 1),
    ]);
  });

  it("the Intelligence Center goes to the named member and not to a peer", () => {
    expect(hrefs("damar@balizero.com", "Junior Consultant").list).toContain(
      "/intelligence",
    );
    expect(hrefs("vino@balizero.com", "Junior Consultant").list).not.toContain(
      "/intelligence",
    );
  });

  it.each([
    ["an admin email", "subhi@balizero.com", "AI"],
    ["an admin job title", "someone@example.test", "CEO"],
  ])("%s is offered the admin items, last on the rail", (_n, email, role) => {
    const { list } = hrefs(email, role);
    expect(list).toEqual(expect.arrayContaining(["/obligations", "/lkpm"]));
    expect(list).toContain("/intelligence");
    expect(list.slice(-5)).toEqual([
      "/second-home",
      "/garuda-voa",
      "/analytics/funnel",
      "/admin/team-activity",
      "/intelligence/analytics",
    ]);
  });
});

describe("AppSidebar collapsible ADMIN group", () => {
  const renderAdmin = () =>
    render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={navigation}
      />,
    );

  it("starts closed: the title is a button and no admin row is rendered", () => {
    renderAdmin();
    const toggle = screen.getByRole("button", { name: "ADMIN" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(
      screen.queryByRole("link", { name: "Second Home" }),
    ).not.toBeInTheDocument();
    // The rest of the rail is untouched by the fold.
    expect(screen.getByRole("link", { name: "Settings" })).toBeInTheDocument();
  });

  it("opens on click, shows its rows and remembers the choice", () => {
    const first = renderAdmin();
    fireEvent.click(screen.getByRole("button", { name: "ADMIN" }));
    expect(screen.getByRole("button", { name: "ADMIN" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(
      screen.getByRole("link", { name: "Second Home" }),
    ).toBeInTheDocument();
    first.unmount();

    // A fresh mount reads the remembered state.
    renderAdmin();
    return waitFor(() =>
      expect(
        screen.getByRole("link", { name: "Second Home" }),
      ).toBeInTheDocument(),
    );
  });

  it("closes again on a second click", () => {
    renderAdmin();
    const toggle = screen.getByRole("button", { name: "ADMIN" });
    fireEvent.click(toggle);
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(
      screen.queryByRole("link", { name: "Second Home" }),
    ).not.toBeInTheDocument();
  });

  it.each([
    ["null", "null"],
    ["an array", "[true]"],
    ["a bare string", '"open"'],
    ["text that is not JSON", "{oops"],
  ])(
    "ignores a remembered value that is %s and still renders",
    async (_n, raw) => {
      window.localStorage.setItem("kita.rail.open-groups", raw);
      renderAdmin();
      await waitFor(() =>
        expect(screen.getByRole("button", { name: "ADMIN" })).toHaveAttribute(
          "aria-expanded",
          "false",
        ),
      );
      fireEvent.click(screen.getByRole("button", { name: "ADMIN" }));
      expect(
        screen.getByRole("link", { name: "Second Home" }),
      ).toBeInTheDocument();
    },
  );

  it("a collapsible group down to one row is a plain row, with no title and no button", () => {
    render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={[
          {
            title: "SOLO",
            collapsible: true,
            items: [{ title: "Only", href: "/only" }],
          },
        ]}
      />,
    );
    expect(screen.getByRole("link", { name: "Only" })).toBeInTheDocument();
    expect(screen.queryByText("SOLO")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "SOLO" })).toBeNull();
  });

  it("an untitled workspace group gets no title gap", () => {
    const { container } = render(
      <AppSidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={[{ items: [{ title: "Only", href: "/only" }] }]}
      />,
    );
    const group = container.querySelector("nav > div");
    expect(group?.firstElementChild?.tagName).toBe("A");
  });

  it("a non-admin has no ADMIN button at all (innocence)", () => {
    render(
      <AppSidebar
        user={{ name: "Member", email: "member@example.test" }}
        onLogout={() => undefined}
        navigationConfig={navigation}
      />,
    );
    expect(
      screen.queryByRole("button", { name: "ADMIN" }),
    ).not.toBeInTheDocument();
  });
});

describe("AppSidebar active row on nested routes", () => {
  it("marks only the longest matching item", async () => {
    vi.resetModules();
    vi.doMock("next/navigation", () => ({
      usePathname: () => "/intelligence/analytics",
    }));
    const { AppSidebar: Sidebar } = await import("./AppSidebar");
    render(
      <Sidebar
        user={{ name: "Zero", email: "zero@balizero.com" }}
        onLogout={() => undefined}
        navigationConfig={navigation}
      />,
    );
    // The group holding the current page is open without any click.
    expect(screen.getByRole("button", { name: "ADMIN" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    const classes = (name: string) =>
      screen.getByRole("link", { name }).className.split(/\s+/);
    expect(classes("Intelligence Analytics")).toContain(
      "border-[var(--nav-rule)]",
    );
    expect(classes("Intelligence Center")).not.toContain(
      "border-[var(--nav-rule)]",
    );
    vi.doUnmock("next/navigation");
  });
});
