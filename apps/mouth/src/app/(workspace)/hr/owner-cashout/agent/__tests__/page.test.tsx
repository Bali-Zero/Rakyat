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

  it("stacks while the page itself is narrow: the row grid is two columns with labelled cells, no fixed width", async () => {
    getAgentMargin.mockResolvedValue(data());
    const { container } = render(<AgentMarginPage />);
    const r = (await screen.findAllByTestId("agent-row"))[0];
    const grid = r.firstElementChild as HTMLElement;
    expect(container.firstElementChild).toHaveClass("@container");
    expect(grid).toHaveClass(
      "grid-cols-2",
      "@min-[46rem]:grid-cols-[minmax(0,2fr)_minmax(0,2fr)_repeat(4,minmax(6.5rem,1fr))]",
    );
    expect(within(r).getAllByText("Paid").length).toBeGreaterThan(0);
    expect(r.outerHTML).not.toMatch(/min-w-\[\d+px\]|w-\[\d{3,}px\]/);
  });

  it("keeps the week's date on one line and fits the totals to the page width", async () => {
    getAgentMargin.mockResolvedValue(data());
    render(<AgentMarginPage />);
    const header = (await screen.findAllByTestId("agent-week"))[0]
      .firstElementChild as HTMLElement;
    expect(header).toHaveClass("flex-wrap");
    expect(header.firstElementChild).toHaveClass(
      "shrink-0",
      "whitespace-nowrap",
    );
    expect(screen.getByTestId("agent-totals")).toHaveClass(
      "grid-cols-[repeat(auto-fit,minmax(min(14rem,100%),1fr))]",
    );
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

  const bank = (over = {}) => ({
    received: {
      set_aside_count: 3,
      set_aside_idr: 6_000_000,
      invoices_paid_count: 2,
      invoices_paid_idr: 1_000_000,
      total_idr: 7_000_000,
      days_from: "2026-01-01",
      days_to: "2026-03-07",
    },
    channel_configured: true,
    bank_gaps: [],
    ...over,
  });

  it("shows what arrived on the bank beside what the sheet says was paid, with the difference", async () => {
    getAgentMargin.mockResolvedValue(data(bank()));
    render(<AgentMarginPage />);
    const t = within(await screen.findByTestId("agent-totals"));
    expect(t.getByText("Received on the bank")).toBeInTheDocument();
    const card = t.getByText("Received on the bank").parentElement!;
    expect(card).toHaveTextContent(/Rp.*7\.000\.000/);
    expect(card).toHaveTextContent(
      /Sheet says paid Rp.*20\.000\.000 · difference \+Rp.*13\.000\.000/,
    );
  });

  it("shows a negative difference with its own sign", async () => {
    getAgentMargin.mockResolvedValue(
      data(bank({ received: { ...bank().received, total_idr: 25_000_000 } })),
    );
    render(<AgentMarginPage />);
    const card = (await screen.findByText("Received on the bank"))
      .parentElement!;
    expect(card).toHaveTextContent(/difference -Rp.*5\.000\.000/);
    const diff = within(card).getByTestId("agent-received-difference");
    expect(diff).toHaveClass("whitespace-nowrap");
    expect(diff).toHaveTextContent(/^-Rp.*5\.000\.000$/);
  });

  it("says which bank days and how many movements the received figure covers", async () => {
    getAgentMargin.mockResolvedValue(data(bank()));
    render(<AgentMarginPage />);
    const line = await screen.findByTestId("agent-bank-days");
    expect(line).toHaveTextContent(
      "Bank days 2026-01-01 – 2026-03-07: 3 transfers set aside, 2 invoice payments.",
    );
    expect(line).not.toHaveTextContent(/team is not set/);
  });

  it("says when the team is not set, so the invoices are not counted", async () => {
    getAgentMargin.mockResolvedValue(data(bank({ channel_configured: false })));
    render(<AgentMarginPage />);
    expect(await screen.findByTestId("agent-bank-days")).toHaveTextContent(
      "Invoices of the agent's clients are not counted: the team is not set.",
    );
  });

  it("warns that the bank side is incomplete, in both forms, in the warning colour", async () => {
    getAgentMargin.mockResolvedValue(
      data(
        bank({
          bank_gaps: [
            { company_name: "COMPANY ONE", data_through: null },
            { company_name: "COMPANY TWO", data_through: "2026-02-20" },
          ],
        }),
      ),
    );
    render(<AgentMarginPage />);
    const gaps = await screen.findByTestId("agent-bank-gaps");
    expect(gaps).toHaveTextContent("The bank side is incomplete:");
    expect(
      within(gaps).getByText("COMPANY ONE · no complete statement"),
    ).toBeInTheDocument();
    expect(
      within(gaps).getByText("COMPANY TWO · last complete statement ends 2026-02-20"),
    ).toBeInTheDocument();
    expect(gaps).toHaveClass("text-[var(--state-warning)]");
  });

  it("shows no warning when every account reaches the period", async () => {
    getAgentMargin.mockResolvedValue(data(bank()));
    render(<AgentMarginPage />);
    await screen.findByTestId("agent-bank-days");
    expect(screen.queryByTestId("agent-bank-gaps")).toBeNull();
  });

  it("shows Received in the header of a week that carries it", async () => {
    getAgentMargin.mockResolvedValue(
      data({
        weeks: [
          {
            week_start: "2026-02-23",
            rows: [row()],
            totals: totals(),
            received_idr: 4_000_000,
          },
          { week_start: "2026-02-16", rows: [row()], totals: totals() },
        ],
        ...bank(),
      }),
    );
    render(<AgentMarginPage />);
    const weeks = await screen.findAllByTestId("agent-week");
    expect(
      within(weeks[0]).getByTestId("agent-week-received"),
    ).toHaveTextContent(/^Received Rp.*4\.000\.000$/);
    expect(within(weeks[1]).queryByTestId("agent-week-received")).toBeNull();
  });

  it("keeps a negative margin whole in the week header: no break after its minus", async () => {
    getAgentMargin.mockResolvedValue(
      data({
        weeks: [
          {
            week_start: "2026-02-23",
            rows: [row()],
            totals: totals({ margin_idr: -1_000_000 }),
          },
        ],
      }),
    );
    render(<AgentMarginPage />);
    const [week] = await screen.findAllByTestId("agent-week");
    expect(
      within(week.querySelector("button")!).getByText(/^-Rp.*1\.000\.000$/),
    ).toHaveClass("whitespace-nowrap");
  });

  it("an old response without the bank fields renders as before", async () => {
    getAgentMargin.mockResolvedValue(data());
    render(<AgentMarginPage />);
    const t = within(await screen.findByTestId("agent-totals"));
    expect(t.queryByText("Received on the bank")).toBeNull();
    expect(screen.queryByTestId("agent-bank-days")).toBeNull();
    expect(screen.queryByTestId("agent-bank-gaps")).toBeNull();
    expect(screen.queryByTestId("agent-week-received")).toBeNull();
    expect(screen.getAllByTestId("agent-week")).toHaveLength(2);
  });

  it("renders nothing and requests nothing for anyone but the owner", () => {
    gate.value = "forbidden";
    const { container } = render(<AgentMarginPage />);
    expect(container).toBeEmptyDOMElement();
    expect(getAgentMargin).not.toHaveBeenCalled();
  });
});
