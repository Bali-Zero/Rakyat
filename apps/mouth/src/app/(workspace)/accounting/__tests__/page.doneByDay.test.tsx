/**
 * Done today on any day: the day control, an earlier day's confirmation and a cash receipt undone
 * by their log id, and the service's refusals in plain words. Data is invented.
 */

import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import AccountingPage from "../page";
import {
  DAY_UNSUPPORTED,
  DoneTodayList,
  dayInWords,
  shiftDay,
} from "../_components/DoneTodaySection";
import {
  accountingApi,
  type DoneTodayCash,
  type DoneTodayItem,
  type DoneTodayResponse,
} from "@/lib/api/workspace/accounting.api";
import { inboxItem } from "./fixtures";
import { TRANSFER_REOPENED } from "../_components/accountingMessages";

const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getSummary: vi.fn(),
    getCashout: vi.fn(),
    getBankTransactions: vi.fn(),
    getReconciliationInbox: vi.fn(),
    getDoneToday: vi.fn(),
    linkRecorded: vi.fn(),
    ignoreTransaction: vi.fn(),
    reopenTransaction: vi.fn(),
    undoConfirmation: vi.fn(),
    getMatchCandidates: vi.fn(),
    confirm: vi.fn(),
    exportSheet: vi.fn(),
    getSetAsideLabel: vi.fn(),
    getAgentChannel: vi.fn(),
    importCashout: vi.fn(),
    previewBankStatement: vi.fn(),
    importBankStatement: vi.fn(),
  },
}));

const api = vi.mocked(accountingApi);
const TODAY = "2026-11-18";
const EARLIER = "2026-11-17";

const item = (over: Partial<DoneTodayItem> = {}): DoneTodayItem => ({
  txn_id: 5,
  log_id: 41,
  action: "confirmed",
  done_at: `${EARLIER}T10:00:00+08:00`,
  txn_date: "2026-11-16",
  amount_idr: 4000000,
  description: "TRF CONTOH DUA",
  invoice_number: "INV-000000-00002",
  client_name: "PT CONTOH DUA",
  ...over,
});
const cash = (over: Partial<DoneTodayCash> = {}): DoneTodayCash => ({
  log_id: 77,
  action: "cash_received",
  done_at: `${EARLIER}T15:30:00+08:00`,
  txn_date: EARLIER,
  amount_idr: 1500000,
  description: "Cash slip",
  invoice_number: "INV-000000-00003",
  client_name: "PT CONTOH TIGA",
  ...over,
});
const day = (
  date: string,
  items: DoneTodayItem[] = [],
  cash_receipts: DoneTodayCash[] = [],
): DoneTodayResponse => ({
  day: date,
  timezone: "Asia/Makassar",
  counts: { confirmed: items.length, linked: 0, ignored: 0, total: items.length },
  items,
  truncated: false,
  cash_receipts,
});

let byDay: Record<string, DoneTodayResponse>;

beforeEach(() => {
  vi.resetAllMocks();
  byDay = {
    [TODAY]: day(TODAY, [item({ txn_id: 9, log_id: 90, done_at: `${TODAY}T09:00:00+08:00`, description: "TRF TODAY" })]),
    [EARLIER]: day(EARLIER, [item()], [cash()]),
  };
  api.getSummary.mockResolvedValue({
    income_idr: 0,
    outgoing_idr: 0,
    net_idr: 0,
    margin_total_idr: 0,
    by_type: [],
  } as never);
  api.getCashout.mockResolvedValue([]);
  api.getReconciliationInbox.mockResolvedValue([inboxItem({ txn_id: 7, description: "CONTOH TRANSFER" })]);
  api.getBankTransactions.mockResolvedValue([{ id: 1, txn_date: "2026-11-16" } as never]);
  api.getMatchCandidates.mockImplementation(async (id) => ({
    txn_id: id,
    transfer_amount_idr: 500000,
    candidates: [],
    recorded_candidates: [],
  }));
  api.getDoneToday.mockImplementation(async (_period, d) => byDay[d ?? TODAY]);
});

const openDone = async () => {
  render(<AccountingPage />);
  await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
  fireEvent.click(await screen.findByTestId("cc-tab-done"));
  await screen.findByTestId("done-day-nav");
};
const previous = async () => {
  fireEvent.click(screen.getByTestId("done-day-previous"));
  await screen.findByTestId("done-today-cash-77");
};
const lastDayAsked = () => api.getDoneToday.mock.calls.slice(-1)[0]?.[1];

describe("the day helpers", () => {
  it("move one day across a month and a year, and name the day in words", () => {
    expect(shiftDay("2026-03-01", -1)).toBe("2026-02-28");
    expect(shiftDay("2026-12-31", 1)).toBe("2027-01-01");
    expect(shiftDay("2028-03-01", -1)).toBe("2028-02-29");
    expect(dayInWords("2026-11-18")).toBe("Wed 18 Nov");
    expect(dayInWords("2026-12-03")).toBe("Thu 3 Dec");
  });
});

describe("Done today: the day control", () => {
  it("opens on today, named in words, with Next day disabled and no earlier day asked for", async () => {
    await openDone();
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Today · Wed 18 Nov");
    expect(screen.getByTestId("done-day-next")).toBeDisabled();
    expect(screen.getByTestId("done-day-previous")).toBeEnabled();
    expect(screen.getByText("‹ Previous day")).toBeInTheDocument();
    expect(screen.getByText("Next day ›")).toBeInTheDocument();
    expect(screen.getByTestId("done-today-item-9")).toBeInTheDocument();
    expect(api.getDoneToday).toHaveBeenCalledTimes(1);
    expect(lastDayAsked()).toBeUndefined();
  });

  it("Previous day asks for the day before and shows its rows and cash receipts under its name", async () => {
    await openDone();
    await previous();
    expect(lastDayAsked()).toBe(EARLIER);
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Tue 17 Nov");
    expect(screen.getByTestId("done-day-name")).not.toHaveTextContent("Today");
    expect(screen.getByTestId("done-day-next")).toBeEnabled();
    expect(screen.queryByTestId("done-today-item-9")).toBeNull();
    const row = screen.getByTestId("done-today-item-5");
    expect(row).toHaveTextContent("Confirmed");
    const receipt = screen.getByTestId("done-today-cash-77");
    expect(receipt).toHaveTextContent("Cash received");
    expect(receipt).toHaveTextContent("INV-000000-00003");
    expect(receipt).toHaveTextContent("PT CONTOH TIGA");
    expect(receipt).toHaveTextContent("Cash slip");
    expect(receipt).toHaveTextContent("15:30");
    // newest first, the two kinds in one list
    const order = screen.getAllByTestId(/^done-today-(item|cash)-/).map((e) => e.dataset.testid);
    expect(order).toEqual(["done-today-cash-77", "done-today-item-5"]);
    // the number on the tab is today's, so it is not shown beside another day's rows
    expect(screen.queryByTestId("cc-count-done")).toBeNull();
  });

  it("Next day comes back to today, and two days back asks for that day", async () => {
    byDay["2026-11-16"] = day("2026-11-16");
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-day-previous"));
    await waitFor(() => expect(lastDayAsked()).toBe("2026-11-16"));
    expect(await screen.findByText("Nothing was done on this day.")).toBeInTheDocument();
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Mon 16 Nov");
    fireEvent.click(screen.getByTestId("done-day-next"));
    await screen.findByTestId("done-today-cash-77");
    fireEvent.click(screen.getByTestId("done-day-next"));
    await screen.findByTestId("done-today-item-9");
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Today · Wed 18 Nov");
    expect(screen.getByTestId("done-day-next")).toBeDisabled();
  });

  it("never shows the rows of the old day under the name of the new one while it loads", async () => {
    byDay["2026-11-16"] = day("2026-11-16", [item({ txn_id: 6, log_id: 42 })]);
    await openDone();
    await previous();
    let release!: (v: DoneTodayResponse) => void;
    api.getDoneToday.mockImplementationOnce(
      () => new Promise<DoneTodayResponse>((res) => (release = res)),
    );
    fireEvent.click(screen.getByTestId("done-day-previous"));
    expect(await screen.findByText(/Loading/)).toBeInTheDocument();
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Mon 16 Nov");
    // the rows of Tue 17 Nov (an Undo on them would name the wrong day) are gone
    expect(screen.queryByTestId("done-today-item-5")).toBeNull();
    expect(screen.queryByTestId("done-today-cash-77")).toBeNull();
    expect(screen.queryByTestId("done-today-item-9")).toBeNull();
    release(byDay["2026-11-16"]);
    await screen.findByTestId("done-today-item-6");
  });
});

describe("Done today: Undo on any day", () => {
  it("a row of today sends its log id", async () => {
    api.undoConfirmation.mockResolvedValue({} as never);
    await openDone();
    fireEvent.click(screen.getByTestId("done-today-undo-9"));
    expect(screen.getByRole("group", { name: "Undo this confirmation" })).toHaveTextContent(
      "A case this payment started goes back to waiting for payment.",
    );
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-9"));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Confirmation undone"));
    expect(api.undoConfirmation).toHaveBeenCalledTimes(1);
    expect(api.undoConfirmation).toHaveBeenCalledWith({ logId: 90 });
  });

  it("an earlier day's confirmation is undone by its log id, says the case is left alone, and reloads that day", async () => {
    api.undoConfirmation.mockResolvedValue({} as never);
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-today-undo-5"));
    const ask = screen.getByRole("group", { name: "Undo this confirmation" });
    expect(ask).toHaveTextContent("The case itself is left as it is.");
    expect(ask).not.toHaveTextContent("goes back to waiting for payment");
    byDay[EARLIER] = day(EARLIER, [], [cash()]); // what that day reads after the undo
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-5"));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Confirmation undone"));
    expect(api.undoConfirmation).toHaveBeenCalledTimes(1);
    expect(api.undoConfirmation).toHaveBeenCalledWith({ logId: 41 });
    await waitFor(() => expect(api.getDoneToday.mock.calls.filter((c) => c[1] === EARLIER).length).toBe(2));
    await waitFor(() => expect(screen.queryByTestId("done-today-item-5")).toBeNull());
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Tue 17 Nov");
  });

  it("a cash receipt is undone by its log id and says what goes back", async () => {
    api.undoConfirmation.mockResolvedValue({} as never);
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-today-undo-cash-77"));
    const ask = screen.getByRole("group", { name: "Undo this cash receipt" });
    expect(ask).toHaveTextContent("cash book row is cancelled");
    expect(ask).toHaveTextContent("that email is not taken back");
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-cash-77"));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Cash receipt undone"));
    expect(api.undoConfirmation).toHaveBeenCalledTimes(1);
    expect(api.undoConfirmation).toHaveBeenCalledWith({ logId: 77 });
  });

  it("a row of an older backend (no log id) still undoes by its transfer", async () => {
    byDay[TODAY] = day(TODAY, [item({ txn_id: 9, log_id: undefined, done_at: `${TODAY}T09:00:00+08:00` })]);
    api.undoConfirmation.mockResolvedValue({} as never);
    await openDone();
    fireEvent.click(screen.getByTestId("done-today-undo-9"));
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-9"));
    await waitFor(() => expect(api.undoConfirmation).toHaveBeenCalledWith(9));
  });

  it.each([
    ["started_case", "This payment started the case and the team is working on it, so it can't be undone here. Ask Zero."],
    ["newer_entry_first", "A newer change was recorded on this case after this payment. Undo the newer change first, then this one."],
    ["link_reopened_since", "A linked transfer on this case was reopened after this payment, so it can no longer be undone here. Ask Zero."],
    ["undo_not_recordable", "This payment was confirmed before undo was available, so it can't be undone here. Ask Zero."],
  ])("the refusal %s of an earlier day's confirmation is shown under its own row", async (code, words) => {
    api.undoConfirmation.mockRejectedValue(Object.assign(new Error("refused"), { code }));
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-today-undo-5"));
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-5"));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(words);
    expect(screen.getByTestId("done-today-item-5")).toContainElement(alert);
    expect(within(screen.getByTestId("done-today-cash-77")).queryByRole("alert")).toBeNull();
    expect(toast.error).toHaveBeenCalledWith("Undo failed", words);
    expect(api.getDoneToday.mock.calls.filter((c) => c[1] === EARLIER)).toHaveLength(1);
  });

  it("the refusal of a cash receipt is shown under the cash row only", async () => {
    api.undoConfirmation.mockRejectedValue(Object.assign(new Error("refused"), { code: "newer_entry_first" }));
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-today-undo-cash-77"));
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-cash-77"));
    const alert = await screen.findByRole("alert");
    expect(screen.getByTestId("done-today-cash-77")).toContainElement(alert);
    expect(within(screen.getByTestId("done-today-item-5")).queryByRole("alert")).toBeNull();
  });
});

describe("Done today: a day the server does not answer, a revisit, a running write", () => {
  it("an answer for another day than the one asked is never shown as that day's list", async () => {
    await openDone();
    // an older backend ignores ?day= and answers today
    api.getDoneToday.mockImplementation(async () => byDay[TODAY]);
    fireEvent.click(screen.getByTestId("done-day-previous"));
    expect(await screen.findByText(DAY_UNSUPPORTED)).toBeInTheDocument();
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Tue 17 Nov");
    expect(screen.queryByTestId("done-today-item-9")).toBeNull();
    expect(screen.queryByRole("button", { name: /^Undo/ })).toBeNull();
    expect(api.undoConfirmation).not.toHaveBeenCalled();
  });

  it("revisiting an earlier day after Today shows no old rows while it reloads, and shows a failed reload", async () => {
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-day-next"));
    await screen.findByTestId("done-today-item-9");
    api.getDoneToday.mockImplementation(async (_p, d) => {
      if (d === EARLIER) throw new Error("boom");
      return byDay[TODAY];
    });
    fireEvent.click(screen.getByTestId("done-day-previous"));
    expect(await screen.findByText("Could not load what was done on this day.")).toBeInTheDocument();
    expect(screen.queryByTestId("done-today-item-5")).toBeNull();
    expect(screen.queryByTestId("done-today-cash-77")).toBeNull();
  });

  it("an earlier day the server does not know (404) says so and does not load forever", async () => {
    await openDone();
    api.getDoneToday.mockImplementation(async (_p, d) => {
      if (d) throw Object.assign(new Error("Not Found"), { statusCode: 404 });
      return byDay[TODAY];
    });
    fireEvent.click(screen.getByTestId("done-day-previous"));
    expect(await screen.findByText("Could not load what was done on this day.")).toBeInTheDocument();
    expect(screen.queryByText(/Loading/)).toBeNull();
  });

  it("the day cannot be changed while an undo runs", async () => {
    let finish!: (v: never) => void;
    api.undoConfirmation.mockImplementation(() => new Promise((res) => (finish = res as never)));
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-today-undo-5"));
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-5"));
    await waitFor(() => expect(screen.getByTestId("done-day-previous")).toBeDisabled());
    expect(screen.getByTestId("done-day-next")).toBeDisabled();
    finish({} as never);
    await waitFor(() => expect(screen.getByTestId("done-day-previous")).toBeEnabled());
    expect(screen.getByTestId("done-day-next")).toBeEnabled();
  });

  it("a refusal shown under a row is gone once the day is changed", async () => {
    api.undoConfirmation.mockRejectedValue(Object.assign(new Error("refused"), { code: "started_case" }));
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-today-undo-5"));
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-5"));
    await screen.findByRole("alert");
    fireEvent.click(screen.getByTestId("done-day-next"));
    await screen.findByTestId("done-today-item-9");
    fireEvent.click(screen.getByTestId("done-day-previous"));
    await screen.findByTestId("done-today-item-5");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("an empty earlier day under a chosen period says the period may hide transfers", async () => {
    byDay["2026-11-16"] = day("2026-11-16");
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-day-previous"));
    expect(await screen.findByText("Nothing was done on this day.")).toBeInTheDocument();
    expect(screen.getByTestId("done-day-period-note")).toHaveTextContent(
      "The period chosen above may hide some transfers.",
    );
  });

  it("with every date chosen there is no period note", () => {
    render(
      <DoneTodayList
        data={day("2026-11-16")}
        status="ok"
        onRetry={vi.fn()}
        dayNav={{ day: "2026-11-16", today: TODAY, onChange: vi.fn() }}
      />,
    );
    expect(screen.getByText("Nothing was done on this day.")).toBeInTheDocument();
    expect(screen.queryByTestId("done-day-period-note")).toBeNull();
  });
});

describe("DoneTodayList never renders rows under a day they are not of", () => {
  it("data of today under an earlier day's heading shows no rows and no Undo", () => {
    render(
      <DoneTodayList
        data={day(TODAY, [item({ txn_id: 9, log_id: 90 })])}
        status="ok"
        onRetry={vi.fn()}
        undo={{ onUndo: vi.fn(), locked: false, error: null }}
        dayNav={{ day: EARLIER, today: TODAY, onChange: vi.fn() }}
      />,
    );
    expect(screen.queryByTestId("done-today-item-9")).toBeNull();
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Tue 17 Nov");
  });
});

describe("Done today: a link, an ignore or a set aside put back from its own day", () => {
  it("an ignored row of today is reopened, never undone as a confirmation", async () => {
    byDay[TODAY] = day(TODAY, [
      item({
        txn_id: 12,
        log_id: 120,
        action: "ignored",
        done_at: `${TODAY}T09:30:00+08:00`,
        invoice_number: null,
        client_name: null,
        description: "TRF IGNORED",
      }),
    ]);
    api.reopenTransaction.mockResolvedValue({} as never);
    await openDone();
    fireEvent.click(await screen.findByTestId("done-today-undo-12"));
    expect(
      screen.getByRole("group", { name: "Put this transfer back" }),
    ).toHaveTextContent("No money moves.");
    byDay[TODAY] = day(TODAY, []); // what today reads once it is back in the inbox
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-12"));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith(TRANSFER_REOPENED),
    );
    expect(api.reopenTransaction).toHaveBeenCalledTimes(1);
    expect(api.reopenTransaction).toHaveBeenCalledWith(12);
    expect(api.undoConfirmation).not.toHaveBeenCalled();
    await waitFor(() =>
      expect(screen.queryByTestId("done-today-item-12")).toBeNull(),
    );
  });

  it("an earlier day's link is undone by a reopen, and that day reloads", async () => {
    byDay[EARLIER] = day(
      EARLIER,
      [item({ txn_id: 6, log_id: 60, action: "linked" })],
      [cash()],
    );
    api.reopenTransaction.mockResolvedValue({} as never);
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-today-undo-6"));
    const ask = screen.getByRole("group", { name: "Undo this link" });
    expect(ask).toHaveTextContent("a case the link started stays started");
    byDay[EARLIER] = day(EARLIER, [], [cash()]);
    fireEvent.click(within(ask).getByRole("button", { name: "Undo link" }));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith(TRANSFER_REOPENED),
    );
    expect(api.reopenTransaction).toHaveBeenCalledWith(6);
    expect(api.undoConfirmation).not.toHaveBeenCalled();
    await waitFor(() =>
      expect(
        api.getDoneToday.mock.calls.filter((c) => c[1] === EARLIER).length,
      ).toBe(2),
    );
    await waitFor(() =>
      expect(screen.queryByTestId("done-today-item-6")).toBeNull(),
    );
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Tue 17 Nov");
  });

  it("a refused reopen is shown under its own row and nothing reloads", async () => {
    byDay[EARLIER] = day(
      EARLIER,
      [
        item(),
        item({
          txn_id: 8,
          log_id: 80,
          action: "set_aside",
          invoice_number: null,
          client_name: null,
        }),
      ],
      [cash()],
    );
    api.reopenTransaction.mockRejectedValue(new Error("refused"));
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-today-undo-8"));
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-8"));
    const alert = await screen.findByRole("alert");
    expect(screen.getByTestId("done-today-item-8")).toContainElement(alert);
    expect(
      within(screen.getByTestId("done-today-item-5")).queryByRole("alert"),
    ).toBeNull();
    expect(toast.error).toHaveBeenCalledWith("Undo failed", expect.any(String));
    expect(toast.success).not.toHaveBeenCalled();
    expect(
      api.getDoneToday.mock.calls.filter((c) => c[1] === EARLIER),
    ).toHaveLength(1);
  });
});

describe("Done today: the tab's name and number are today's", () => {
  const tab = () => screen.getByTestId("cc-tab-done").textContent;

  it("says Done today with today's number, Done alone on another day, and Done today again on the way back", async () => {
    await openDone();
    expect(tab()).toBe("Done today1");
    await previous();
    expect(tab()).toBe("Done");
    expect(screen.getByRole("heading", { name: "Done on Tue 17 Nov" })).toBeInTheDocument();
    // the tab she is on, pressed again, changes nothing
    fireEvent.click(screen.getByTestId("cc-tab-done"));
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Tue 17 Nov");
    expect(screen.getByTestId("done-today-item-5")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("done-day-next"));
    await screen.findByTestId("done-today-item-9");
    expect(tab()).toBe("Done today1");
    expect(screen.getByRole("heading", { name: "Done today" })).toBeInTheDocument();
  });

  it("leaving the tab puts the day back: Done today opens on today", async () => {
    await openDone();
    await previous();
    const asked = api.getDoneToday.mock.calls.length;
    fireEvent.click(screen.getByTestId("cc-tab-todo"));
    expect(tab()).toBe("Done today1");
    fireEvent.click(screen.getByTestId("cc-tab-done"));
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Today · Wed 18 Nov");
    expect(screen.getByTestId("done-day-next")).toBeDisabled();
    expect(screen.getByTestId("done-today-item-9")).toBeInTheDocument();
    expect(screen.queryByTestId("done-today-item-5")).toBeNull();
    expect(tab()).toBe("Done today1");
    // today's list was already there: nothing is asked again, and no earlier day
    expect(api.getDoneToday.mock.calls.length).toBe(asked);
  });

  it("a refusal on another day does not follow her to today's row of the same transfer when she leaves the tab", async () => {
    // one transfer, two days: linked on 17 Nov, a payment on it confirmed today
    byDay[TODAY] = day(TODAY, [
      item({ txn_id: 5, log_id: 95, done_at: `${TODAY}T09:00:00+08:00` }),
    ]);
    byDay[EARLIER] = day(EARLIER, [item({ action: "linked" })], [cash()]);
    api.reopenTransaction.mockRejectedValue(
      new Error("Transaction 5 has confirmations: undo its confirmations first"),
    );
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-today-undo-5"));
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-5"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Payments were confirmed on this transfer",
    );
    fireEvent.click(screen.getByTestId("cc-tab-todo"));
    fireEvent.click(screen.getByTestId("cc-tab-done"));
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Today · Wed 18 Nov");
    expect(screen.getByTestId("done-today-item-5")).toHaveTextContent("Confirmed");
    expect(screen.queryByRole("alert")).toBeNull();
    // and it is not waiting for her on the day she left
    await previous();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("a refusal on today's own row is still there after a visit to To do", async () => {
    api.undoConfirmation.mockRejectedValue(
      Object.assign(new Error("refused"), { code: "started_case" }),
    );
    await openDone();
    fireEvent.click(screen.getByTestId("done-today-undo-9"));
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-9"));
    await screen.findByRole("alert");
    fireEvent.click(screen.getByTestId("cc-tab-todo"));
    fireEvent.click(screen.getByTestId("cc-tab-done"));
    expect(
      within(screen.getByTestId("done-today-item-9")).getByRole("alert"),
    ).toBeInTheDocument();
  });

  it("leaving for the agent's tab puts the day back too", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT" as never);
    api.getAgentChannel.mockResolvedValue({
      label: "AGENT",
      configured: true,
      clients_count: 0,
      invoices: [],
      totals: { invoiced_idr: 0, paid_idr: 0, set_aside_count: 0, set_aside_idr: 0 },
    } as never);
    await openDone();
    await screen.findByTestId("cc-tab-agent");
    await previous();
    fireEvent.click(screen.getByTestId("cc-tab-agent"));
    expect(tab()).toBe("Done today1");
    fireEvent.click(screen.getByTestId("cc-tab-done"));
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Today · Wed 18 Nov");
  });

  it("says Done alone as soon as another day is asked, before its rows arrive, and drops their late answer", async () => {
    let arrive: ((r: DoneTodayResponse) => void) | undefined;
    api.getDoneToday.mockImplementation(async (_period, d) =>
      d === EARLIER
        ? new Promise<DoneTodayResponse>((res) => (arrive = res))
        : byDay[d ?? TODAY],
    );
    await openDone();
    fireEvent.click(screen.getByTestId("done-day-previous"));
    expect(tab()).toBe("Done");
    await waitFor(() => expect(arrive).toBeDefined());
    fireEvent.click(screen.getByTestId("cc-tab-todo"));
    expect(tab()).toBe("Done today1");
    fireEvent.click(screen.getByTestId("cc-tab-done"));
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Today · Wed 18 Nov");
    arrive!(byDay[EARLIER]);
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.getByTestId("done-today-item-9")).toBeInTheDocument();
    expect(screen.queryByTestId("done-today-item-5")).toBeNull();
    expect(tab()).toBe("Done today1");
  });

  it("left while an undo runs, the tab keeps its day: the answer is shown on the day it was asked", async () => {
    let refuse!: (e: Error) => void;
    api.undoConfirmation.mockImplementation(() => new Promise((_, rej) => (refuse = rej)));
    await openDone();
    await previous();
    fireEvent.click(screen.getByTestId("done-today-undo-5"));
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-5"));
    await waitFor(() => expect(screen.getByTestId("done-day-previous")).toBeDisabled());
    fireEvent.click(screen.getByTestId("cc-tab-todo"));
    // away from the tab, its name and number are today's whatever day it holds
    expect(tab()).toBe("Done today1");
    refuse(Object.assign(new Error("refused"), { code: "started_case" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("cc-tab-done"));
    expect(screen.getByTestId("done-day-name")).toHaveTextContent("Tue 17 Nov");
    expect(tab()).toBe("Done");
    expect(within(screen.getByTestId("done-today-item-5")).getByRole("alert")).toBeInTheDocument();
  });
});
