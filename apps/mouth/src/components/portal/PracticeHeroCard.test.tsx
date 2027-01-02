import React from "react";
import { describe, it, expect, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { PracticeHeroCard, HandlerAvatar } from "./PracticeHeroCard";
import type { DashboardSummary } from "@/lib/api/portal/portal.types";

vi.mock("@/hooks/useLanguage", () => ({
  useLanguage: () => ({ language: "en" }),
}));

const READY_LKPM = {
  status: "ready" as const,
  history: [],
  retry: vi.fn(),
};

describe("PracticeHeroCard", () => {
  it("renders open practice status, next step, handler card, and direct upload links", () => {
    const onOpenMatter = vi.fn();
    const summary: DashboardSummary = {
      open_actions: [],
      open_practices: [
        {
          id: 1791,
          title: "New Company (PT PMA)",
          type: "company_pt_pma",
          category: "company",
          status: "waiting_documents",
          baton: "your_turn",
          progress: 30,
          pending_from_client: ["Passport copy"],
          missing_docs: [
            {
              slot_id: 11,
              document_type: "passport",
              document_label: "Passport copy",
              status: "pending",
              is_required: true,
            },
          ],
          handler: {
            name: "Handler Example",
            role: "Team Leader",
            avatar_url: "/static/team/example-avatar.jpg",
          },
          next_step_code: "upload_documents",
          next_step: "Upload the requested documents",
          filing: null,
          updated_at: "2027-01-02T00:00:00+00:00",
        },
        {
          id: 1792,
          title: "KITAS Renewal",
          type: "kitas_renewal",
          category: "visa",
          status: "on_process",
          baton: "our_turn",
          progress: 60,
          pending_from_client: [],
          missing_docs: [],
          handler: {
            name: "Advisor Example",
            role: "Consultant",
            avatar_url: null,
          },
          next_step_code: "team_working",
          next_step: "Your Bali Zero team is working on this",
          filing: null,
          updated_at: "2027-01-01T00:00:00+00:00",
        },
      ],
      case_officer: null,
      upcoming_deadlines: [],
      unread_messages: 0,
      not_read: [],
    };

    render(
      <QueryClientProvider client={new QueryClient()}>
        <PracticeHeroCard
          summary={summary}
          lkpm={READY_LKPM}
          retry={vi.fn()}
          retrying={false}
          onOpenMatter={onOpenMatter}
        />
      </QueryClientProvider>,
    );

    expect(screen.getByText("New Company (PT PMA)")).toBeInTheDocument();
    expect(
      screen.getByText("Upload the requested documents"),
    ).toBeInTheDocument();
    expect(screen.getByText("Handler Example")).toBeInTheDocument();
    expect(screen.getByText("Team Leader")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Message Handler/i }),
    ).toHaveAttribute("href", "/portal/messages?practice_id=1791");
    fireEvent.click(screen.getByRole("button", { name: /^Upload$/i }));
    const dialog = screen.getByRole("dialog", { name: "Passport copy" });
    expect(
      within(dialog).getByRole("link", { name: "Open full Vault" }),
    ).toHaveAttribute("href", "/portal/vault?practice=1791&type=passport");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Close upload sheet" }),
    );
    const secondRow = screen.getByText("KITAS Renewal").closest("button");
    expect(secondRow).not.toBeNull();
    expect(within(secondRow as HTMLElement).getByText("02")).toBeInTheDocument();
    expect(within(secondRow as HTMLElement).getByText(/Advisor/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open matter" }));
    expect(onOpenMatter).toHaveBeenCalledWith(1791);
  });

  it("falls back to initials when handler avatar fails to load", () => {
    render(
      <HandlerAvatar
        handler={{
          name: "Member Example",
          role: "Consultant",
          avatar_url: "/static/team/example-missing.jpg",
        }}
      />,
    );
    const img = screen.getByRole("img", { name: "Member Example" });
    fireEvent.error(img);
    expect(screen.getByText("ME")).toBeInTheDocument();
  });

  it("shows case officer inside All caught up when no open practices exist", () => {
    const summary: DashboardSummary = {
      open_actions: [],
      open_practices: [],
      case_officer: {
        name: "Officer Example",
        role: "Supervisor",
        avatar_url: null,
      },
      upcoming_deadlines: [],
      unread_messages: 0,
      not_read: [],
    };
    render(
      <PracticeHeroCard
        summary={summary}
        lkpm={READY_LKPM}
        retry={vi.fn()}
        retrying={false}
        onOpenMatter={vi.fn()}
      />,
    );
    expect(screen.getByText("All caught up")).toBeInTheDocument();
    expect(screen.getByText("Officer Example")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Message Officer/i }),
    ).toHaveAttribute("href", "/portal/messages");
  });

  it("renders open_practices failure honestly when listed in not_read", () => {
    render(
      <PracticeHeroCard
        summary={{
          open_actions: [],
          open_practices: [],
          upcoming_deadlines: [],
          unread_messages: 0,
          not_read: ["open_practices"],
        }}
        lkpm={READY_LKPM}
        retry={vi.fn()}
        retrying={false}
        onOpenMatter={vi.fn()}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "We could not check your open practices.",
    );
    expect(screen.queryByText("All caught up")).not.toBeInTheDocument();
  });

  it("falls back to legacy open_actions when open_practices is in not_read", () => {
    render(
      <PracticeHeroCard
        summary={{
          open_actions: [
            {
              id: 88,
              title: "KITAS Renewal",
              type: "kitas_renewal",
              status: "waiting_documents",
              pending_from_client: ["Passport copy"],
            },
          ],
          open_practices: [],
          upcoming_deadlines: [],
          unread_messages: 0,
          not_read: ["open_practices"],
        }}
        lkpm={READY_LKPM}
        retry={vi.fn()}
        retrying={false}
        onOpenMatter={vi.fn()}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "We could not check your open practices.",
    );
    expect(screen.getByText("KITAS Renewal")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Open matter" }),
    ).toBeInTheDocument();
  });

  it("keeps optional missing_docs out of Still needed from you and Needs you", () => {
    render(
      <PracticeHeroCard
        summary={{
          open_actions: [],
          open_practices: [
            {
              id: 99,
              title: "Company Setup",
              type: "company_pt_pma",
              category: "company",
              status: "on_process",
              baton: "your_turn",
              progress: 60,
              pending_from_client: ["Optional ID Photo"],
              missing_docs: [
                {
                  slot_id: 501,
                  document_type: "photo",
                  document_label: "Optional ID Photo",
                  status: "pending",
                  is_required: false,
                },
              ],
              handler: null,
              next_step_code: "upload_documents",
              next_step: "Upload the requested documents",
              filing: null,
              updated_at: "2027-01-02T00:00:00+00:00",
            },
          ],
          upcoming_deadlines: [],
          unread_messages: 0,
          not_read: [],
        }}
        lkpm={READY_LKPM}
        retry={vi.fn()}
        retrying={false}
        onOpenMatter={vi.fn()}
      />,
    );
    expect(screen.queryByText(/Still needed from you/i)).not.toBeInTheDocument();
    expect(screen.queryByText("Needs you")).not.toBeInTheDocument();
    expect(screen.getByText("In progress")).toBeInTheDocument();
    expect(screen.getByText(/Optional documents \(1\)/i)).toBeInTheDocument();
  });

  it("retries loading avatar when avatar_url changes after a failure", () => {
    const { rerender } = render(
      <HandlerAvatar
        handler={{
          name: "Member Example",
          role: "Consultant",
          avatar_url: "/static/team/example-bad.jpg",
        }}
      />,
    );
    fireEvent.error(screen.getByRole("img", { name: "Member Example" }));
    expect(screen.getByText("ME")).toBeInTheDocument();

    rerender(
      <HandlerAvatar
        handler={{
          name: "Member Example",
          role: "Consultant",
          avatar_url: "/static/team/example-good.jpg",
        }}
      />,
    );
    expect(
      screen.getByRole("img", { name: "Member Example" }),
    ).toHaveAttribute("src", "/static/team/example-good.jpg");
  });

  it("gives the standalone Export iCal link a 44px touch target", () => {
    render(
      <PracticeHeroCard
        summary={{
          open_actions: [],
          open_practices: [],
          upcoming_deadlines: [
            {
              id: "visa-1",
              label: "Stay permit",
              due_date: "2027-01-20",
              kind: "visa",
            },
          ],
          unread_messages: 0,
          not_read: [],
        }}
        lkpm={READY_LKPM}
        retry={vi.fn()}
        retrying={false}
        onOpenMatter={vi.fn()}
      />,
    );
    expect(screen.getByRole("link", { name: "Export iCal" }).className).toContain(
      "min-h-11",
    );
  });

  it("shows Action needed from you for voa_blocked when next_step is null", () => {
    render(
      <PracticeHeroCard
        summary={{
          open_actions: [],
          open_practices: [
            {
              id: 210,
              title: "VOA Extension",
              type: "visa_voa",
              category: "visa",
              status: "voa_blocked",
              baton: "your_turn",
              progress: 40,
              pending_from_client: [],
              missing_docs: [],
              handler: null,
              next_step_code: "voa_blocked",
              next_step: null,
              filing: null,
              updated_at: "2027-01-02T00:00:00+00:00",
            },
          ],
          upcoming_deadlines: [],
          unread_messages: 0,
          not_read: [],
        }}
        lkpm={READY_LKPM}
        retry={vi.fn()}
        retrying={false}
        onOpenMatter={vi.fn()}
      />,
    );
    expect(screen.getByText("Action needed from you.")).toBeInTheDocument();
    expect(
      screen.queryByText(/Invoice ready for your review/i),
    ).not.toBeInTheDocument();
  });
});
