import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";
import { TimelineItem } from "./TimelineItem";
import type { TimelineEntry } from "@/lib/api/types/timeline.types";
import {
  BROWSER_ZONES,
  asBrowserIn,
} from "@/app/(workspace)/clients/[id]/components/browserTimeZone.testutil";

let mockLang = "en";
vi.mock("@/hooks/useLanguage", () => ({
  useLanguage: () => ({ language: mockLang }),
}));

const baseEntry: TimelineEntry = {
  id: "t1",
  type: "message",
  occurredAt: new Date().toISOString(),
  title: "Test entry",
  description: "Something happened",
};

describe("TimelineItem (SAETTA-R19P · concept-F spine)", () => {
  it("gives team events a hollow slate dot", () => {
    const { container } = render(
      <TimelineItem entry={baseEntry} isLast={false} />,
    );
    expect(container.innerHTML).toContain("border-[var(--state-info)]");
    expect(container.innerHTML).toContain("bg-[var(--bz-base)]");
    expect(container.innerHTML).not.toContain("crystal-stat-card");
  });

  it("gives client uploads a filled copper dot", () => {
    const entry: TimelineEntry = { ...baseEntry, id: "t2", type: "document" };
    const { container } = render(<TimelineItem entry={entry} isLast={false} />);
    expect(container.innerHTML).toContain("bg-[var(--bz-copper)]");
  });

  it("gives a message the client sent a filled copper dot", () => {
    const entry: TimelineEntry = {
      ...baseEntry,
      id: "t3",
      status: "client_to_team",
    };
    const { container } = render(<TimelineItem entry={entry} isLast={false} />);
    expect(container.innerHTML).toContain("bg-[var(--bz-copper)]");
  });

  it("reads the backend timeline direction: received shows Reply, sent gets the client dot", () => {
    const received: TimelineEntry = {
      ...baseEntry,
      id: "t-received",
      status: "received",
    };
    const { container: receivedBox } = render(
      <TimelineItem entry={received} isLast={false} />,
    );
    expect(screen.getByText("Reply")).toBeInTheDocument();
    expect(receivedBox.innerHTML).toContain("border-[var(--state-info)]");
    expect(receivedBox.innerHTML).not.toContain("bg-[var(--bz-copper)]");

    const sent: TimelineEntry = { ...baseEntry, id: "t-sent", status: "sent" };
    const { container: sentBox } = render(
      <TimelineItem entry={sent} isLast={false} />,
    );
    expect(sentBox.innerHTML).toContain("bg-[var(--bz-copper)]");
    expect(sentBox.textContent).not.toContain("Reply");
  });

  it("keeps deadlines on the spine without any danger fill", () => {
    const entry: TimelineEntry = { ...baseEntry, id: "t4", type: "deadline" };
    const { container } = render(<TimelineItem entry={entry} isLast={false} />);
    expect(container.innerHTML).not.toContain("var(--state-danger)");
    expect(screen.getByText("Test entry")).toBeInTheDocument();
  });

  it("marks a future entry with the word Upcoming, not a warning fill", () => {
    const entry: TimelineEntry = {
      ...baseEntry,
      id: "t5",
      type: "document",
      isFuture: true,
      occurredAt: new Date(Date.now() + 5 * 86400000).toISOString(),
    };
    const { container } = render(<TimelineItem entry={entry} isLast={false} />);
    expect(screen.getByText(/Upcoming/)).toBeInTheDocument();
    expect(container.innerHTML).not.toContain("var(--state-warning)");
  });

  it("reply link uses the daylight copper text step (AA small text)", () => {
    const entry: TimelineEntry = {
      ...baseEntry,
      id: "t6",
      type: "message",
      status: "team_to_client",
    };
    render(<TimelineItem entry={entry} isLast={false} />);
    const reply = screen.getByText("Reply").closest("button");
    expect(reply).not.toBeNull();
    expect(reply?.className).toContain("text-[var(--bz-copper-text)]");
    expect(reply?.className).not.toContain("hover:text-white");
    expect(reply?.className).toContain("hover:text-[var(--tx-pure)]");
  });

  it("keeps the relative day as quiet text, not a coloured chip", () => {
    const today: TimelineEntry = { ...baseEntry, id: "t7" };
    // The entry was made when the file loaded: read it at that same moment.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(today.occurredAt));
    const { container } = render(<TimelineItem entry={today} isLast={false} />);
    vi.useRealTimers();
    expect(screen.getByText(/Today/)).toBeInTheDocument();
    expect(container.innerHTML).not.toContain("var(--state-success)");
    expect(container.innerHTML).not.toContain("text-amber-400");
  });

  it("shows a pre-DAI-217 profile notification as the system label with field names", () => {
    const entry: TimelineEntry = {
      ...baseEntry,
      id: "t-legacy",
      title: "Profile updated",
      description: "Your profile has been updated: status, visa expiry.",
    };
    render(<TimelineItem entry={entry} isLast={false} />);
    expect(screen.getByRole("heading", { level: 3 })).toHaveTextContent(
      "Profile updated",
    );
    expect(screen.getByText("Status, Visa expiry.")).toBeInTheDocument();
    expect(screen.queryByText(/updated: status/)).toBeNull();
  });

  it("keeps the current profile notification text as it is", () => {
    const entry: TimelineEntry = {
      ...baseEntry,
      id: "t-new",
      title: "Profile updated",
      description: "Your profile has been updated. Status: Active.",
    };
    render(<TimelineItem entry={entry} isLast={false} />);
    expect(
      screen.getByText("Your profile has been updated. Status: Active."),
    ).toBeInTheDocument();
  });

  describe("deadline entries (WITA day basis, backend isFuture not trusted)", () => {
    beforeEach(() => {
      vi.useFakeTimers();
      vi.setSystemTime(new Date("2026-12-10T04:00:00Z"));
      mockLang = "en";
    });
    afterEach(() => vi.useRealTimers());

    const deadline = (occurredAt: string, description: string): TimelineEntry =>
      ({
        ...baseEntry,
        id: "deadline-pph-21",
        type: "deadline",
        title: "Monthly return",
        occurredAt,
        description,
        isFuture: true,
      }) as TimelineEntry;

    it("past deadline: no Upcoming, no negative number, overdue words", () => {
      const { container } = render(
        <TimelineItem
          entry={deadline("2026-12-05T00:00:00+00:00", "Due in -5 days")}
          isLast={false}
        />,
      );
      const text = container.textContent ?? "";
      expect(text).not.toContain("Upcoming");
      expect(text).not.toContain("ago");
      expect(text).not.toMatch(/-\d/);
      expect(text).toContain("Overdue by 5 days");
    });

    it("past by one day is singular", () => {
      render(
        <TimelineItem
          entry={deadline("2026-12-09T00:00:00+00:00", "Due in -1 days")}
          isLast={false}
        />,
      );
      expect(screen.getByText("Overdue by 1 day")).toBeInTheDocument();
    });

    it("today: Due today and no Upcoming", () => {
      const { container } = render(
        <TimelineItem
          entry={deadline("2026-12-10T00:00:00+00:00", "Due in 0 days")}
          isLast={false}
        />,
      );
      expect(screen.getByText("Due today")).toBeInTheDocument();
      expect(container.textContent).not.toContain("Upcoming");
    });

    it("22:00 WITA on the due day is still Due today", () => {
      vi.setSystemTime(new Date("2026-12-10T14:00:00Z"));
      render(
        <TimelineItem
          entry={deadline("2026-12-10T00:00:00+00:00", "x")}
          isLast={false}
        />,
      );
      expect(screen.getByText("Due today")).toBeInTheDocument();
    });

    it("future: Upcoming and Due in N days", () => {
      const { container } = render(
        <TimelineItem
          entry={deadline("2026-12-13T00:00:00+00:00", "ignored")}
          isLast={false}
        />,
      );
      expect(container.textContent).toContain("Upcoming");
      expect(screen.getByText("Due in 3 days")).toBeInTheDocument();
    });

    it("tomorrow is singular", () => {
      render(
        <TimelineItem
          entry={deadline("2026-12-11T00:00:00+00:00", "x")}
          isLast={false}
        />,
      );
      expect(screen.getByText("Due in 1 day")).toBeInTheDocument();
    });

    it("a persisted event typed deadline keeps its copy and relative pill", () => {
      const { container } = render(
        <TimelineItem
          entry={
            {
              ...baseEntry,
              id: "event-42",
              type: "deadline",
              title: "Invoice sent",
              description: "Invoice INV-SYN-0001",
              occurredAt: "2026-12-09T04:00:00Z",
            } as TimelineEntry
          }
          isLast={false}
        />,
      );
      const text = container.textContent ?? "";
      expect(text).toContain("Invoice INV-SYN-0001");
      expect(text).toContain("1d ago");
      expect(text).not.toContain("Overdue");
      expect(text).not.toContain("Upcoming");
    });

    it("a future persisted appointment keeps its description and is Upcoming", () => {
      const { container } = render(
        <TimelineItem
          entry={
            {
              ...baseEntry,
              id: "event-7",
              type: "deadline",
              title: "Meeting",
              description: "Office visit",
              occurredAt: "2026-12-13T04:00:00Z",
            } as TimelineEntry
          }
          isLast={false}
        />,
      );
      expect(container.textContent).toContain("Office visit");
      expect(container.textContent).toContain("Upcoming");
    });

    it("it and id: localised date next to the English phrase", () => {
      mockLang = "it";
      const it = render(
        <TimelineItem
          entry={deadline("2026-12-07T00:00:00+00:00", "Due in -3 days")}
          isLast={false}
        />,
      );
      expect(it.container.textContent).toMatch(/dic/);
      expect(it.container.textContent).toContain("Overdue by 3 days");
      expect(it.container.textContent).not.toMatch(/-\d/);
      it.unmount();
      mockLang = "id";
      const id = render(
        <TimelineItem
          entry={deadline("2026-12-07T00:00:00+00:00", "Due in -3 days")}
          isLast={false}
        />,
      );
      expect(id.container.textContent).toMatch(/Des/);
      expect(id.container.textContent).toContain("Overdue by 3 days");
    });

    it("a past non-deadline entry never says Upcoming even if isFuture is true", () => {
      const entry: TimelineEntry = {
        ...baseEntry,
        id: "p1",
        type: "document",
        isFuture: true,
        occurredAt: "2026-12-05T00:00:00+00:00",
      };
      const { container } = render(
        <TimelineItem entry={entry} isLast={false} />,
      );
      expect(container.textContent).not.toContain("Upcoming");
      expect(container.textContent).toContain("5d ago");
    });
  });
});

describe("a due day and an hour", () => {
  const midnight = "2027-01-01T00:00:00+00:00";
  const heading = (entry: TimelineEntry, tz: string) =>
    asBrowserIn(
      tz,
      () => render(<TimelineItem entry={entry} isLast />).container,
    ).querySelector("[title]");

  it.each(BROWSER_ZONES)("writes the due day of a tax in %s", (tz) => {
    const line = heading(
      {
        ...baseEntry,
        id: "deadline-1",
        type: "deadline",
        occurredAt: midnight,
      },
      tz,
    );
    expect(line).toHaveTextContent(/^Jan 1(?!\d)/);
    expect(line).toHaveAttribute("title", "Friday, January 1, 2027");
  });

  it.each([
    ["a message", { ...baseEntry, occurredAt: midnight }],
    [
      "a stored deadline event",
      {
        ...baseEntry,
        id: "event-1",
        type: "deadline" as const,
        occurredAt: midnight,
      },
    ],
  ])(
    "writes %s of the same midnight at the reader's hour",
    (_name, message) => {
      expect(heading(message, "America/Los_Angeles")).toHaveAttribute(
        "title",
        "Thursday, December 31, 2026",
      );
      expect(heading(message, "Asia/Makassar")).toHaveAttribute(
        "title",
        "Friday, January 1, 2027",
      );
    },
  );
});
