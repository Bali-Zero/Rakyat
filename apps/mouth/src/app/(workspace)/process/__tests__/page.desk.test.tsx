/**
 * The Desk view of /process (V6b): open practices by whose turn it is.
 * Placeholder names only.
 */

import React from "react";
import {
  act,
  render,
  screen,
  waitFor,
  within,
  cleanup,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi, describe, it, expect, beforeEach, afterEach } from "vitest";
import { tokenFor } from "@/lib/auth/session-test-utils";
import PratichePage from "../page";
import { api } from "@/lib/api";
import { deskAgeTone } from "@/components/process/ProcessDesk";
import * as analytics from "@/lib/analytics";
import type {
  PracticeDesk,
  PracticeDeskRow,
} from "@/lib/types/practice-summary";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/process",
}));

vi.mock("@/lib/api", () => ({
  api: {
    getProfile: vi.fn(),
    isAdmin: vi.fn(),
    crm: {
      getPractices: vi.fn(),
      getPracticeTypesCatalog: vi.fn(),
      getPracticeDesk: vi.fn(),
      getRenewalReview: vi.fn(),
    },
  },
}));
vi.mock("@/lib/analytics");
vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({
    success: vi.fn(),
    error: vi.fn(),
    warning: vi.fn(),
    info: vi.fn(),
  }),
}));

const VIEW_KEY = "kita:process:viewMode";

function row(id: number, over: Partial<PracticeDeskRow> = {}): PracticeDeskRow {
  return {
    practice_id: id,
    service: "C1 Tourism",
    practice_type_code: "c1",
    client_name: `Zz Client ${id}`,
    family_member_name: null,
    assigned_to: "staff.one@example.test",
    stage: { key: "documents", days: 2 },
    turn: null,
    filing: null,
    ...over,
  };
}

function deskOf(columns: Partial<PracticeDesk["columns"]>): PracticeDesk {
  const full = {
    ours: [],
    client: [],
    accounting: [],
    authority: [],
    ...columns,
  };
  return {
    today: "2026-12-01",
    total: Object.values(full).reduce((n, rows) => n + rows.length, 0),
    columns: full,
  };
}

const SAMPLE = deskOf({
  ours: [
    row(30, {
      filing: {
        filed_on: "2026-11-20",
        expected_by: "2026-11-28",
        late_days: 3,
        day: 7,
      },
      stage: { key: "processing", days: 0 },
    }),
    row(31, {
      turn: { who: "ours", label: "Our turn", detail: "2 documents to check" },
    }),
  ],
  client: [
    row(40, {
      family_member_name: "Zz Child",
      turn: {
        who: "client",
        label: "Client's turn",
        detail: "1 document missing",
      },
    }),
  ],
  accounting: [row(50, { stage: { key: "invoice", days: 14 } })],
  authority: [
    row(60, {
      filing: {
        filed_on: "2026-11-18",
        expected_by: "2026-12-02",
        late_days: 0,
        day: 8,
      },
    }),
    row(61, {
      filing: {
        filed_on: "2026-11-18",
        expected_by: null,
        late_days: 0,
        day: 9,
      },
    }),
  ],
});

function setMode(mode: string, admin = true, preview = false) {
  vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", mode);
  vi.mocked(api.getProfile).mockResolvedValue({} as never);
  vi.mocked(api.isAdmin).mockReturnValue(admin);
  window.history.pushState({}, "", preview ? "/process?cockpit=1" : "/process");
}

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("auth_token", tokenFor("synthetic-operator"));
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.mocked(api.crm.getPractices).mockResolvedValue([]);
  vi.mocked(api.crm.getPracticeTypesCatalog).mockResolvedValue({
    categories: [],
    total_services: 0,
  });
  vi.mocked(api.crm.getPracticeDesk).mockResolvedValue(SAMPLE);
  vi.mocked(api.crm.getRenewalReview).mockResolvedValue({
    today: "2026-12-14",
    through: "2027-01-12",
    rows: [],
  });
  (analytics.initializeAnalytics as unknown) = vi.fn();
  (analytics.trackViewModeChange as unknown) = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
  vi.clearAllMocks();
  window.history.pushState({}, "", "/");
});

const ready = () => screen.findByText(/\d+ open · sorted by whose turn it is/);

const column = (name: string) => screen.getByRole("region", { name });

describe("Desk view gate", () => {
  it("shows the Desk first, and by default, for an admin on the admin flag", async () => {
    setMode("admin");
    render(<PratichePage />);
    await ready();
    const buttons = screen
      .getAllByRole("button", { pressed: undefined })
      .filter((b) => b.hasAttribute("aria-pressed"));
    expect(buttons.map((b) => b.getAttribute("aria-label"))).toEqual([
      "Desk",
      "Kanban Board",
      "List View",
    ]);
    expect(screen.getByRole("button", { name: "Desk" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(api.crm.getPracticeDesk).toHaveBeenCalledTimes(1);
    expect(api.crm.getPractices).not.toHaveBeenCalled();
  });

  it("offers no Desk, falls back to Kanban and sends no request to a non-admin", async () => {
    setMode("admin", false);
    localStorage.setItem(VIEW_KEY, "desk");
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getPractices).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Desk" })).toBeNull();
    expect(
      screen.getByRole("button", { name: "Kanban Board" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(api.crm.getPracticeDesk).not.toHaveBeenCalled();
    expect(localStorage.getItem(VIEW_KEY)).toBe("desk");
  });

  it("a non-admin with nothing stored gets nothing stored, and the view reported is the one shown", async () => {
    setMode("admin", false);
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getPractices).toHaveBeenCalled());
    expect(
      screen.getByRole("button", { name: "Kanban Board" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(localStorage.getItem(VIEW_KEY)).toBeNull();
    expect(vi.mocked(analytics.trackViewModeChange).mock.calls).toEqual([
      ["kanban"],
    ]);
    expect(api.crm.getPracticeDesk).not.toHaveBeenCalled();
  });

  it("while the profile read is pending the page shows Kanban, stores nothing and sends no Desk request", async () => {
    setMode("admin");
    let finish: (profile: never) => void = () => {};
    vi.mocked(api.getProfile).mockReturnValue(
      new Promise<never>((resolve) => {
        finish = resolve;
      }),
    );
    render(<PratichePage />);
    await act(async () => {});
    expect(screen.queryByRole("button", { name: "Desk" })).toBeNull();
    expect(
      screen.getByRole("button", { name: "Kanban Board" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(localStorage.getItem(VIEW_KEY)).toBeNull();
    expect(api.crm.getPracticeDesk).not.toHaveBeenCalled();
    await act(async () => finish({} as never));
    await ready();
    expect(api.crm.getPracticeDesk).toHaveBeenCalledTimes(1);
  });

  it("when the profile read fails the page shows Kanban, stores nothing and sends no Desk request", async () => {
    setMode("admin");
    vi.mocked(api.getProfile).mockRejectedValue(new Error("profile"));
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getPractices).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Desk" })).toBeNull();
    expect(
      screen.getByRole("button", { name: "Kanban Board" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(localStorage.getItem(VIEW_KEY)).toBeNull();
    expect(api.crm.getPracticeDesk).not.toHaveBeenCalled();
  });

  it("with the flag off the page is the page of before: no profile read, no Desk request", async () => {
    setMode("off");
    localStorage.setItem(VIEW_KEY, "desk");
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getPractices).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Desk" })).toBeNull();
    expect(api.getProfile).not.toHaveBeenCalled();
    expect(api.crm.getPracticeDesk).not.toHaveBeenCalled();
    expect(analytics.trackViewModeChange).toHaveBeenCalledWith("kanban");
    expect(localStorage.getItem(VIEW_KEY)).toBe("kanban");
  });

  it("with the flag off and nothing stored, Kanban is shown and stored, as before", async () => {
    setMode("off");
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getPractices).toHaveBeenCalled());
    expect(
      screen.getByRole("button", { name: "Kanban Board" }),
    ).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(localStorage.getItem(VIEW_KEY)).toBe("kanban"));
    expect(api.crm.getPracticeDesk).not.toHaveBeenCalled();
  });

  it("the preview flag needs ?cockpit=1 and an admin", async () => {
    setMode("preview", true, false);
    const first = render(<PratichePage />);
    await waitFor(() => expect(api.crm.getPractices).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Desk" })).toBeNull();
    expect(api.crm.getPracticeDesk).not.toHaveBeenCalled();
    first.unmount();

    setMode("preview", false, true);
    const second = render(<PratichePage />);
    await waitFor(() => expect(api.crm.getPractices).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole("button", { name: "Desk" })).toBeNull();
    expect(api.crm.getPracticeDesk).not.toHaveBeenCalled();
    second.unmount();

    setMode("preview", true, true);
    render(<PratichePage />);
    await ready();
    expect(api.crm.getPracticeDesk).toHaveBeenCalledTimes(1);
  });

  it("the all flag opens the Desk without a profile read", async () => {
    setMode("all", false);
    render(<PratichePage />);
    await ready();
    expect(api.getProfile).not.toHaveBeenCalled();
  });

  it("a stored Kanban choice wins over the default, and the toggle reads the month list", async () => {
    setMode("admin");
    localStorage.setItem(VIEW_KEY, "kanban");
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getPractices).toHaveBeenCalled());
    expect(api.crm.getPracticeDesk).not.toHaveBeenCalled();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Desk" }));
    await ready();
    expect(localStorage.getItem(VIEW_KEY)).toBe("desk");
    expect(api.crm.getPractices).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole("button", { name: "Kanban Board" }));
    await waitFor(() => expect(api.crm.getPractices).toHaveBeenCalledTimes(2));
    expect(screen.queryByText(/sorted by whose turn it is/)).toBeNull();
    expect(localStorage.getItem(VIEW_KEY)).toBe("kanban");
    expect(api.crm.getPracticeDesk).toHaveBeenCalledTimes(1);
  });

  it("the Filters panel opened on Kanban does not follow to the Desk", async () => {
    setMode("admin");
    localStorage.setItem(VIEW_KEY, "kanban");
    const user = userEvent.setup();
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getPractices).toHaveBeenCalled());
    await user.click(screen.getByRole("button", { name: /Filters/ }));
    expect(await screen.findByText(/Assigned To/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Desk" }));
    await ready();
    expect(screen.queryByText(/Assigned To/)).toBeNull();
    expect(screen.queryByText(/Process Type/)).toBeNull();
  });

  it("drops a Desk answer that arrives after the session changed", async () => {
    setMode("admin");
    let finish: (desk: PracticeDesk) => void = () => {};
    vi.mocked(api.crm.getPracticeDesk).mockReturnValue(
      new Promise<PracticeDesk>((resolve) => {
        finish = resolve;
      }),
    );
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getPracticeDesk).toHaveBeenCalled());
    localStorage.setItem("auth_token", tokenFor("other-operator"));
    await act(async () => finish(SAMPLE));
    expect(screen.queryByText("Zz Client 50")).toBeNull();
    expect(
      screen.queryByText("6 open · sorted by whose turn it is"),
    ).toBeNull();
  });

  it("drops a Desk error that arrives after the session changed", async () => {
    setMode("admin");
    let fail: (error: Error) => void = () => {};
    vi.mocked(api.crm.getPracticeDesk).mockReturnValue(
      new Promise<PracticeDesk>((_, reject) => {
        fail = reject;
      }),
    );
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getPracticeDesk).toHaveBeenCalled());
    localStorage.setItem("auth_token", tokenFor("other-operator"));
    await act(async () => fail(new Error("late")));
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("Desk view content", () => {
  beforeEach(() => setMode("admin"));

  it("shows the four columns with their counts, and the subtitle", async () => {
    render(<PratichePage />);
    await ready();
    for (const [name, count] of [
      ["Your move", "2"],
      ["Client's turn", "1"],
      ["Accounting's turn", "1"],
      ["At the authority", "2"],
    ] as const) {
      expect(
        within(column(name)).getByRole("heading", {
          name: new RegExp(`${name}\\s*${count}`),
        }),
      ).toBeInTheDocument();
    }
    expect(
      screen.getByText("6 open · sorted by whose turn it is"),
    ).toBeInTheDocument();
  });

  it("hides the month tabs, the Filters panel and the export", async () => {
    render(<PratichePage />);
    await ready();
    for (const name of ["Previous month", "Process month", "Next month"]) {
      expect(screen.queryByLabelText(name)).toBeNull();
    }
    expect(screen.queryByRole("button", { name: /Filters/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Export/ })).toBeNull();
    expect(screen.queryByText("Payment")).toBeNull();
  });

  it("links each card to its practice with the service, a mono #id and the client", async () => {
    render(<PratichePage />);
    await ready();
    const card = within(column("Client's turn")).getByRole("link");
    expect(card).toHaveAttribute("href", "/process/40");
    expect(card).toHaveTextContent("C1 Tourism");
    expect(card).toHaveTextContent("#40");
    expect(within(card).getByText("#40")).toHaveClass("font-mono");
    expect(card).toHaveTextContent("Zz Client 40 · Zz Child");
  });

  it("words the reason line: late filing, turn detail, stage word, expected and filed days", async () => {
    render(<PratichePage />);
    await ready();
    const ours = within(column("Your move"));
    expect(
      ours.getByText("Expected date passed 3 days ago"),
    ).toBeInTheDocument();
    expect(ours.getByText("2 documents to check")).toBeInTheDocument();
    expect(
      within(column("Client's turn")).getByText("1 document missing"),
    ).toBeInTheDocument();
    expect(
      within(column("Accounting's turn")).getByText("Invoice"),
    ).toBeInTheDocument();
    const authority = within(column("At the authority"));
    expect(authority.getByText("Expected by 2 Dec")).toBeInTheDocument();
    expect(authority.getByText("Filed 18 Nov")).toBeInTheDocument();
  });

  it("says one day, not 1 days", async () => {
    vi.mocked(api.crm.getPracticeDesk).mockResolvedValue(
      deskOf({
        ours: [
          row(70, {
            filing: {
              filed_on: "2026-11-20",
              expected_by: "2026-11-30",
              late_days: 1,
              day: 5,
            },
          }),
        ],
      }),
    );
    render(<PratichePage />);
    expect(
      await screen.findByText("Expected date passed 1 day ago"),
    ).toBeInTheDocument();
  });

  it("shows the age: day n at the authority, today or nd elsewhere", async () => {
    render(<PratichePage />);
    await ready();
    expect(
      within(column("At the authority")).getByText("day 8"),
    ).toBeInTheDocument();
    expect(
      within(column("At the authority")).getByText("day 9"),
    ).toBeInTheDocument();
    expect(within(column("Your move")).getByText("today")).toBeInTheDocument();
    expect(within(column("Your move")).getByText("2d")).toBeInTheDocument();
    expect(
      within(column("Accounting's turn")).getByText("14d"),
    ).toBeInTheDocument();
  });

  it("says whose card it is, with initials, or Unassigned", async () => {
    vi.mocked(api.crm.getPracticeDesk).mockResolvedValue(
      deskOf({
        ours: [row(1)],
        client: [row(2, { assigned_to: null })],
        accounting: [row(3, { assigned_to: " Staff.One@Example.test " })],
        authority: [row(4, { assigned_to: "   " })],
      }),
    );
    render(<PratichePage />);
    await ready();
    const mine = within(within(column("Your move")).getByRole("link"));
    expect(mine.getByText("staff.one")).toBeInTheDocument();
    expect(mine.getByText("SO")).toBeInTheDocument();
    expect(
      within(column("Client's turn")).getByText("Unassigned"),
    ).toBeInTheDocument();
    const stored = within(
      within(column("Accounting's turn")).getByRole("link"),
    );
    expect(stored.getByText("staff.one").textContent).toBe("staff.one");
    expect(stored.getByText("SO")).toBeInTheDocument();
    expect(
      within(column("At the authority")).getByText("Unassigned"),
    ).toBeInTheDocument();
  });

  it("lifts a card on hover only when motion is allowed", async () => {
    render(<PratichePage />);
    await ready();
    const classes = within(column("Client's turn"))
      .getByRole("link")
      .className.split(/\s+/);
    expect(classes).toContain("motion-safe:hover:-translate-y-0.5");
    expect(classes).not.toContain("hover:-translate-y-0.5");
    expect(classes).not.toContain("transition-transform");
  });

  it("tones the age past 7 and 14 days, never at the authority", async () => {
    const aged = (days: number) =>
      row(days, { stage: { key: "documents", days } });
    expect(deskAgeTone(aged(7), "client")).toBeNull();
    expect(deskAgeTone(aged(8), "client")).toBe("warning");
    expect(deskAgeTone(aged(14), "client")).toBe("warning");
    expect(deskAgeTone(aged(15), "client")).toBe("danger");
    expect(deskAgeTone(aged(15), "authority")).toBeNull();

    vi.mocked(api.crm.getPracticeDesk).mockResolvedValue(
      deskOf({ client: [aged(7), aged(8), aged(15)] }),
    );
    render(<PratichePage />);
    await ready();
    const cards = within(column("Client's turn"));
    expect(cards.getByTitle("In this stage for 7 days").className).not.toMatch(
      /--state-/,
    );
    for (const [days, tone] of [
      [8, "warning"],
      [15, "danger"],
    ] as const) {
      const chip = cards.getByTitle(`In this stage for ${days} days`);
      expect(chip).toHaveClass(
        `bg-[color-mix(in_srgb,var(--state-${tone})_12%,transparent)]`,
        `border-[color:color-mix(in_srgb,var(--state-${tone})_45%,transparent)]`,
        "text-[var(--bz-text-1)]",
        "border",
      );
      expect(chip.className).not.toContain(
        `--state-${tone === "danger" ? "warning" : "danger"}`,
      );
    }
  });

  it("marks a late filing with a rail, a danger icon and an ink reason", async () => {
    render(<PratichePage />);
    await ready();
    const reason = within(column("Your move")).getByText(
      "Expected date passed 3 days ago",
    );
    expect(reason).toHaveClass("text-[var(--bz-text-1)]", "font-semibold");
    const icon = reason.querySelector("svg");
    expect(icon).toHaveAttribute("aria-hidden", "true");
    expect(icon).toHaveClass("text-[var(--state-danger)]");
    expect(reason.closest("a")).toHaveClass(
      "border-l-[3px]",
      "border-l-[var(--state-danger)]",
      "focus-visible:ring-[var(--bz-accent)]",
    );
    expect(within(column("Client's turn")).getByRole("link")).not.toHaveClass(
      "border-l-[var(--state-danger)]",
    );
  });

  it("keeps the server order, whatever the ids or ages", async () => {
    vi.mocked(api.crm.getPracticeDesk).mockResolvedValue(
      deskOf({
        client: [
          row(9, { stage: { key: "documents", days: 1 } }),
          row(3, { stage: { key: "documents", days: 20 } }),
          row(7, { stage: { key: "documents", days: null } }),
        ],
      }),
    );
    render(<PratichePage />);
    await ready();
    const links = within(column("Client's turn")).getAllByRole("link");
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "/process/9",
      "/process/3",
      "/process/7",
    ]);
  });

  it("shows 8 rows, then 'n more'", async () => {
    vi.mocked(api.crm.getPracticeDesk).mockResolvedValue(
      deskOf({
        accounting: Array.from({ length: 11 }, (_, i) => row(100 + i)),
      }),
    );
    render(<PratichePage />);
    await ready();
    const acc = within(column("Accounting's turn"));
    expect(acc.getAllByRole("link")).toHaveLength(8);
    expect(acc.getByText("3 more")).toBeInTheDocument();
    expect(within(column("Client's turn")).queryByText(/more$/)).toBeNull();
  });

  it("'n more' opens the rest of that column, in the server order", async () => {
    vi.mocked(api.crm.getPracticeDesk).mockResolvedValue(
      deskOf({
        accounting: Array.from({ length: 11 }, (_, i) => row(100 + i)),
        client: Array.from({ length: 9 }, (_, i) => row(200 + i)),
      }),
    );
    render(<PratichePage />);
    await ready();
    const acc = within(column("Accounting's turn"));
    await userEvent.click(acc.getByRole("button", { name: "3 more" }));
    expect(acc.getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(
      Array.from({ length: 11 }, (_, i) => `/process/${100 + i}`),
    );
    expect(acc.queryByText(/more$/)).toBeNull();
    const client = within(column("Client's turn"));
    expect(client.getAllByRole("link")).toHaveLength(8);
    expect(client.getByRole("button", { name: "1 more" })).toBeInTheDocument();
  });

  it("says 'Nothing here.' for an empty column and 'No open practice.' for an empty desk", async () => {
    render(<PratichePage />);
    await ready();
    expect(screen.queryByText("No open practice.")).toBeNull();
    cleanup();
    vi.mocked(api.crm.getPracticeDesk).mockResolvedValue(deskOf({}));
    render(<PratichePage />);
    expect(await screen.findByText("No open practice.")).toBeInTheDocument();
    expect(screen.getAllByText("Nothing here.")).toHaveLength(4);
    expect(
      screen.getByText("0 open · sorted by whose turn it is"),
    ).toBeInTheDocument();
  });

  it("does not say 'No open practice.' while the desk is still loading", async () => {
    let finish: (desk: PracticeDesk) => void = () => {};
    vi.mocked(api.crm.getPracticeDesk).mockReturnValue(
      new Promise<PracticeDesk>((resolve) => {
        finish = resolve;
      }),
    );
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getPracticeDesk).toHaveBeenCalled());
    expect(screen.queryByText("No open practice.")).toBeNull();
    await act(async () => finish(deskOf({})));
    expect(await screen.findByText("No open practice.")).toBeInTheDocument();
  });

  it("matches the assignee whatever the case or the spaces of the stored address", async () => {
    vi.mocked(api.crm.getPracticeDesk).mockResolvedValue(
      deskOf({
        ours: [
          row(1, { assigned_to: " Staff.One@Example.test " }),
          row(2, { assigned_to: "two@example.test" }),
        ],
      }),
    );
    render(<PratichePage />);
    await ready();
    await userEvent
      .setup()
      .selectOptions(
        screen.getByLabelText("Assignee"),
        "staff.one@example.test",
      );
    expect(
      within(column("Your move"))
        .getAllByRole("link")
        .map((a) => a.getAttribute("href")),
    ).toEqual(["/process/1"]);
    expect(
      screen.getByText("1 open · sorted by whose turn it is"),
    ).toBeInTheDocument();
  });

  it("caps the Type and Assignee selects so they cannot squeeze the Search field", async () => {
    render(<PratichePage />);
    await ready();
    for (const name of ["Type", "Assignee"]) {
      expect(screen.getByLabelText(name)).toHaveClass("max-w-[9rem]");
    }
  });

  it("shows an error with Try again, and reads the desk again on it", async () => {
    vi.mocked(api.crm.getPracticeDesk).mockRejectedValueOnce(new Error("boom"));
    render(<PratichePage />);
    await screen.findByRole("alert");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Could not refresh this view.",
    );
    await userEvent
      .setup()
      .click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText("Accounting's turn");
    expect(
      within(column("Accounting's turn")).getByRole("link"),
    ).toHaveAttribute("href", "/process/50");
    expect(api.crm.getPracticeDesk).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("filters the rows by search, type and assignee, without a new request", async () => {
    vi.mocked(api.crm.getPracticeDesk).mockResolvedValue(
      deskOf({
        ours: [
          row(1, {
            client_name: "Zz Alpha",
            practice_type_code: "c1",
            assigned_to: "one@example.test",
          }),
          row(2, {
            client_name: "Zz Beta",
            service: "D12 Visit",
            practice_type_code: "d12",
            assigned_to: "two@example.test",
          }),
        ],
        client: [
          row(3, {
            client_name: "Zz Gamma",
            practice_type_code: "d12",
            service: "D12 Visit",
            assigned_to: "two@example.test",
          }),
        ],
      }),
    );
    const user = userEvent.setup();
    render(<PratichePage />);
    await ready();
    expect(
      screen.getByText("3 open · sorted by whose turn it is"),
    ).toBeInTheDocument();

    await user.type(screen.getByLabelText("Search process"), "alpha");
    expect(within(column("Your move")).getAllByRole("link")).toHaveLength(1);
    expect(analytics.trackSearch).toHaveBeenLastCalledWith("alpha", 1);
    expect(
      screen.getByText("1 open · sorted by whose turn it is"),
    ).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Search process"));

    await user.selectOptions(screen.getByLabelText("Type"), "d12");
    expect(
      screen.getByText("2 open · sorted by whose turn it is"),
    ).toBeInTheDocument();
    await user.selectOptions(
      screen.getByLabelText("Assignee"),
      "one@example.test",
    );
    expect(
      screen.getByText("0 open · sorted by whose turn it is"),
    ).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Type"), "");
    expect(
      screen.getByText("1 open · sorted by whose turn it is"),
    ).toBeInTheDocument();
    expect(
      within(column("Your move"))
        .getAllByRole("link")
        .map((a) => a.getAttribute("href")),
    ).toEqual(["/process/1"]);
    expect(api.crm.getPracticeDesk).toHaveBeenCalledTimes(1);
  });
});

describe("Renewal review", () => {
  it("loads separately from the activity month and shows both dates for the holder", async () => {
    setMode("off");
    const user = userEvent.setup();
    const review = vi.mocked(api.crm.getRenewalReview);
    review.mockResolvedValueOnce({
      today: "2026-12-14",
      through: "2027-01-12",
      rows: [
        {
          practice_id: 88,
          holder: "Synthetic Holder",
          service: "KITAS",
          assignee: "Reviewer",
          next_renewal_date: "2027-01-01",
          expiry_date: "2027-01-31",
        },
      ],
    });
    render(<PratichePage />);
    expect(review).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole("button", { name: /Renewal review/i }));
    const link = await screen.findByRole("link", { name: /Synthetic Holder/ });
    expect(link).toHaveAttribute("href", "/process/88");
    expect(link).toHaveTextContent("2027-01-01");
    expect(link).toHaveTextContent("2027-01-31");
    expect(screen.getByText("Cases (1)")).toBeVisible();
    expect(screen.queryByText(/Undated ITKs/)).toBeNull();
    expect(review).toHaveBeenCalledWith(
      expect.objectContaining({ sub: "synthetic-operator" }),
    );
    await user.click(screen.getByRole("button", { name: /Renewal review/i }));
    expect(screen.queryByText("Synthetic Holder")).toBeNull();
  });
  it("distinguishes a failed read from an empty window", async () => {
    setMode("all");
    const user = userEvent.setup();
    vi.mocked(api.crm.getRenewalReview)
      .mockRejectedValueOnce(new Error("unavailable"))
      .mockResolvedValueOnce({
        today: "2026-12-14",
        through: "2027-01-12",
        rows: [],
      });
    render(<PratichePage />);
    await user.click(screen.getByRole("button", { name: /Renewal review/i }));
    await screen.findByText("Could not load renewal dates.");
    await user.click(
      screen.getByRole("button", { name: "Retry renewal review" }),
    );
    await screen.findByText("No renewal dates in this window.");
  });
});

it("opens the holder's Immigration tab for a visa date conflict even without a renewal task", async () => {
  setMode("all");
  vi.mocked(api.crm.getRenewalReview).mockResolvedValueOnce({
    today: "2027-03-01",
    through: "2027-03-30",
    rows: [],
    document_conflicts: [
      {
        client_id: 77,
        holder: "Synthetic Holder",
        permit_id: 96,
        permit_date: "2027-03-05",
        visa_id: 91,
        profile_date: "2027-04-14",
      },
    ],
  });
  render(<PratichePage />);
  await userEvent.click(
    screen.getByRole("button", { name: /Renewal review/i }),
  );
  const link = await screen.findByRole("link", { name: /Synthetic Holder/ });
  expect(link).toHaveAttribute("href", "/clients/77?tab=visas");
  for (const label of ["#96", "#91", "2027-03-05", "2027-04-14"]) {
    expect(link).toHaveTextContent(label);
  }
  expect(screen.getByText(/Must be used before/)).toBeInTheDocument();
  expect(screen.queryByText("No renewal dates in this window.")).toBeNull();
});

it("marks missing ITK dates for inspection and keeps uploads distinct from deadlines", async () => {
  setMode("all");
  vi.mocked(api.crm.getRenewalReview).mockResolvedValueOnce({
    today: "2027-03-01",
    through: "2027-03-30",
    rows: [],
    undated_permits: [
      {
        client_id: 55,
        client_name: "Synthetic Client",
        document_id: 69,
        added_on: "2027-02-15",
      },
    ],
  });
  render(<PratichePage />);
  await userEvent.click(
    screen.getByRole("button", { name: /Renewal review/i }),
  );
  const inspect = await screen.findByText(/Recent ITK files without dates/);
  await userEvent.click(inspect);
  const link = await screen.findByRole("link", { name: /Synthetic Client/ });
  expect(link).toHaveAttribute("href", "/clients/55?tab=visas");
  expect(link).toHaveTextContent("Added 2027-02-15");
  expect(link).toHaveTextContent("ITK #69");
  expect(screen.queryByText("No renewal dates in this window.")).toBeNull();
});

describe("Finding renewal evidence", () => {
  async function openReview() {
    setMode("all");
    vi.mocked(api.crm.getRenewalReview).mockResolvedValueOnce({
      today: "2027-03-01",
      through: "2027-03-30",
      document_conflicts: [
        {
          client_id: 77,
          holder: "Synthetic Alpha",
          permit_id: 96,
          permit_date: "2027-03-05",
          visa_id: 91,
          profile_date: "2027-04-14",
        },
      ],
      undated_permits: [
        {
          client_id: 55,
          client_name: "Alpha folder",
          document_id: 69,
          added_on: "2027-02-15",
        },
        {
          client_id: 56,
          client_name: "Beta folder",
          document_id: 691,
          added_on: "2027-02-20",
        },
        {
          client_id: 57,
          client_name: "Gamma folder",
          document_id: 92,
          added_on: "2027-02-20",
        },
      ],
      rows: [
        {
          practice_id: 88,
          holder: null,
          service: "KITAS",
          assignee: null,
          next_renewal_date: "2027-03-02",
          expiry_date: null,
        },
      ],
    });
    const user = userEvent.setup();
    render(<PratichePage />);
    await user.click(screen.getByRole("button", { name: /Renewal review/i }));
    const search = await screen.findByRole("searchbox", {
      name: "Search renewals",
    });
    return { user, search };
  }

  it("reads once on mount and counts what is inside on the closed header", async () => {
    const { user, search } = await openReview();
    const header = screen.getByRole("button", { name: /Renewal review/i });
    const breakdown = "1 date check · 3 undated ITKs · 1 case";
    await user.type(search, "#69");
    expect(within(header).getByText("5")).toHaveClass("rounded-full");
    expect(within(header).getByText(breakdown)).toBeInTheDocument();
    await user.click(header);
    expect(header).toHaveAttribute("aria-expanded", "false");
    expect(within(header).getByText(breakdown)).toBeInTheDocument();
    await user.click(header);
    expect(api.crm.getRenewalReview).toHaveBeenCalledTimes(1);
  });

  it("finds exact IDs and names in the scoped response without sending the query", async () => {
    const { user, search } = await openReview();
    await user.type(search, "  ALphA ");
    expect(screen.getByText("Synthetic Alpha")).toBeVisible();
    expect(screen.getByRole("link", { name: /Alpha folder/ })).toBeVisible();
    expect(screen.queryByText(/Beta folder/)).toBeNull();
    expect(screen.queryByText("Check holder")).toBeNull();

    for (const [query, label, href] of [
      ["#69", /Alpha folder/, "/clients/55?tab=visas"],
      ["56", /Beta folder/, "/clients/56?tab=visas"],
      ["#91", /Synthetic Alpha/, "/clients/77?tab=visas"],
      ["96", /Synthetic Alpha/, "/clients/77?tab=visas"],
      ["77", /Synthetic Alpha/, "/clients/77?tab=visas"],
      ["88", /Check holder/, "/process/88"],
    ] as const) {
      await user.clear(search);
      await user.type(search, query);
      expect(screen.getByRole("link", { name: label })).toHaveAttribute(
        "href",
        href,
      );
      expect(screen.queryByText(/Gamma folder/)).toBeNull();
      if (query === "#69") expect(screen.queryByText(/Beta folder/)).toBeNull();
    }

    await user.type(search, "0");
    expect(screen.getByText("No matching renewals.")).toBeVisible();
    expect(screen.queryByText("No renewal dates in this window.")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Clear search" }));
    expect(search).toHaveValue("");
    expect(screen.getByText("Check holder")).toBeVisible();
    expect(screen.getByLabelText("Search process")).toHaveValue("");
    expect(api.crm.getRenewalReview).toHaveBeenCalledTimes(1);
    expect(analytics.trackSearch).not.toHaveBeenCalled();
  });

  it("narrows only undated files by CRM addition date and starts a new search across all dates", async () => {
    const { user, search } = await openReview();
    await user.click(screen.getByText(/Recent ITK files without dates/));
    const added = screen.getByRole("combobox", { name: "Added to CRM" });
    await user.selectOptions(added, "2027-02-20");
    expect(
      screen.getByText(/Recent ITK files without dates/),
    ).toHaveTextContent("Added 2027-02-20");
    expect(screen.getByText(/Date checks \(1\)/)).toHaveTextContent(
      "Undated ITKs (2) · Cases (1)",
    );
    expect(screen.queryByText(/Alpha folder/)).toBeNull();
    expect(screen.getByRole("link", { name: /Beta folder/ })).toHaveTextContent(
      "Client #56",
    );
    expect(
      screen.getByRole("link", { name: /Gamma folder/ }),
    ).toHaveTextContent("ITK #92");
    expect(screen.getByText("Synthetic Alpha")).toBeVisible();
    expect(screen.getByText("Check holder")).toBeVisible();
    await user.type(search, "#69");
    expect(screen.getByRole("link", { name: /Alpha folder/ })).toBeVisible();
    await user.clear(search);
    await user.click(screen.getByText(/Recent ITK files without dates/));
    expect(screen.getByRole("combobox", { name: "Added to CRM" })).toHaveValue(
      "",
    );
    expect(api.crm.getRenewalReview).toHaveBeenCalledTimes(1);
  });
});

describe("Renewal review header", () => {
  const header = () => screen.getByRole("button", { name: /Renewal review/i });
  const empty = { today: "2027-03-01", through: "2027-03-30", rows: [] };

  it("stays closed and says so when nothing is due", async () => {
    setMode("all");
    render(<PratichePage />);
    expect(
      await within(header()).findByText("Nothing due in the next 30 days"),
    ).toBeInTheDocument();
    expect(header()).toHaveAttribute("aria-expanded", "false");
    expect(api.crm.getRenewalReview).toHaveBeenCalledTimes(1);
  });

  it("names only the groups that are not empty", async () => {
    setMode("all");
    vi.mocked(api.crm.getRenewalReview).mockResolvedValueOnce({
      ...empty,
      rows: [88, 89].map((practice_id) => ({
        practice_id,
        holder: "Synthetic Holder",
        service: "KITAS",
        assignee: null,
        next_renewal_date: "2027-03-02",
        expiry_date: null,
      })),
    });
    render(<PratichePage />);
    expect(await within(header()).findByText("2 cases")).toBeInTheDocument();
    expect(header()).toHaveAttribute("aria-expanded", "false");
  });

  it("drops a renewal answer that arrives after the session changed", async () => {
    setMode("all");
    let finish: (review: typeof empty) => void = () => {};
    vi.mocked(api.crm.getRenewalReview).mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getRenewalReview).toHaveBeenCalled());
    localStorage.setItem("auth_token", tokenFor("other-operator"));
    await act(async () =>
      finish({
        ...empty,
        rows: [
          {
            practice_id: 88,
            holder: "Synthetic Holder",
            service: "KITAS",
            assignee: null,
            next_renewal_date: "2027-03-02",
            expiry_date: null,
          },
        ] as never[],
      }),
    );
    expect(within(header()).queryByText("1")).toBeNull();
    expect(within(header()).queryByText("1 case")).toBeNull();
  });

  it("drops a renewal error that arrives after the session changed", async () => {
    setMode("all");
    let fail: (error: Error) => void = () => {};
    vi.mocked(api.crm.getRenewalReview).mockReturnValueOnce(
      new Promise((_, reject) => {
        fail = reject;
      }),
    );
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getRenewalReview).toHaveBeenCalled());
    localStorage.setItem("auth_token", tokenFor("other-operator"));
    await act(async () => fail(new Error("late")));
    await userEvent.click(header());
    expect(screen.queryByText("Could not load renewal dates.")).toBeNull();
  });

  it.each([
    ["an array", [{ practice_id: 88 }]],
    ["an object without rows", { success: true, data: {} }],
    ["null", null],
    ["rows that are not an array", { rows: {} }],
  ])("treats %s as a failed read, not a review", async (_, answer) => {
    setMode("all");
    const user = userEvent.setup();
    vi.mocked(api.crm.getRenewalReview).mockResolvedValueOnce(answer as never);
    render(<PratichePage />);
    await waitFor(() => expect(api.crm.getRenewalReview).toHaveBeenCalled());
    await act(async () => {});
    expect(
      within(header()).getByText("Next 30 days · Recent ITK uploads"),
    ).toBeInTheDocument();
    await user.click(header());
    expect(
      screen.getByText("Could not load renewal dates."),
    ).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: "Retry renewal review" }),
    );
    expect(
      await within(header()).findByText("Nothing due in the next 30 days"),
    ).toBeInTheDocument();
  });

  it("keeps the generic line while loading or failed", async () => {
    setMode("all");
    let fail: (error: Error) => void = () => {};
    vi.mocked(api.crm.getRenewalReview).mockReturnValueOnce(
      new Promise((_, reject) => {
        fail = reject;
      }),
    );
    render(<PratichePage />);
    const generic = "Next 30 days · Recent ITK uploads";
    expect(within(header()).getByText(generic)).toBeInTheDocument();
    await act(async () => fail(new Error("unavailable")));
    expect(within(header()).getByText(generic)).toBeInTheDocument();
    expect(screen.queryByText("Could not load renewal dates.")).toBeNull();
  });
});
