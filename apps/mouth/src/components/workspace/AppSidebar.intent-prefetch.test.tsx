import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getCapabilities } from "@/lib/api/hr/hr";
import { AppSidebar } from "./AppSidebar";
import {
  RAIL_INTENT_DELAY_MS,
  resetRailIntentPrefetch,
} from "./useRailIntentPrefetch";
import type { NavSection } from "@/types/navigation";

// Same Link stand-in as AppSidebar.test.tsx: an <a> that keeps every handler
// and shows whether speculative prefetch was turned off.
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

const RAIL: NavSection[] = [
  {
    items: [
      { title: "Dashboard", href: "/dashboard" },
      { title: "Clients", href: "/clients" },
      { title: "Process", href: "/process" },
      { title: "Partners", href: "/partners" },
      {
        title: "Knowledge",
        href: "https://knowledge.balizero.com",
        external: true,
      },
    ],
  },
];

const prefetch = vi.fn();

const renderRail = (extra: { isPortal?: boolean } = {}) =>
  render(
    <AppSidebar
      user={{ name: "Zero", email: "member@example.test" }}
      onLogout={() => undefined}
      navigationConfig={RAIL}
      prefetchRoute={prefetch}
      {...extra}
    />,
  );

const wait = (ms: number) =>
  act(() => {
    vi.advanceTimersByTime(ms);
  });

beforeEach(() => {
  vi.useFakeTimers();
  resetRailIntentPrefetch();
  prefetch.mockReset();
  // Never answers: the rail's own capability read stays out of the way.
  vi.mocked(getCapabilities).mockReturnValue(new Promise(() => undefined));
});

afterEach(() => {
  vi.useRealTimers();
});

describe("AppSidebar intent prefetch", () => {
  it("prefetches nothing on render: the links keep prefetch={false}", () => {
    renderRail();
    wait(RAIL_INTENT_DELAY_MS * 5);
    expect(prefetch).not.toHaveBeenCalled();
    expect(screen.getByRole("link", { name: "Clients" })).toHaveAttribute(
      "data-prefetch",
      "false",
    );
  });

  it("a pointer that rests past the delay prefetches the href once", () => {
    renderRail();
    fireEvent.pointerEnter(screen.getByRole("link", { name: "Clients" }));
    wait(RAIL_INTENT_DELAY_MS);
    expect(prefetch).toHaveBeenCalledTimes(1);
    expect(prefetch).toHaveBeenCalledWith("/clients");
  });

  it("a pointer that leaves before the delay prefetches nothing", () => {
    renderRail();
    const clients = screen.getByRole("link", { name: "Clients" });
    fireEvent.pointerEnter(clients);
    wait(RAIL_INTENT_DELAY_MS - 1);
    fireEvent.pointerLeave(clients);
    wait(RAIL_INTENT_DELAY_MS * 5);
    expect(prefetch).not.toHaveBeenCalled();
  });

  it("hovering the same row again does not prefetch it a second time", () => {
    renderRail();
    const clients = screen.getByRole("link", { name: "Clients" });
    for (let i = 0; i < 3; i++) {
      fireEvent.pointerEnter(clients);
      wait(RAIL_INTENT_DELAY_MS);
      fireEvent.pointerLeave(clients);
    }
    expect(prefetch).toHaveBeenCalledTimes(1);
  });

  it("remembers across a remount, as the mobile drawer does", () => {
    const first = renderRail();
    fireEvent.pointerEnter(screen.getByRole("link", { name: "Clients" }));
    wait(RAIL_INTENT_DELAY_MS);
    first.unmount();
    renderRail();
    fireEvent.pointerEnter(screen.getByRole("link", { name: "Clients" }));
    wait(RAIL_INTENT_DELAY_MS);
    expect(prefetch).toHaveBeenCalledTimes(1);
  });

  it("a sweep down the rail prefetches only the row the pointer stops on", () => {
    renderRail();
    const names = ["Clients", "Process", "Partners"];
    for (const name of names) {
      const row = screen.getByRole("link", { name });
      fireEvent.pointerEnter(row);
      wait(20);
      fireEvent.pointerLeave(row);
    }
    expect(prefetch).not.toHaveBeenCalled();
    fireEvent.pointerEnter(screen.getByRole("link", { name: "Partners" }));
    wait(RAIL_INTENT_DELAY_MS);
    expect(prefetch).toHaveBeenCalledTimes(1);
    expect(prefetch).toHaveBeenCalledWith("/partners");
  });

  it("keyboard focus that stays prefetches; focus that moves on does not", () => {
    renderRail();
    const process = screen.getByRole("link", { name: "Process" });
    fireEvent.focus(process);
    wait(RAIL_INTENT_DELAY_MS - 1);
    fireEvent.blur(process);
    wait(RAIL_INTENT_DELAY_MS);
    expect(prefetch).not.toHaveBeenCalled();
    fireEvent.focus(process);
    wait(RAIL_INTENT_DELAY_MS);
    expect(prefetch).toHaveBeenCalledTimes(1);
    expect(prefetch).toHaveBeenCalledWith("/process");
  });

  it("never prefetches an external link", () => {
    renderRail();
    const external = screen.getByRole("link", { name: /Knowledge/ });
    fireEvent.pointerEnter(external);
    fireEvent.focus(external);
    wait(RAIL_INTENT_DELAY_MS * 5);
    expect(prefetch).not.toHaveBeenCalled();
  });

  it("does not prefetch the page already open", () => {
    renderRail();
    fireEvent.pointerEnter(screen.getByRole("link", { name: "Dashboard" }));
    wait(RAIL_INTENT_DELAY_MS * 5);
    expect(prefetch).not.toHaveBeenCalled();
  });

  it("a rail unmounted before the delay leaves no prefetch behind", () => {
    const { unmount } = renderRail();
    fireEvent.pointerEnter(screen.getByRole("link", { name: "Clients" }));
    unmount();
    wait(RAIL_INTENT_DELAY_MS * 5);
    expect(prefetch).not.toHaveBeenCalled();
  });

  it("the portal rail never prefetches, even when handed a prefetch", () => {
    render(
      <AppSidebar
        user={{ name: "Portal User", email: "portal@example.test" }}
        onLogout={() => undefined}
        isPortal
        navigationConfig={[
          {
            items: [
              { title: "Home", href: "/portal", icon: "Home" },
              { title: "Processes", href: "/portal/process", icon: "Home" },
            ],
          },
        ]}
        prefetchRoute={prefetch}
      />,
    );
    const row = screen.getByRole("link", { name: "Processes" });
    fireEvent.pointerEnter(row);
    fireEvent.focus(row);
    wait(RAIL_INTENT_DELAY_MS * 5);
    expect(prefetch).not.toHaveBeenCalled();
  });

  it("a rail handed no prefetch (gate not cleared) prefetches nothing", () => {
    render(
      <AppSidebar
        user={{ name: "Zero", email: "member@example.test" }}
        onLogout={() => undefined}
        navigationConfig={RAIL}
      />,
    );
    fireEvent.pointerEnter(screen.getByRole("link", { name: "Clients" }));
    wait(RAIL_INTENT_DELAY_MS * 5);
    expect(prefetch).not.toHaveBeenCalled();
  });
});
