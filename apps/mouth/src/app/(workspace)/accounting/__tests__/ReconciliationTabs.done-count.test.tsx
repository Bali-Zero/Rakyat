import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { DoneTodayResponse } from "@/lib/api/workspace/accounting.api";
import { ReconciliationTabs } from "../_components/ReconciliationTabs";

/** A done-today answer with `total` transfers and, when given, a cash list of that length. */
const answer = (total: number, cash?: number): DoneTodayResponse =>
  ({
    day: "2026-12-04",
    timezone: "Asia/Makassar",
    counts: { confirmed: total, linked: 0, ignored: 0, set_aside: 0, total },
    items: [],
    truncated: false,
    ...(cash === undefined
      ? {}
      : { cash_receipts: Array.from({ length: cash }, (_, i) => ({ cashout_id: i + 1 })) }),
  }) as unknown as DoneTodayResponse;

const show = (done: DoneTodayResponse | null) =>
  render(
    <ReconciliationTabs
      active="todo"
      count={5}
      loaded
      done={done}
      doneUnavailable={false}
      onSelect={vi.fn()}
      onOpenMoneyOut={vi.fn()}
    />,
  );

const badge = () => screen.getByTestId("cc-count-done").textContent;

describe("ReconciliationTabs: the number on Done today counts every row of the day", () => {
  it("adds the day's cash receipts to its transfers", () => {
    show(answer(2, 1));
    expect(badge()).toBe("3");
  });

  it("counts cash receipts on a day with no transfer", () => {
    show(answer(0, 2));
    expect(badge()).toBe("2");
  });

  it("an empty cash list adds nothing", () => {
    show(answer(2, 0));
    expect(badge()).toBe("2");
  });

  it("counts the transfers alone when the answer has no cash list (older backend)", () => {
    show(answer(2));
    expect(badge()).toBe("2");
  });

  it("shows no number until the day is loaded", () => {
    show(null);
    expect(screen.queryByTestId("cc-count-done")).toBeNull();
    expect(screen.getByTestId("cc-tab-done")).toHaveTextContent("Done today");
  });
});
