import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  groupCounts,
  inListOrder,
  TransferList,
} from "../_components/TransferList";
import { inboxItem } from "./fixtures";

const row = (txn_id: number, light: string) =>
  inboxItem({ txn_id, light: light as never });

const renderList = (
  rows: ReturnType<typeof row>[],
  openedId: number | null = null,
  onOpen = vi.fn(),
) => {
  render(<TransferList rows={rows} openedId={openedId} onOpen={onOpen} />);
  return { list: screen.getByRole("list", { name: "Transfers" }), onOpen };
};

const order = (list: HTMLElement) =>
  Array.from(list.querySelectorAll("li")).map(
    (li) =>
      li.getAttribute("data-testid") ??
      li.querySelector("button")?.getAttribute("data-testid"),
  );

describe("TransferList headings", () => {
  it("shows the three headings with their counts, recorded under ready and unknown under pick", () => {
    renderList([
      row(1, "green"),
      row(2, "recorded"),
      row(3, "yellow"),
      row(4, "mauve"),
      row(5, "red"),
    ]);
    expect(
      screen.getByRole("heading", { name: "Ready (2)" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Pick the invoice (2)" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Look for the invoice (1)" }),
    ).toBeInTheDocument();
  });

  it("shows no heading for an empty group", () => {
    renderList([row(1, "green"), row(2, "red")]);
    expect(screen.getByTestId("cc-group-ready")).toBeInTheDocument();
    expect(screen.getByTestId("cc-group-nomatch")).toBeInTheDocument();
    expect(screen.queryByTestId("cc-group-choose")).not.toBeInTheDocument();
  });

  it("shows only its own heading when one group has rows", () => {
    renderList([row(1, "yellow"), row(2, "yellow")]);
    expect(screen.getAllByRole("heading")).toHaveLength(1);
    expect(screen.getByTestId("cc-group-choose")).toHaveTextContent(
      "Pick the invoice (2)",
    );
  });

  it("puts each heading before the rows of its group and keeps the given order", () => {
    const { list } = renderList([
      row(1, "green"),
      row(2, "recorded"),
      row(3, "yellow"),
      row(4, "red"),
      row(5, "red"),
    ]);
    expect(order(list)).toEqual([
      "cc-group-ready",
      "inbox-row-1",
      "inbox-row-2",
      "cc-group-choose",
      "inbox-row-3",
      "cc-group-nomatch",
      "inbox-row-4",
      "inbox-row-5",
    ]);
  });

  it("gathers rows given out of group order under one heading each", () => {
    const { list } = renderList([
      row(1, "red"),
      row(2, "green"),
      row(3, "yellow"),
      row(4, "green"),
      row(5, "red"),
    ]);
    expect(order(list)).toEqual([
      "cc-group-ready",
      "inbox-row-2",
      "inbox-row-4",
      "cc-group-choose",
      "inbox-row-3",
      "cc-group-nomatch",
      "inbox-row-1",
      "inbox-row-5",
    ]);
  });

  it("keeps the headings inside the Transfers list, as non-buttons with the situation class and a dot", () => {
    const { list } = renderList([
      row(1, "green"),
      row(2, "yellow"),
      row(3, "red"),
    ]);
    const expected = {
      "cc-group-ready": "cc-s-confirm",
      "cc-group-choose": "cc-s-choose",
      "cc-group-nomatch": "cc-s-nomatch",
    };
    for (const [id, cls] of Object.entries(expected)) {
      const li = within(list).getByTestId(id);
      expect(li.tagName).toBe("LI");
      expect(li).toHaveClass(
        cls,
        "sticky",
        "top-0",
        "z-10",
        "bg-[var(--cc-wash)]",
      );
      expect(within(li).getByRole("heading").tagName).toBe("H2");
      expect(within(li).queryByRole("button")).not.toBeInTheDocument();
      expect(li.querySelector('span[aria-hidden="true"]')).toHaveClass(
        "rounded-full",
        "bg-[var(--cc-mark)]",
      );
    }
  });

  it("words the red group as an instruction, with no claim about amounts", () => {
    renderList([row(1, "red")]);
    const heading = screen.getByRole("heading");
    expect(heading).toHaveTextContent(/^Look for the invoice \(1\)$/);
    expect(heading).not.toHaveTextContent(/amount|fits|no invoice/i);
  });

  it("leaves room under the sticky heading for a row that focus scrolls to", () => {
    const { list } = renderList([row(1, "green"), row(2, "red")]);
    expect(list).toHaveClass("scroll-pt-9", "overflow-y-auto");
  });

  it("still opens a row on click and marks the opened row", () => {
    const { onOpen } = renderList([row(1, "green"), row(2, "red")], 2);
    fireEvent.click(screen.getByTestId("inbox-row-1"));
    expect(onOpen).toHaveBeenCalledWith(1);
    expect(screen.getByTestId("inbox-row-2")).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(screen.getAllByTestId("cc-marker")).toHaveLength(1);
    expect(screen.getByTestId("inbox-row-1")).not.toHaveAttribute(
      "aria-current",
    );
  });
});

describe("TransferList tap", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    document.getElementById("cc-opened")?.remove();
  });
  const screenOf = (phone: boolean, still = false) =>
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches:
        query === "(max-width: 767px)"
          ? phone
          : query === "(prefers-reduced-motion: reduce)" && still,
    }));
  const panel = () => {
    const opened = document.createElement("section");
    opened.id = "cc-opened";
    opened.scrollIntoView = vi.fn();
    document.body.append(opened);
    return opened;
  };

  it("takes her to the opened transfer on a phone", () => {
    screenOf(true);
    const opened = panel();
    const { onOpen } = renderList([row(1, "yellow"), row(2, "yellow")], 1);
    fireEvent.click(screen.getByTestId("inbox-row-2"));
    expect(onOpen).toHaveBeenCalledWith(2);
    expect(opened.scrollIntoView).toHaveBeenCalledWith({
      block: "start",
      behavior: "smooth",
    });
  });

  it("jumps without motion when she asked for less motion", () => {
    screenOf(true, true);
    const opened = panel();
    renderList([row(1, "yellow"), row(2, "yellow")], 1);
    fireEvent.click(screen.getByTestId("inbox-row-2"));
    expect(opened.scrollIntoView).toHaveBeenCalledWith({
      block: "start",
      behavior: "auto",
    });
  });

  it("leaves the page where it is from md up, where the panel sits beside the list", () => {
    screenOf(false);
    const opened = panel();
    const { onOpen } = renderList([row(1, "yellow"), row(2, "yellow")], 1);
    fireEvent.click(screen.getByTestId("inbox-row-2"));
    expect(onOpen).toHaveBeenCalledWith(2);
    expect(opened.scrollIntoView).not.toHaveBeenCalled();
  });
});

const paidRow = (
  txn_id: number,
  over: Partial<ReturnType<typeof inboxItem>> = {},
) =>
  inboxItem({
    txn_id,
    light: "yellow",
    open_candidates: 0,
    other_company_candidates: 0,
    recorded_candidates: 1,
    ...over,
  });

describe("a row to pick whose amount only paid invoices have", () => {
  it("goes under its own heading, after Pick the invoice and before Look for the invoice", () => {
    const { list } = renderList([
      paidRow(1),
      row(2, "yellow"),
      row(3, "red"),
      row(4, "green"),
      paidRow(5),
    ]);
    expect(order(list)).toEqual([
      "cc-group-ready",
      "inbox-row-4",
      "cc-group-choose",
      "inbox-row-2",
      "cc-group-paid",
      "inbox-row-1",
      "inbox-row-5",
      "cc-group-nomatch",
      "inbox-row-3",
    ]);
    expect(
      screen.getByRole("heading", { name: "Check the paid invoice (2)" }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("cc-group-paid")).toHaveClass("cc-s-choose");
    expect(screen.getByTestId("inbox-row-1")).toHaveClass("cc-s-choose");
  });

  it("stays under Pick the invoice when an open invoice has the amount too", () => {
    renderList([paidRow(1, { open_candidates: 1 })]);
    expect(screen.getByTestId("cc-group-choose")).toHaveTextContent(
      "Pick the invoice (1)",
    );
    expect(screen.queryByTestId("cc-group-paid")).toBeNull();
  });

  it("stays under Pick the invoice when the panel would promote another company's open invoice", () => {
    renderList([paidRow(1, { other_company_candidates: 1 })]);
    expect(screen.getByTestId("cc-group-choose")).toHaveTextContent(
      "Pick the invoice (1)",
    );
    expect(screen.queryByTestId("cc-group-paid")).toBeNull();
  });

  it("stays under Pick the invoice when the count is null (not counted on that row)", () => {
    renderList([paidRow(1, { other_company_candidates: null })]);
    expect(screen.getByTestId("cc-group-choose")).toHaveTextContent(
      "Pick the invoice (1)",
    );
    expect(screen.queryByTestId("cc-group-paid")).toBeNull();
  });

  it("stays under Pick the invoice when the count is absent (an older backend)", () => {
    renderList([paidRow(1, { other_company_candidates: undefined })]);
    expect(screen.getByTestId("cc-group-choose")).toHaveTextContent(
      "Pick the invoice (1)",
    );
    expect(screen.queryByTestId("cc-group-paid")).toBeNull();
  });

  it("is only a row to pick: a row to link or with no invoice keeps its group", () => {
    renderList([
      paidRow(1, { light: "recorded" }),
      paidRow(2, { light: "red" }),
      paidRow(3, { light: "green" }),
    ]);
    expect(screen.queryByTestId("cc-group-paid")).toBeNull();
    expect(screen.getByTestId("cc-group-ready")).toHaveTextContent("Ready (2)");
    expect(screen.getByTestId("cc-group-nomatch")).toHaveTextContent(
      "Look for the invoice (1)",
    );
  });

  it("is ordered and counted in its group by the helpers the page uses", () => {
    const rows = [
      paidRow(1),
      row(2, "red"),
      row(3, "yellow"),
      row(4, "recorded"),
      row(5, "green"),
    ];
    expect(inListOrder(rows).map((item) => item.txn_id)).toEqual([
      4, 5, 3, 1, 2,
    ]);
    expect(groupCounts(rows)).toEqual({
      ready: 2,
      review: 0,
      choose: 1,
      paid: 1,
      nomatch: 1,
    });
  });
});

describe("why a transfer needs a look", () => {
  it.each([
    [
      { applied_idr: 100, light: "red" },
      "Part of this transfer is already used.",
    ],
    [{ open_strong: 2 }, "More than one open invoice fits."],
    [
      { open_strong: 1, recorded_strong: 1 },
      "Both open and paid invoices fit.",
    ],
    [
      { recorded_strong: 1, recorded_candidates: 1 },
      "Check what is already recorded on the paid invoice.",
    ],
    [
      { recorded_candidates: 2, other_company_candidates: null },
      "2 paid invoices are close in amount. Check who paid and when.",
    ],
    [{ recorded_strong: 2 }, "Several paid invoices look possible."],
    [{ other_company_candidates: 1 }, "Check the company on the invoice."],
    [
      { open_candidates: 1, recorded_candidates: 3 },
      "1 open and 3 paid. The amounts are close. Check who paid and when.",
    ],
    [
      { recorded_candidates: 1 },
      "Check the payer and date on the paid invoice.",
    ],
    [{ open_candidates: 1 }, "Check the payer, date and amount."],
    [{ light: "red" }, "No clear match. Check the invoice number."],
  ] as const)("gives a reason inside the row for %j", (over, message) => {
    const { onOpen } = renderList([inboxItem(over)]);
    const button = screen.getByTestId("inbox-row-1");
    expect(button).toHaveTextContent(message);
    expect(button).toHaveTextContent("TRANSFER CONTOH");
    expect(screen.getAllByRole("button")).toHaveLength(1);
    expect(onOpen).not.toHaveBeenCalled();
  });

  it("keeps an open invoice suggestion free of review hints", () => {
    renderList([inboxItem({ light: "green", open_strong: 1 })]);
    expect(screen.getByTestId("inbox-row-1")).not.toHaveTextContent(/check/i);
  });

  it("keeps ready transfers out of the doubts and preserves the bank memo", () => {
    renderList([
      inboxItem({ light: "recorded", recorded_strong: 2, payer_name: "PAYER" }),
    ]);
    const button = screen.getByTestId("inbox-row-1");
    expect(button).toHaveTextContent("PAYER");
    expect(button).toHaveTextContent("TRANSFER CONTOH");
    expect(button).not.toHaveTextContent(/several|check/i);
  });
});

describe("bank clues", () => {
  it("counts each flagged transfer once and keeps the bank line and one action", () => {
    const rows = [
      row(1, "red"),
      inboxItem({
        txn_id: 2,
        review: { reason: "sender", clients: 3, set_aside: 8 },
      }),
      row(3, "yellow"),
      row(4, "green"),
      inboxItem({ txn_id: 5, light: "red", review: { reason: "refund" } }),
    ];
    const { onOpen } = renderList(rows);
    expect(inListOrder(rows).map((r) => r.txn_id)).toEqual([4, 2, 5, 3, 1]);
    expect(groupCounts(rows).review).toBe(2);
    expect(screen.getByText("Check the transfer (2)")).toBeInTheDocument();
    const button = screen.getByTestId("inbox-row-2");
    expect(button).toHaveTextContent("3 clients");
    expect(button).toHaveTextContent("8 transfers set aside");
    expect(button).toHaveTextContent("TRANSFER CONTOH");
    expect(screen.getByTestId("inbox-row-5")).toHaveTextContent("refund");
    expect(screen.getAllByRole("button")).toHaveLength(5);
    expect(onOpen).not.toHaveBeenCalled();
    fireEvent.click(button);
    expect(onOpen).toHaveBeenCalledWith(2);
  });

  it.each([
    [{ reason: "interest" }, "interest"],
    [{ reason: "sender", clients: 0, set_aside: 4 }, "4 transfers set aside"],
    [{ reason: "sender", clients: 2, set_aside: 0 }, "2 clients"],
    [
      { reason: "less", number: "INV-202606-00077" },
      "less than INV-202606-00077",
    ],
  ] as const)("shows the clue for %j", (review, label) => {
    renderList([inboxItem({ review })]);
    expect(screen.getByTestId("inbox-row-1")).toHaveTextContent(label);
  });

  it("keeps ready and partly used transfers in their original groups", () => {
    const review = { reason: "refund" } as const;
    renderList([
      inboxItem({ review, light: "green" }),
      inboxItem({ txn_id: 2, review, applied_idr: 100 }),
    ]);
    expect(screen.queryByTestId("cc-group-review")).toBeNull();
    expect(screen.queryByText(/refund/i)).toBeNull();
    expect(screen.getByTestId("inbox-row-2")).toHaveTextContent("already used");
  });
});
