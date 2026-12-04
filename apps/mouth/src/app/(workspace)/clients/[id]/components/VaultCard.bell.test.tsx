import React from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { VaultCard } from "./VaultCard";
import { TeamPortalMessageAlerts } from "@/components/workspace/TeamPortalMessageAlerts";

vi.mock("@/lib/api", () => ({
  api: {
    getUserProfile: () => ({ id: "synthetic-user" }),
    crm: {
      getPortalStatus: vi.fn().mockResolvedValue({
        has_portal_access: true,
        portal_email: "sample.client@example.test",
        last_login: "2026-11-01T02:00:00Z",
      }),
      sendPortalInvite: vi.fn(),
      getPortalMessages: vi.fn().mockResolvedValue({ messages: [] }),
      markPortalMessageRead: vi.fn().mockResolvedValue(undefined),
      sendPortalMessage: vi.fn(),
      getPortalUnreadCount: vi.fn().mockResolvedValue({
        total_unread: 4,
        by_client: [
          { client_id: 42, client_name: "Synthetic Client", unread_count: 3 },
          { client_id: 7, client_name: "Synthetic Seven", unread_count: 1 },
        ],
      }),
    },
  },
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

// Next.js <Link> as the App Router runs it: the link's own onClick first, then,
// for a plain click it did not prevent, a soft navigation through
// history.pushState. pushState never fires "hashchange", so a link that only
// adds #portal-messages to the page already open reaches the card silently.
vi.mock("next/link", () => ({
  default: ({
    href,
    onClick,
    prefetch: _prefetch,
    ...rest
  }: React.AnchorHTMLAttributes<HTMLAnchorElement> & {
    href: string;
    prefetch?: boolean;
  }) => (
    <a
      href={href}
      {...rest}
      onClick={(event) => {
        onClick?.(event);
        const modified =
          event.metaKey || event.ctrlKey || event.shiftKey || event.altKey;
        if (event.defaultPrevented || modified || event.button !== 0) return;
        event.preventDefault();
        window.history.pushState({ __NA: true }, "", href);
      }}
    />
  ),
}));

const hashchanges = vi.fn();

function mountDesk() {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <TeamPortalMessageAlerts />
      <VaultCard clientId={42} clientName="Sample Client" />
    </QueryClientProvider>,
  );
}

async function openBell() {
  fireEvent.click(
    await screen.findByRole("button", { name: "4 unread client messages" }),
  );
}

beforeEach(() => {
  window.history.replaceState(null, "", "/clients/42?tab=overview");
  window.addEventListener("hashchange", hashchanges);
});

afterEach(() => {
  window.removeEventListener("hashchange", hashchanges);
  hashchanges.mockClear();
  window.history.replaceState(null, "", "/");
});

describe("VaultCard — the team alert bell on the client's own open overview", () => {
  it("GUILT (3 Dec): the bell opens the whole thread with no hashchange event", async () => {
    mountDesk();
    const card = screen.getByTestId("vault-card");
    const thread = await within(card).findByTestId("portal-thread");
    const toggle = within(card).getByRole("button", { name: "Open messages" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");

    await openBell();
    fireEvent.click(screen.getByRole("link", { name: /Synthetic Client/ }));

    // the navigation the router does: hash on the URL, no hashchange event
    expect(window.location.hash).toBe("#portal-messages");
    expect(hashchanges).not.toHaveBeenCalled();
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(thread.className).toContain("max-h-[70vh]");
  });

  it("control: the bell's link to another client leaves this card on the preview", async () => {
    mountDesk();
    const card = screen.getByTestId("vault-card");
    const thread = await within(card).findByTestId("portal-thread");

    await openBell();
    fireEvent.click(screen.getByRole("link", { name: /Synthetic Seven/ }));

    expect(window.location.pathname).toBe("/clients/7");
    expect(
      within(card).getByRole("button", { name: "Open messages" }),
    ).toHaveAttribute("aria-expanded", "false");
    expect(thread.className).toContain("max-h-[300px]");
  });

  it("control: a cmd-click opens a new tab and leaves this tab's card alone", async () => {
    mountDesk();
    const card = screen.getByTestId("vault-card");
    const thread = await within(card).findByTestId("portal-thread");

    await openBell();
    fireEvent.click(screen.getByRole("link", { name: /Synthetic Client/ }), {
      metaKey: true,
    });

    expect(window.location.hash).toBe("");
    expect(
      within(card).getByRole("button", { name: "Open messages" }),
    ).toHaveAttribute("aria-expanded", "false");
    expect(thread.className).toContain("max-h-[300px]");
  });
});
