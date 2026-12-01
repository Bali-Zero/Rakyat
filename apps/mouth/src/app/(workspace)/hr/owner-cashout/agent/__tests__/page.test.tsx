import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { getAgentMargin, gate } = vi.hoisted(() => ({
  getAgentMargin: vi.fn(),
  gate: { value: "owner" as "loading" | "owner" | "forbidden" },
}));

vi.mock("@/lib/api/hr/owner-cashout", () => ({ getAgentMargin }));
vi.mock("@/lib/auth/use-owner-gate", () => ({
  useOwnerGate: () => gate.value,
}));
vi.mock("next/link", () => ({
  default: ({
    href,
    children,
  }: {
    href: string;
    children: React.ReactNode;
  }) => <a href={href}>{children}</a>,
}));

import AgentMarginPage from "../page";
import { flagReasons } from "../flagReasons";

const totals = (over = {}) => ({
  count: 1,
  total_income_idr: 10_000_000,
  pnbp_idr: 3_000_000,
  urgent_idr: 500_000,
  rptka_imta_idr: 200_000,
  margin_bs_idr: 1_000_000,
  margin_idr: 5_300_000,
  ...over,
});

const row = (over = {}) => ({
  client_name: "CLIENT A",
  process: "Visa 2 Years",
  total_income_idr: 10_000_000,
  pnbp_idr: 3_000_000,
  urgent_idr: 500_000,
  rptka_imta_idr: 200_000,
  margin_bs_idr: 1_000_000,
  margin_idr: 5_300_000,
  sheet_margin_idr: 5_300_000,
  negative_margin: false,
  sheet_differs: false,
  pnbp_unusual: false,
  usual_pnbp_idr: null,
  ...over,
});

const data = (over = {}) => ({
  label: "Agent",
  date_from: "2026-01-01",
  date_to: "2026-03-01",
  weeks: [
    { week_start: "2026-02-23", rows: [row()], totals: totals() },
    {
      week_start: "2026-02-16",
      rows: [row({ client_name: "CLIENT B" })],
      totals: totals({ margin_idr: 5_300_000 }),
    },
  ],
  totals: totals({
    count: 2,
    total_income_idr: 20_000_000,
    margin_idr: 10_600_000,
  }),
  ...over,
});

beforeEach(() => {
  getAgentMargin.mockReset();
  gate.value = "owner";
});

describe("the agent margin page", () => {
  it("shows the title from the label, the four totals and the percentage of paid", async () => {
    getAgentMargin.mockResolvedValue(data());
    render(<AgentMarginPage />);
    expect(
      await screen.findByRole("heading", { name: "Agent: margin" }),
    ).toBeInTheDocument();
    const t = within(screen.getByTestId("agent-totals"));
    for (const label of [
      "Paid",
      "PNBP + urgent + RPTKA",
      "Partner share",
      "Our margin",
    ]) {
      expect(t.getByText(label)).toBeInTheDocument();
    }
    expect(t.getByText("53.0% of paid")).toBeInTheDocument();
  });

  it("asks for the last eight weeks by default and again when the period changes", async () => {
    getAgentMargin.mockResolvedValue(data());
    render(<AgentMarginPage />);
    await screen.findByTestId("agent-totals");
    const [from, to] = getAgentMargin.mock.calls[0];
    expect(
      (new Date(to).getTime() - new Date(from).getTime()) / 86_400_000,
    ).toBe(56);
    fireEvent.change(screen.getByLabelText("From"), {
      target: { value: "2026-01-05" },
    });
    await waitFor(() =>
      expect(getAgentMargin).toHaveBeenLastCalledWith("2026-01-05", to),
    );
  });

  it("takes today's date in UTC, as the endpoint does", async () => {
    // 00:30 in Bali is still the previous day on the server's clock
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-01T16:30:00Z"));
    try {
      getAgentMargin.mockResolvedValue(data());
      render(<AgentMarginPage />);
      await screen.findByTestId("agent-totals");
      expect(getAgentMargin).toHaveBeenCalledWith("2026-10-06", "2026-12-01");
    } finally {
      vi.useRealTimers();
    }
  });

  it("never shows the numbers of another period: hidden while the new one loads", async () => {
    let answer!: (value: unknown) => void;
    getAgentMargin
      .mockResolvedValueOnce(data())
      .mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));
    render(<AgentMarginPage />);
    await screen.findByTestId("agent-totals");
    fireEvent.change(screen.getByLabelText("From"), {
      target: { value: "2026-01-05" },
    });
    expect(screen.queryByTestId("agent-totals")).toBeNull();
    expect(screen.getByTestId("agent-loading")).toBeInTheDocument();
    answer(data());
    expect(await screen.findByTestId("agent-totals")).toBeInTheDocument();
    expect(screen.queryByTestId("agent-loading")).toBeNull();
  });

  it("an inverted or empty period shows no numbers and asks for a valid range", async () => {
    getAgentMargin.mockResolvedValue(data());
    render(<AgentMarginPage />);
    await screen.findByTestId("agent-totals");
    const calls = getAgentMargin.mock.calls.length;
    fireEvent.change(screen.getByLabelText("From"), {
      target: { value: "2099-01-01" },
    });
    expect(screen.queryByTestId("agent-totals")).toBeNull();
    expect(
      screen.getByText("Pick a start date on or before the end date."),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "" } });
    expect(screen.queryByTestId("agent-totals")).toBeNull();
    expect(getAgentMargin.mock.calls.length).toBe(calls);
  });

  it("one card per week, newest first, only the newest open", async () => {
    getAgentMargin.mockResolvedValue(data());
    render(<AgentMarginPage />);
    const weeks = await screen.findAllByTestId("agent-week");
    expect(weeks.map((w) => w.querySelector("button")!.textContent)).toEqual([
      expect.stringContaining("2026-02-23"),
      expect.stringContaining("2026-02-16"),
    ]);
    expect(within(weeks[0]).getByRole("button")).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(within(weeks[1]).getByRole("button")).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(within(weeks[1]).queryByText("CLIENT B")).toBeNull();
    fireEvent.click(within(weeks[1]).getByRole("button"));
    expect(within(weeks[1]).getByText("CLIENT B")).toBeInTheDocument();
    fireEvent.click(within(weeks[0]).getByRole("button"));
    expect(within(weeks[0]).queryByText("CLIENT A")).toBeNull();
  });

  it("highlights a flagged row with its plain reasons, and only that row", async () => {
    getAgentMargin.mockResolvedValue(
      data({
        weeks: [
          {
            week_start: "2026-02-23",
            totals: totals(),
            rows: [
              row({ client_name: "FINE" }),
              row({
                client_name: "BAD",
                margin_idr: -200_000,
                sheet_margin_idr: 100_000,
                negative_margin: true,
                sheet_differs: true,
                pnbp_unusual: true,
                pnbp_idr: 2_000_000,
                usual_pnbp_idr: 1_000_000,
              }),
            ],
          },
        ],
      }),
    );
    render(<AgentMarginPage />);
    const rows = await screen.findAllByTestId("agent-row");
    expect(rows[0]).toHaveAttribute("data-flagged", "false");
    expect(rows[1]).toHaveAttribute("data-flagged", "true");
    expect(within(rows[0]).queryByText("Margin below zero")).toBeNull();
    expect(within(rows[1]).getByText("Margin below zero")).toBeInTheDocument();
    expect(
      within(rows[1]).getByText(
        /^The sheet says Rp.*100\.000, the numbers give .*200\.000$/,
      ),
    ).toBeInTheDocument();
    expect(
      within(rows[1]).getByText(
        /^PNBP Rp.*2\.000\.000, usually Rp.*1\.000\.000 for this service$/,
      ),
    ).toBeInTheDocument();
  });

  it("flagReasons: no flag, no reason; an unusual PNBP without a usual value says nothing", () => {
    expect(flagReasons(row())).toEqual([]);
    expect(
      flagReasons(row({ pnbp_unusual: true, usual_pnbp_idr: null })),
    ).toEqual([]);
  });

  it("stacks on a phone: the row grid is two columns with labelled cells, no fixed width", async () => {
    getAgentMargin.mockResolvedValue(data());
    render(<AgentMarginPage />);
    const r = (await screen.findAllByTestId("agent-row"))[0];
    const grid = r.firstElementChild as HTMLElement;
    expect(grid).toHaveClass(
      "grid-cols-2",
      "md:grid-cols-[minmax(0,2fr)_minmax(0,2fr)_repeat(4,minmax(0,1fr))]",
    );
    expect(within(r).getAllByText("Paid").length).toBeGreaterThan(0);
    expect(r.outerHTML).not.toMatch(/min-w-\[\d+px\]|w-\[\d{3,}px\]/);
  });

  it("says when the agent is not set up, in plain words", async () => {
    getAgentMargin.mockRejectedValue(
      Object.assign(new Error("x"), { code: "agent_not_configured" }),
    );
    render(<AgentMarginPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /not set up yet/,
    );
  });

  it("says when there are no clients in the dates", async () => {
    getAgentMargin.mockResolvedValue(
      data({
        weeks: [],
        totals: totals({ count: 0, total_income_idr: 0, margin_idr: 0 }),
      }),
    );
    render(<AgentMarginPage />);
    expect(
      await screen.findByText("No clients of this agent in these dates."),
    ).toBeInTheDocument();
  });

  it("renders nothing and requests nothing for anyone but the owner", () => {
    gate.value = "forbidden";
    const { container } = render(<AgentMarginPage />);
    expect(container).toBeEmptyDOMElement();
    expect(getAgentMargin).not.toHaveBeenCalled();
  });
});
