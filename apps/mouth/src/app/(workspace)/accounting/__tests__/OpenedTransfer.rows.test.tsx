/** How one invoice of the opened transfer reads: its date first, nothing the heading already says. */
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { OpenedTransfer } from "../_components/OpenedTransfer";
import { candidate, inboxItem } from "./fixtures";

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ error: vi.fn(), success: vi.fn() }),
}));

const noop = vi.fn();
const EXACT = "exact amount match";
const invoice = (
  id: number,
  issued: string | null,
  over: Parameters<typeof candidate>[0] = {},
) =>
  candidate({
    invoice_id: id,
    client_name: `Contoh ${id}`,
    invoice_amount_idr: 7_500_000,
    invoice_number: `INV-${id}`,
    service_name: "KITAS extension",
    invoice_issued_at: issued,
    reasons: [EXACT],
    ...over,
  });

function open(
  candidates: ReturnType<typeof candidate>[],
  {
    pair = false,
    recorded = [] as ReturnType<typeof candidate>[],
    applied = 0,
    counted = undefined as number | undefined,
  } = {},
) {
  const item = inboxItem({
    amount_idr: 7_500_000,
    applied_idr: applied,
    txn_date: "2026-12-22",
    company_key: "contoh",
    open_candidates: candidates.length,
  });
  return render(
    <OpenedTransfer
      situation="choose"
      item={item}
      rowsCount={2}
      candidates={{
        txn_id: item.txn_id,
        transfer_amount_idr: item.amount_idr,
        candidates,
        recorded_candidates: recorded,
        open_same_amount: counted,
      }}
      loading={false}
      failed={false}
      pair={pair}
      nothing={false}
      pick={
        pair
          ? { txnId: item.txn_id, candidate: candidates[0], group: "open" }
          : null
      }
      locked={false}
      rowError={null}
      onRetry={noop}
      onChooseAnother={noop}
      onPick={noop}
      onLink={noop}
      onSkip={noop}
      onClassify={noop}
      onConfirmed={noop}
      exclusive={(write) => write()}
    />,
  );
}
const row = (id: number) => screen.getByTestId(`cc-cand-${id}`);

describe("an invoice row of the opened transfer", () => {
  it("shows the date, the client, the work and how far the invoice is from the transfer", () => {
    open([invoice(1, "2026-12-19")]);
    expect(row(1)).toHaveTextContent(
      "19 Dec Contoh 1 KITAS extension · INV-1 3 days before",
    );
  });

  it("does not repeat under 'Same amount' what the heading says", () => {
    open([invoice(1, "2026-12-19"), invoice(2, "2026-12-26")]);
    expect(screen.getByText("Same amount (2)")).toBeInTheDocument();
    for (const id of [1, 2]) {
      expect(row(id)).not.toHaveTextContent("Same amount");
      expect(row(id)).not.toHaveTextContent("7.500.000");
      expect(screen.queryByTestId(`cc-reasons-${id}`)).toBeNull();
    }
  });

  it("shows the amount of an invoice a few rupiah away, which the matcher calls exact too", () => {
    open([
      invoice(1, "2026-12-03"),
      invoice(2, "2026-12-21", { invoice_amount_idr: 7_500_900 }),
    ]);
    expect(screen.getByText("Same amount (2)")).toBeInTheDocument();
    expect(row(1)).not.toHaveTextContent("Rp");
    expect(row(2)).toHaveTextContent("7.500.900");
  });

  it("shows the amount when a part of the transfer is already applied: the top figure is another", () => {
    open([invoice(1, "2026-12-19", { invoice_amount_idr: 6_000_000 })], {
      applied: 1_500_000,
    });
    expect(row(1)).toHaveTextContent("6.000.000");
  });

  it("keeps the amount and the reason when the invoice is not exactly the transfer's amount", () => {
    open([
      invoice(1, "2026-12-19", {
        invoice_amount_idr: 7_650_000,
        amount_delta_idr: -150_000,
        reasons: ["matches amount net of PPh23 (2%)"],
      }),
      invoice(2, "2026-12-01", {
        invoice_amount_idr: 9_000_000,
        amount_delta_idr: -1_500_000,
        reasons: ["possible partial payment"],
      }),
    ]);
    expect(row(1)).toHaveTextContent("7.650.000");
    expect(row(1)).toHaveTextContent(
      "150.000 less: the tax the client keeps (PPh)",
    );
    expect(row(2)).toHaveTextContent("9.000.000");
    expect(row(2)).toHaveTextContent("Less than the invoice");
  });

  it("says a late or a far invoice with the days alone, set apart from the others", () => {
    open([
      invoice(1, "2026-12-19"),
      invoice(2, "2026-12-26", {
        reasons: [EXACT, "invoice issued after the bank transfer"],
      }),
      invoice(3, "2026-08-30", {
        reasons: [EXACT, "outside 60-day date window"],
      }),
    ]);
    const plain = within(row(1)).getByText("3 days before");
    for (const [id, words] of [
      [2, "4 days after"],
      [3, "114 days before"],
    ] as const) {
      const days = within(row(id)).getByText(words);
      expect(days).toHaveClass("text-[var(--cc-choose-ink)]");
      expect(screen.queryByTestId(`cc-reasons-${id}`)).toBeNull();
    }
    expect(plain).not.toHaveClass("text-[var(--cc-choose-ink)]");
  });

  it("shows a date that is on no calendar as it is stored, with the matcher's words", () => {
    const why = "outside 60-day date window";
    open([invoice(1, "2026-02-30", { reasons: [EXACT, why] })]);
    expect(row(1)).toHaveTextContent("2026-02-30");
    expect(row(1)).not.toHaveTextContent("No date");
    expect(row(1)).toHaveTextContent("more than 60 days apart");
  });

  it("shows a reason the matcher gives twice, twice, and gives each row its own key", () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    open([invoice(1, "2026-12-19", { reasons: [EXACT, "odd", "odd"] })]);
    expect(screen.getByTestId("cc-reasons-1").childElementCount).toBe(2);
    expect(error).not.toHaveBeenCalled();
    error.mockRestore();
  });

  it("keeps the matcher's words about the date when the row has no date to show", () => {
    open([
      invoice(1, null, { reasons: [EXACT, "outside 60-day date window"] }),
    ]);
    expect(row(1)).toHaveTextContent("No date");
    expect(row(1)).toHaveTextContent("more than 60 days apart");
  });

  it("shows the year of an invoice of another year", () => {
    open([invoice(1, "2025-12-19")]);
    expect(row(1)).toHaveTextContent("19 Dec 2025");
  });

  it("ticks what ties the transfer to the client", () => {
    open([
      invoice(1, "2026-12-03", {
        reasons: [EXACT, "payer name ~ client (92%)"],
      }),
      invoice(2, "2026-12-19"),
    ]);
    const reasons = screen.getByTestId("cc-reasons-1");
    expect(reasons).toHaveTextContent("Same name as the payer");
    expect(reasons.querySelector("svg")).not.toBeNull();
  });

  it("draws the suggested invoice as the list does, with its amount", () => {
    open([invoice(1, "2026-12-19")], { pair: true });
    expect(screen.getByTestId("cc-opened")).toHaveTextContent(
      "19 Dec Contoh 1 KITAS extension · INV-1Same amount",
    );
    expect(screen.queryByTestId("cc-cand-1")).toBeNull();
  });
});

describe("the line that says the order", () => {
  const line = () => screen.queryByTestId("cc-nearest-first");

  it("says it when the rows do run from the nearest date, before or after, to the farthest", () => {
    open([
      invoice(1, "2026-12-19"),
      invoice(2, "2026-12-26"),
      invoice(3, "2026-11-12"),
      invoice(4, null),
    ]);
    expect(line()).toHaveTextContent("Dated closest to 22 Dec first");
  });

  it("says nothing over a list cut at twenty: one left out may be nearer", () => {
    const twenty = Array.from({ length: 20 }, (_, i) =>
      invoice(i + 1, "2026-12-19"),
    );
    open(twenty.slice(1));
    expect(line()).not.toBeNull();
    cleanup();
    // An older server does not count them: a full list then says nothing.
    for (const counted of [21, undefined]) {
      open(twenty, { counted });
      expect(screen.getByText("Same amount (20)")).toBeInTheDocument();
      expect(line()).toBeNull();
      cleanup();
    }
  });

  it("says it over a full list when every counted invoice of the amount is in it", () => {
    const others = (n: number) =>
      Array.from({ length: n }, (_, i) =>
        invoice(i + 50, "2026-12-21", {
          invoice_amount_idr: 9_000_000,
          amount_delta_idr: -1_500_000,
          reasons: ["possible partial payment"],
        }),
      );
    const two = [invoice(1, "2026-12-19"), invoice(2, "2026-11-12")];
    open([...two, ...others(18)], { counted: 2 });
    expect(line()).toHaveTextContent("Dated closest to 22 Dec first");
    cleanup();
    open([...two, ...others(18)], { counted: 3 });
    expect(line()).toBeNull();
    cleanup();
    // The count is of the receiving company's own invoices: another company's never fills it.
    const foreign = invoice(3, "2026-12-22", { other_company: true });
    open([foreign, ...two, ...others(17)], { counted: 3 });
    expect(line()).toBeNull();
    cleanup();
    open([foreign, ...two, ...others(17)], { counted: 2 });
    expect(line()).not.toBeNull();
  });

  it.each([
    ["another reason put a farther one first", ["2026-12-03", "2026-12-19"]],
    ["there is one row", ["2026-12-19"]],
    ["no row has a date", [null, null]],
  ])("says nothing when %s", (_why, dates) => {
    open(dates.map((date, i) => invoice(i + 1, date)));
    expect(line()).toBeNull();
  });
});

describe("the invoices of another amount", () => {
  const five = [1, 2, 3, 4, 5].map((id) => invoice(id, "2026-12-19"));
  const other = invoice(9, "2026-12-20", {
    invoice_amount_idr: 9_000_000,
    amount_delta_idr: -1_500_000,
    reasons: ["possible partial payment"],
  });

  it("says no order over a list that keeps a nearer invoice behind its link", () => {
    const far = (id: number, issued: string) => ({
      ...other,
      invoice_id: id,
      invoice_issued_at: issued,
    });
    open([
      ...five.slice(0, 3),
      far(6, "2026-12-12"),
      far(7, "2026-11-12"),
      far(8, "2026-12-21"),
    ]);
    const title = screen.getByText("Different amount (3)");
    expect(
      within(title.parentElement!).queryByTestId("cc-nearest-first"),
    ).toBeNull();
  });

  it("leaves no heading over an empty list: the link says what it opens", () => {
    open([...five, other]);
    expect(screen.queryByText(/^Different amount/)).toBeNull();
    const link = screen.getByTestId("cc-more-open");
    expect(link).toHaveTextContent("Show 1 invoice with a different amount");
    fireEvent.click(link);
    expect(screen.getByText("Different amount (1)")).toBeInTheDocument();
    expect(row(9)).toHaveTextContent("9.000.000");
  });
});

describe("paid invoices that cannot take the transfer", () => {
  it("can narrow the list without choosing any invoice or dropping an unknown verdict", () => {
    open([], {
      recorded: [
        invoice(1, "2026-12-19", { link_allowed: false }),
        invoice(2, "2026-12-19", { link_allowed: true }),
        invoice(3, "2026-12-19"),
      ],
    });
    expect(row(1)).toHaveTextContent("Cannot link");
    const toggle = screen.getByRole("checkbox", { name: /Hide 1 invoice/ });
    fireEvent.click(toggle);
    expect(screen.queryByTestId("cc-cand-1")).toBeNull();
    for (const id of [2, 3])
      expect(within(row(id)).getByRole("radio")).not.toBeChecked();
    fireEvent.click(toggle);
    expect(within(row(1)).getByRole("radio")).not.toBeChecked();
  });

  it("keeps the reasons visible when every listed link is refused", () => {
    open([], { recorded: [invoice(1, "2026-12-19", { link_allowed: false })] });
    expect(row(1)).toHaveTextContent("Cannot link");
    expect(screen.queryByRole("checkbox", { name: /Hide/ })).toBeNull();
  });
});
