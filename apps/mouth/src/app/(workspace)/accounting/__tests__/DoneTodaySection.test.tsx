import { readFileSync } from "node:fs";
import { join } from "node:path";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
  act,
} from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import {
  DoneTodayList,
  useDoneToday,
  type DoneTodayUndo,
} from "../_components/DoneTodaySection";
import {
  accountingApi,
  type DoneTodayItem,
  type DoneTodayResponse,
} from "@/lib/api/workspace/accounting.api";
import { logger } from "@/lib/logger";
import { NO_INVOICE_NUMBER } from "../_components/CandidateIdentity";

const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger", () => ({ logger: { error: vi.fn() } }));
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getDoneToday: vi.fn(),
    getSummary: vi.fn(),
    getCashout: vi.fn(),
    getBankTransactions: vi.fn(),
    getReconciliationInbox: vi.fn(),
    linkRecorded: vi.fn(),
    ignoreTransaction: vi.fn(),
    reopenTransaction: vi.fn(),
    undoConfirmation: vi.fn(),
    getMatchCandidates: vi.fn(),
    confirm: vi.fn(),
    exportSheet: vi.fn(),
    importCashout: vi.fn(),
    previewBankStatement: vi.fn(),
    importBankStatement: vi.fn(),
  },
}));

const api = vi.mocked(accountingApi);
const log = vi.mocked(logger.error);
const source = readFileSync(
  join(
    process.cwd(),
    "src/app/(workspace)/accounting/_components/DoneTodaySection.tsx",
  ),
  "utf8",
);
const css = readFileSync(join(process.cwd(), "src/app/globals.css"), "utf8");

const item = (over: Partial<DoneTodayItem> = {}): DoneTodayItem => ({
  txn_id: 1,
  action: "confirmed",
  done_at: "2026-11-18T11:15:42+08:00",
  txn_date: "2026-11-17",
  amount_idr: 4000000,
  description: "TRF PT CONTOH SATU",
  invoice_number: "INV-000000-00001",
  client_name: "PT CONTOH SATU",
  ...over,
});
const body = (
  items: DoneTodayItem[] = [item()],
  over: Partial<DoneTodayResponse> = {},
): DoneTodayResponse => ({
  day: "2026-11-18",
  timezone: "Asia/Makassar",
  counts: {
    confirmed: items.length,
    linked: 0,
    ignored: 0,
    total: items.length,
  },
  items,
  truncated: false,
  ...over,
});
const deferred = <T,>() => {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
};
const notFound = () =>
  Object.assign(new Error("Not Found"), { statusCode: 404 });
function Harness({ version }: { version: number }) {
  const { data, status, unavailable, retry } = useDoneToday(version);
  if (unavailable) return null;
  return (
    <>
      <p data-testid="done-count">
        Done today{data ? ` · ${data.counts.total}` : ""}
      </p>
      <DoneTodayList data={data} status={status} onRetry={() => void retry()} />
    </>
  );
}
const DoneTodaySection = Harness;
const header = () => screen.getByTestId("done-count");
const open = () => undefined;
const loaded = async (total: number) =>
  waitFor(() => expect(header()).toHaveTextContent(`Done today · ${total}`));

beforeEach(() => {
  vi.clearAllMocks();
  api.getDoneToday.mockResolvedValue(body());
});

describe("DoneTodaySection", () => {
  it("identifies the receiving company on the marked confirmation only", () => {
    const data = body([
      item({
        other_company: {
          receiver: "Example Receiver",
          issuer: "Example Issuer",
        },
      }),
      item({ txn_id: 2, other_company: null }),
    ]);
    render(<DoneTodayList data={data} status="ok" onRetry={vi.fn()} />);
    expect(screen.getByTestId("done-today-item-1")).toHaveTextContent(
      "Paid on Example Receiver's account",
    );
    expect(screen.getByTestId("done-today-item-2")).not.toHaveTextContent(
      "Paid on",
    );
  });

  it("F1: mount sends exactly one load and no other request", async () => {
    const { container } = render(<DoneTodaySection version={0} />);
    await loaded(1);
    expect(api.getDoneToday).toHaveBeenCalledTimes(1);
    for (const [name, mock] of Object.entries(api)) {
      if (name !== "getDoneToday") expect(mock).not.toHaveBeenCalled();
    }
    expect(container.children).toHaveLength(2);
    expect(container.firstElementChild).toBe(header());
    expect(container.lastElementChild).toContainElement(
      screen.getByTestId("done-today-item-1"),
    );
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("F2/F3: the count and list show after the load", async () => {
    render(<DoneTodaySection version={0} />);
    await loaded(1);
    expect(screen.getByTestId("done-today-item-1")).toBeInTheDocument();
    expect(screen.getByText("Today, 2026-11-18 (WITA)")).toBeInTheDocument();
  });

  it("F4: entries keep their order and show time, label, memo, date, amount, invoice and client", async () => {
    api.getDoneToday.mockResolvedValue(
      body([
        item({
          txn_id: 3,
          done_at: "2026-11-18T23:45:10+08:00",
          client_name: "PT KLIEN DUA",
        }),
        item({
          txn_id: 2,
          action: "linked",
          description: "TRF LINK",
          invoice_number: "   ",
          client_name: "  ",
        }),
        item({
          txn_id: 1,
          action: "ignored",
          description: "TRF IGNORE",
          invoice_number: "INV-IGNORED",
          client_name: "PT IGNORED",
        }),
      ]),
    );
    render(<DoneTodaySection version={0} />);
    await loaded(3);
    open();
    const entries = screen.getAllByTestId(/^done-today-item-/);
    expect(entries.map((e) => e.dataset.testid)).toEqual([
      "done-today-item-3",
      "done-today-item-2",
      "done-today-item-1",
    ]);
    const first = within(entries[0]);
    expect(first.getByText("Confirmed")).toBeInTheDocument();
    expect(entries[0].textContent).toContain("23:45 · Confirmed");
    expect(first.getByText("TRF PT CONTOH SATU")).toBeInTheDocument();
    expect(entries[0].textContent).toContain("bank date Tue 17 Nov");
    expect(first.getByText(/4\.000\.000|4,000,000/)).toBeInTheDocument();
    expect(
      first.getByText("PT KLIEN DUA · INV-000000-00001"),
    ).toBeInTheDocument();
    const second = within(entries[1]);
    expect(second.getByText("Linked")).toBeInTheDocument();
    expect(second.getByText("No invoice number")).toBeInTheDocument();
    expect(entries[1].textContent).not.toMatch(/·\s*$/m);
    const third = within(entries[2]);
    expect(third.getByText("Ignored")).toBeInTheDocument();
    expect(entries[2].textContent).not.toContain("INV-IGNORED");
    expect(entries[2].textContent).not.toContain("PT IGNORED");
    expect(entries[2].textContent).not.toContain("No invoice number");
  });

  it.each([
    "weird",
    "toString",
    "constructor",
    "__proto__",
    "valueOf",
    "hasOwnProperty",
  ])(
    "F4: the unknown action %s reads Done and shows no invoice or client line",
    async (action) => {
      api.getDoneToday.mockResolvedValue(
        body([
          item({
            txn_id: 5,
            action: action as never,
            description: "TRF MEMO SATU",
          }),
        ]),
      );
      render(<DoneTodaySection version={0} />);
      await loaded(1);
      open();
      const entry = screen.getByTestId("done-today-item-5");
      expect(within(entry).getByText("Done")).toBeInTheDocument();
      expect(entry.textContent).toContain(
        "11:15 · Done · bank date Tue 17 Nov",
      );
      expect(entry.textContent).not.toContain("INV-000000-00001");
      expect(entry.textContent).not.toContain("No invoice number");
      expect(entry.textContent).not.toContain("PT CONTOH SATU");
    },
  );

  it.each([
    "yesterday",
    "T10:20",
    "18/11/2026T10:20",
    "2026-11-18 10:20:00+08:00",
    "x2026-11-18T10:20",
    "2026-11-18T1:20",
    "2026-11-18T10:2",
    "2026-11-18T100:20",
    "2026-111-18T10:20",
    "12026-11-18T10:20",
  ])("F4: done_at %j has no pattern, so no time shows", async (doneAt) => {
    api.getDoneToday.mockResolvedValue(
      body([item({ txn_id: 5, done_at: doneAt, description: "" })]),
    );
    render(<DoneTodaySection version={0} />);
    await loaded(1);
    open();
    const entry = screen.getByTestId("done-today-item-5");
    expect(within(entry).getByTestId("done-headline")).toHaveTextContent(
      "PT CONTOH SATU · INV-000000-00001",
    );
    expect(entry.textContent).not.toContain("(no memo)");
    expect(entry.textContent).not.toContain(":");
  });

  it("F4: confirmed and linked entries show their populated invoice number and client name", async () => {
    api.getDoneToday.mockResolvedValue(
      body([
        item({
          txn_id: 2,
          action: "linked",
          description: "TRF LINK",
          invoice_number: "INV-000000-00042",
          client_name: "PT KLIEN TIGA",
        }),
        item({
          txn_id: 1,
          action: "confirmed",
          description: "TRF CONFIRM",
          invoice_number: "INV-000000-00007",
          client_name: "PT KLIEN EMPAT",
        }),
      ]),
    );
    render(<DoneTodaySection version={0} />);
    await loaded(2);
    open();
    const linked = screen.getByTestId("done-today-item-2");
    expect(linked.textContent).toContain("PT KLIEN TIGA · INV-000000-00042");
    expect(linked.textContent).not.toContain("No invoice number");
    const confirmed = screen.getByTestId("done-today-item-1");
    expect(confirmed.textContent).toContain(
      "PT KLIEN EMPAT · INV-000000-00007",
    );
  });

  it("F3: the loading, empty and truncated texts", async () => {
    const d = deferred<DoneTodayResponse>();
    api.getDoneToday.mockReturnValueOnce(d.promise);
    render(<DoneTodaySection version={0} />);
    open();
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    await act(async () => d.resolve(body([])));
    expect(screen.getByText("Nothing done yet today.")).toBeInTheDocument();
    expect(screen.queryByText(/^Showing the latest/)).toBeNull();
  });

  it("F3: a truncated body says how many of how many", async () => {
    api.getDoneToday.mockResolvedValue(
      body([item({ txn_id: 1 }), item({ txn_id: 2 })], {
        truncated: true,
        counts: { confirmed: 7, linked: 0, ignored: 0, total: 7 },
      }),
    );
    render(<DoneTodaySection version={0} />);
    await loaded(7);
    open();
    expect(screen.getByText("Showing the latest 2 of 7.")).toBeInTheDocument();
  });

  it("F3/F6: a failed load shows the failure text and Try again sends exactly one load", async () => {
    api.getDoneToday.mockRejectedValueOnce(new Error("boom SENTINEL"));
    render(<DoneTodaySection version={0} />);
    open();
    expect(
      await screen.findByText("Could not load what was done today."),
    ).toBeInTheDocument();
    expect(header()).toHaveTextContent(/^Done today$/);
    expect(api.getDoneToday).toHaveBeenCalledTimes(1);
    const retry = deferred<DoneTodayResponse>();
    api.getDoneToday.mockReturnValueOnce(retry.promise);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    expect(
      screen.queryByText("Could not load what was done today."),
    ).toBeNull();
    await act(async () => retry.resolve(body()));
    await loaded(1);
    expect(api.getDoneToday).toHaveBeenCalledTimes(2);
    expect(screen.getByText("Today, 2026-11-18 (WITA)")).toBeInTheDocument();
  });

  it("F6: each failed load logs once with a fixed message and the error; no toast, no alert", async () => {
    const err = new Error("boom");
    api.getDoneToday.mockRejectedValueOnce(err);
    render(<DoneTodaySection version={0} />);
    open();
    await screen.findByText("Could not load what was done today.");
    expect(log).toHaveBeenCalledTimes(1);
    expect(log).toHaveBeenCalledWith(
      "accounting done-today load failed",
      {},
      err,
    );
    expect(toast.error).not.toHaveBeenCalled();
    expect(toast.success).not.toHaveBeenCalled();
    expect(screen.queryAllByRole("alert")).toHaveLength(0);
  });

  it("F1: a version change sends exactly one load", async () => {
    const { rerender } = render(<DoneTodaySection version={0} />);
    await loaded(1);
    rerender(<DoneTodaySection version={1} />);
    await waitFor(() => expect(api.getDoneToday).toHaveBeenCalledTimes(2));
    rerender(<DoneTodaySection version={1} />);
    expect(api.getDoneToday).toHaveBeenCalledTimes(2);
  });

  it("an older answer arriving after a newer one never replaces the data", async () => {
    const first = deferred<DoneTodayResponse>();
    const second = deferred<DoneTodayResponse>();
    api.getDoneToday
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise);
    const { rerender } = render(<DoneTodaySection version={0} />);
    rerender(<DoneTodaySection version={1} />);
    await act(async () => second.resolve(body([item({ txn_id: 2 })])));
    await loaded(1);
    await act(async () =>
      first.resolve(body([item({ txn_id: 8 }), item({ txn_id: 9 })])),
    );
    expect(header()).toHaveTextContent("Done today · 1");
    open();
    expect(screen.getByTestId("done-today-item-2")).toBeInTheDocument();
    expect(screen.queryByTestId("done-today-item-8")).toBeNull();
  });

  it("an older failure arriving after a newer success changes nothing", async () => {
    const first = deferred<DoneTodayResponse>();
    api.getDoneToday
      .mockReturnValueOnce(first.promise)
      .mockResolvedValueOnce(body());
    const { rerender } = render(<DoneTodaySection version={0} />);
    rerender(<DoneTodaySection version={1} />);
    await loaded(1);
    open();
    await act(async () => first.reject(notFound()));
    expect(screen.getByTestId("done-today-item-1")).toBeInTheDocument();
  });

  it("the data stays on screen during a reload and after a failed one", async () => {
    const { rerender } = render(<DoneTodaySection version={0} />);
    await loaded(1);
    open();
    const reload = deferred<DoneTodayResponse>();
    api.getDoneToday.mockReturnValueOnce(reload.promise);
    rerender(<DoneTodaySection version={1} />);
    await waitFor(() => expect(api.getDoneToday).toHaveBeenCalledTimes(2));
    expect(screen.queryByText("Loading…")).toBeNull();
    expect(screen.getByTestId("done-today-item-1")).toBeInTheDocument();
    await act(async () => reload.reject(new Error("boom")));
    expect(
      screen.queryByText("Could not load what was done today."),
    ).toBeNull();
    expect(screen.getByTestId("done-today-item-1")).toBeInTheDocument();
    expect(header()).toHaveTextContent("Done today · 1");
  });

  it("F5: a 404 renders nothing and no later version loads again", async () => {
    api.getDoneToday.mockRejectedValue(notFound());
    const { container, rerender } = render(<DoneTodaySection version={0} />);
    await waitFor(() => expect(container).toBeEmptyDOMElement());
    rerender(<DoneTodaySection version={1} />);
    rerender(<DoneTodaySection version={2} />);
    expect(container).toBeEmptyDOMElement();
    expect(api.getDoneToday).toHaveBeenCalledTimes(1);
  });

  it("F5: a 404 on a reload removes data already shown", async () => {
    const { container, rerender } = render(<DoneTodaySection version={0} />);
    await loaded(1);
    api.getDoneToday.mockRejectedValueOnce(notFound());
    rerender(<DoneTodaySection version={1} />);
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it("F3: a body whose items is not an array, or whose total is not a number, is a failed load", async () => {
    api.getDoneToday.mockResolvedValueOnce({ ...body(), items: "x" } as never);
    const { rerender } = render(<DoneTodaySection version={0} />);
    open();
    await screen.findByText("Could not load what was done today.");
    api.getDoneToday.mockResolvedValueOnce({
      ...body(),
      counts: { total: "3" },
    } as never);
    rerender(<DoneTodaySection version={1} />);
    await waitFor(() => expect(api.getDoneToday).toHaveBeenCalledTimes(2));
    await screen.findByText("Could not load what was done today.");
    expect(header()).toHaveTextContent(/^Done today$/);
  });

  it("F7: no write method is called and no control is disabled", async () => {
    const { unmount } = render(<DoneTodaySection version={0} />);
    await loaded(1);
    open();
    for (const [name, fn] of Object.entries(api)) {
      if (name !== "getDoneToday") expect(fn, name).not.toHaveBeenCalled();
    }
    expect(screen.queryAllByRole("alert")).toHaveLength(0);
    let checkedControls = 0;
    for (const b of screen.queryAllByRole("button")) {
      expect(b).toBeEnabled();
      checkedControls += 1;
    }

    unmount();
    api.getDoneToday.mockRejectedValueOnce(new Error("boom"));
    render(<DoneTodaySection version={1} />);
    await screen.findByRole("button", { name: "Try again" });
    for (const b of screen.getAllByRole("button")) {
      expect(b).toBeEnabled();
      checkedControls += 1;
    }
    expect(checkedControls).toBeGreaterThan(0);
    for (const [name, fn] of Object.entries(api)) {
      if (name !== "getDoneToday") expect(fn, name).not.toHaveBeenCalled();
    }
    expect(source).not.toContain("useWriteLock");
    expect(source).not.toContain("useToast");
  });

  it("F8: action labels use the state colours the spec names", async () => {
    api.getDoneToday.mockResolvedValue(
      body([
        item({ txn_id: 1, action: "confirmed" }),
        item({ txn_id: 2, action: "linked" }),
        item({ txn_id: 3, action: "ignored" }),
      ]),
    );
    render(<DoneTodaySection version={0} />);
    await loaded(3);
    open();
    expect(screen.getByText("Confirmed").className).toContain(
      "text-[var(--state-success)]",
    );
    expect(screen.getByText("Linked").className).toContain(
      "text-[var(--state-info)]",
    );
    expect(screen.getByText("Ignored").className).toContain(
      "text-[var(--bz-text-2)]",
    );
  });

  it("F8: every variable the source uses is allowed and declared in the theme; no family utility", () => {
    const allowed = new Set([
      "--bz-card",
      "--bz-card-hover",
      "--bz-text-1",
      "--bz-text-2",
      "--bz-border",
      "--state-success",
      "--state-info",
      "--state-danger",
    ]);
    const used = Array.from(source.matchAll(/var\((--[\w-]+)\)/g)).map(
      (m) => m[1],
    );
    expect(used.length).toBeGreaterThan(0);
    for (const name of used) {
      expect(allowed.has(name), `${name} is not an allowed variable`).toBe(
        true,
      );
      expect(css, name).toMatch(new RegExp(`^\\s*${name}\\s*:`, "m"));
    }
    expect(source).not.toMatch(
      /(?<![\w-])(?:bg|text|border|ring|divide|fill|stroke)-(?:card|muted|muted-foreground|foreground|background|popover|primary|secondary|accent|destructive|border|input)(?![\w-])/,
    );
  });

  it("F8: in every state, every variable a rendered class uses is one of the allowed ones", async () => {
    const allowed = new Set([
      "--bz-card",
      "--bz-card-hover",
      "--bz-text-1",
      "--bz-text-2",
      "--bz-border",
      "--state-success",
      "--state-info",
      "--state-danger",
    ]);
    const varsIn = (root: HTMLElement) => {
      const classes = Array.from(root.querySelectorAll("[class]"))
        .map((e) => e.getAttribute("class") ?? "")
        .join(" ");
      return Array.from(classes.matchAll(/var\((--[\w-]+)\)/g)).map(
        (m) => m[1],
      );
    };
    const check = (root: HTMLElement) => {
      const used = varsIn(root);
      expect(used.length).toBeGreaterThan(0);
      for (const name of used) {
        expect(allowed.has(name), `${name} is not allowed`).toBe(true);
      }
    };
    // failed initial load, expanded: the retry control
    api.getDoneToday.mockRejectedValueOnce(
      Object.assign(new Error("boom"), { statusCode: 500 }),
    );
    const failed = render(<DoneTodaySection version={0} />);
    open();
    await screen.findByRole("button", { name: "Try again" });
    check(failed.container);
    failed.unmount();
    // loading, expanded
    api.getDoneToday.mockReturnValueOnce(new Promise(() => {}));
    const loading = render(<DoneTodaySection version={0} />);
    open();
    check(loading.container);
    loading.unmount();
    // loaded with every action and a truncation line
    api.getDoneToday.mockResolvedValueOnce(
      body(
        [
          item({ txn_id: 1, action: "confirmed" }),
          item({ txn_id: 2, action: "linked" }),
          item({ txn_id: 3, action: "ignored" }),
          item({ txn_id: 4, action: "weird" as never }),
        ],
        { truncated: true },
      ),
    );
    const done = render(<DoneTodaySection version={0} />);
    await loaded(4);
    open();
    check(done.container);
  });
});

describe("DoneTodayList undo (owner rule b)", () => {
  const items = [
    item({ txn_id: 1, action: "confirmed" }),
    item({ txn_id: 2, action: "linked" }),
    item({ txn_id: 3, action: "ignored" }),
  ];
  const undo = (over: Partial<DoneTodayUndo> = {}): DoneTodayUndo => ({
    onUndo: vi.fn(),
    locked: false,
    error: null,
    ...over,
  });
  const list = (u?: DoneTodayUndo) =>
    render(
      <DoneTodayList
        data={body(items)}
        status="ok"
        onRetry={vi.fn()}
        undo={u}
      />,
    );

  it("every entry of the day gets Undo, and only when the page gives a way to undo", () => {
    const { unmount } = list(undo());
    expect(screen.getByTestId("done-today-undo-1")).toBeEnabled();
    expect(screen.getByTestId("done-today-undo-2")).toBeEnabled();
    expect(screen.getByTestId("done-today-undo-3")).toBeEnabled();
    unmount();
    list();
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("Undo asks first and says the email is not taken back; Keep it sends nothing", () => {
    const u = undo();
    list(u);
    fireEvent.click(screen.getByTestId("done-today-undo-1"));
    const ask = screen.getByRole("group", { name: "Undo this confirmation" });
    expect(ask).toHaveTextContent(
      "The transfer goes back to your to-do list, and the payment, the cash book row and the invoice's paid amount are taken back.",
    );
    expect(ask).toHaveTextContent("that email is not taken back");
    fireEvent.click(within(ask).getByRole("button", { name: "Keep it" }));
    expect(screen.queryByRole("group")).toBeNull();
    expect(u.onUndo).not.toHaveBeenCalled();
  });

  it("the second step undoes that transfer once and closes the question", () => {
    const u = undo();
    list(u);
    fireEvent.click(screen.getByTestId("done-today-undo-1"));
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-1"));
    expect(u.onUndo).toHaveBeenCalledTimes(1);
    expect(u.onUndo).toHaveBeenCalledWith({ key: "txn-1", txnId: 1 });
    expect(screen.queryByRole("group")).toBeNull();
  });

  it("while a write runs both steps are disabled", () => {
    const { rerender } = list(undo());
    fireEvent.click(screen.getByTestId("done-today-undo-1"));
    rerender(
      <DoneTodayList
        data={body(items)}
        status="ok"
        onRetry={vi.fn()}
        undo={undo({ locked: true })}
      />,
    );
    expect(screen.getByTestId("done-today-undo-confirm-1")).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Keep it" }));
    expect(screen.getByTestId("done-today-undo-1")).toBeDisabled();
  });

  it("a refusal shows under its own entry only", () => {
    render(
      <DoneTodayList
        data={body([...items, item({ txn_id: 4, action: "confirmed" })])}
        status="ok"
        onRetry={vi.fn()}
        undo={undo({ error: { key: "txn-4", message: "confirmed before today" } })}
      />,
    );
    const alerts = screen.getAllByRole("alert");
    expect(alerts).toHaveLength(1);
    expect(screen.getByTestId("done-today-item-4")).toContainElement(alerts[0]);
    expect(alerts[0]).toHaveTextContent("confirmed before today");
  });

  it("a set-aside entry is labelled Set aside in a neutral tone and is put back by a reopen", () => {
    const undo: DoneTodayUndo = { onUndo: vi.fn(), locked: false, error: null };
    render(
      <DoneTodayList
        data={body([item({ txn_id: 8, action: "set_aside", invoice_number: null, client_name: null })])}
        status="ok"
        onRetry={vi.fn()}
        undo={undo}
      />,
    );
    const entry = screen.getByTestId("done-today-item-8");
    const label = within(entry).getByText("Set aside");
    expect(label.className).toContain("--bz-text-2");
    expect(within(entry).queryByText("Done")).toBeNull();
    fireEvent.click(screen.getByTestId("done-today-undo-8"));
    const ask = screen.getByRole("group", { name: "Put this transfer back" });
    expect(ask).toHaveTextContent(
      "The transfer goes back to your to-do list. No money moves.",
    );
    fireEvent.click(within(ask).getByRole("button", { name: "Put it back" }));
    expect(undo.onUndo).toHaveBeenCalledWith({
      key: "txn-8",
      txnId: 8,
      reopen: true,
      linked: false,
    });
  });

  it("a link asks what its Undo takes back and is undone by a reopen", () => {
    const u = undo();
    list(u);
    fireEvent.click(screen.getByTestId("done-today-undo-2"));
    const ask = screen.getByRole("group", { name: "Undo this link" });
    expect(ask).toHaveTextContent(
      "The transfer goes back to your to-do list and the link's cash book row is cancelled. The amount paid on the invoice stays, and a case the link started stays started.",
    );
    // a link sent no email and took no payment: neither line is said
    expect(ask).not.toHaveTextContent("email");
    expect(ask).not.toHaveTextContent("waiting for payment");
    fireEvent.click(within(ask).getByRole("button", { name: "Undo link" }));
    expect(u.onUndo).toHaveBeenCalledTimes(1);
    expect(u.onUndo).toHaveBeenCalledWith({
      key: "txn-2",
      txnId: 2,
      reopen: true,
      linked: true,
    });
  });

  it("an ignored entry says no money moves; Keep it sends nothing", () => {
    const u = undo();
    list(u);
    fireEvent.click(screen.getByTestId("done-today-undo-3"));
    const ask = screen.getByRole("group", { name: "Put this transfer back" });
    expect(ask).toHaveTextContent(
      "The transfer goes back to your to-do list. No money moves.",
    );
    expect(ask).not.toHaveTextContent("email");
    fireEvent.click(within(ask).getByRole("button", { name: "Keep it" }));
    expect(u.onUndo).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("done-today-undo-3"));
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-3"));
    expect(u.onUndo).toHaveBeenCalledWith({
      key: "txn-3",
      txnId: 3,
      reopen: true,
      linked: false,
    });
  });
});

describe("DoneTodayList entry headline", () => {
  const cash = (over: Record<string, unknown> = {}) => ({
    log_id: 31,
    action: "cash_received" as const,
    done_at: "2026-11-18T10:05:00+08:00",
    txn_date: "2026-12-01",
    amount_idr: 1500000,
    description: "",
    invoice_number: "INV-000000-00002",
    client_name: "PT CONTOH DUA",
    ...over,
  });
  const show = (
    items: DoneTodayItem[],
    cashRows: ReturnType<typeof cash>[] = [],
  ) =>
    render(
      <DoneTodayList
        data={body(items, { cash_receipts: cashRows })}
        status="ok"
        onRetry={vi.fn()}
      />,
    );

  it("a confirmed row says client and invoice, with the bank line under the status line", () => {
    show([
      item({ txn_id: 1, description: "20261202BFS FR SAMPLE LONG BANK TEXT" }),
    ]);
    const row = screen.getByTestId("done-today-item-1");
    expect(within(row).getByTestId("done-headline")).toHaveTextContent(
      /^PT CONTOH SATU · INV-000000-00001$/,
    );
    const bank = within(row).getByTestId("done-bank-line");
    expect(bank).toHaveTextContent("20261202BFS FR SAMPLE LONG BANK TEXT");
    expect(bank).toHaveAttribute(
      "title",
      "20261202BFS FR SAMPLE LONG BANK TEXT",
    );
    expect(bank.className).toContain("truncate");
  });

  it("a confirmed row with no client name has the invoice number as its headline", () => {
    show([item({ txn_id: 1, client_name: null })]);
    expect(screen.getByTestId("done-headline")).toHaveTextContent(
      /^INV-000000-00001$/,
    );
  });

  it("a cash receipt with an empty description has no (no memo) and no bank line", () => {
    show([], [cash()]);
    const row = screen.getByTestId("done-today-cash-31");
    expect(row.textContent).not.toContain("(no memo)");
    expect(within(row).getByTestId("done-headline")).toHaveTextContent(
      /^PT CONTOH DUA · INV-000000-00002$/,
    );
    expect(within(row).queryByTestId("done-bank-line")).toBeNull();
  });

  it("an ignored row keeps the description as headline and has no bank line", () => {
    show([item({ txn_id: 4, action: "ignored", description: "TRF IGNORE" })]);
    const row = screen.getByTestId("done-today-item-4");
    expect(within(row).getByTestId("done-headline")).toHaveTextContent(
      /^TRF IGNORE$/,
    );
    expect(within(row).queryByTestId("done-bank-line")).toBeNull();
  });

  it("a transfer shows its bank date in words and a cash receipt shows the day alone", () => {
    show([item({ txn_id: 1, txn_date: "2026-12-01" })], [cash()]);
    const row = screen.getByTestId("done-today-item-1");
    expect(row.textContent).toContain("bank date Tue 1 Dec");
    expect(row.textContent).not.toContain("2026-12-01");
    const receipt = screen.getByTestId("done-today-cash-31");
    expect(receipt.textContent).toContain("Cash received · Tue 1 Dec");
    expect(receipt.textContent).not.toContain("bank date");
    expect(receipt.textContent).not.toContain("2026-12-01");
  });
});

describe("DoneTodayList narrow-row leftovers", () => {
  const show = (items: DoneTodayItem[]) =>
    render(
      <DoneTodayList data={body(items)} status="ok" onRetry={vi.fn()} />,
    );

  it("shows a client's missing invoice number in the invoice headline", () => {
    show([item({ invoice_number: null, client_name: "PT CONTOH SATU" })]);
    expect(screen.getByTestId("done-headline")).toHaveTextContent(
      `PT CONTOH SATU · ${NO_INVOICE_NUMBER}`,
    );
  });

  it("keeps an ignored empty description as the no-memo headline", () => {
    show([item({ action: "ignored", description: "" })]);
    expect(screen.getByTestId("done-headline")).toHaveTextContent("(no memo)");
  });

  it("uses a breakable headline for an invoice row", () => {
    show([item()]);
    const headline = screen.getByTestId("done-headline");
    expect(headline.className).toContain("break-words");
    expect(headline.className).not.toContain("truncate");
  });

  it("splits a transfer bank date into no-wrap pieces", () => {
    show([item({ txn_date: "2026-12-01" })]);
    expect(screen.getByText("bank date").className).toContain("whitespace-nowrap");
    expect(screen.getByText("Tue 1 Dec").className).toContain("whitespace-nowrap");
  });

  it("does not label a cash receipt day as a bank date", () => {
    render(
      <DoneTodayList
        data={body([], {
          cash_receipts: [
            {
              log_id: 31,
              action: "cash_received",
              done_at: "2026-11-18T10:05:00+08:00",
              txn_date: "2026-12-01",
              amount_idr: 1500000,
              description: "",
              invoice_number: "INV-000000-00002",
              client_name: "PT CONTOH DUA",
            },
          ],
        })}
        status="ok"
        onRetry={vi.fn()}
      />,
    );
    expect(screen.queryByText("bank date")).toBeNull();
  });

  it("a date of another year than the day shown names its year; the same year does not", () => {
    render(
      <DoneTodayList
        data={body(
          [
            item({ txn_id: 1, txn_date: "2025-10-01" }),
            item({ txn_id: 2, txn_date: "2026-11-16" }),
          ],
          {
            cash_receipts: [
              {
                log_id: 31,
                action: "cash_received",
                done_at: "2026-11-18T10:05:00+08:00",
                txn_date: "2025-12-31",
                amount_idr: 1500000,
                description: "",
                invoice_number: "INV-000000-00002",
                client_name: "PT CONTOH DUA",
              },
            ],
          },
        )}
        status="ok"
        onRetry={vi.fn()}
      />,
    );
    expect(screen.getByTestId("done-today-item-1").textContent).toContain(
      "bank date Wed 1 Oct 2025",
    );
    expect(screen.getByTestId("done-today-item-2").textContent).toContain(
      "bank date Mon 16 Nov",
    );
    expect(screen.getByTestId("done-today-item-2").textContent).not.toContain(
      "2026",
    );
    expect(screen.getByTestId("done-today-cash-31").textContent).toContain(
      "Cash received · Wed 31 Dec 2025",
    );
  });

  it("lets the amount drop under the words on a narrow row instead of over them", () => {
    show([item({ txn_id: 1, amount_idr: 12345678901 })]);
    const row = screen.getByTestId("done-today-item-1");
    const line = within(row).getByTestId("done-row-line");
    expect(line.className).toContain("flex-wrap");
    const words = within(row).getByTestId("done-headline").parentElement!;
    expect(words.parentElement).toBe(line);
    expect(words.className).toContain("flex-1");
    expect(words.className).toContain("basis-40");
    expect(words.className).toContain("min-w-0");
    const amount = within(row).getByTestId("done-amount");
    expect(amount.parentElement).toBe(line);
    expect(amount.className).toContain("ml-auto");
    expect(amount.className).toContain("shrink-0");
  });
});
