/**
 * BankStatementUpload: two-step preview then import of the SAME File.
 * All names, accounts and amounts are invented.
 */

import {
  render,
  screen,
  waitFor,
  fireEvent,
  act,
} from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { BankStatementUpload } from "../_components/BankStatementUpload";
import {
  GENERIC_ERROR,
  PLAIN_STATEMENT,
} from "../_components/accountingMessages";
import { accountingApi } from "@/lib/api/workspace/accounting.api";
import { importFixture, previewFixture } from "./fixtures";

const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
const toastError = toast.error;
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    previewBankStatement: vi.fn(),
    importBankStatement: vi.fn(),
  },
}));

const preview = vi.mocked(accountingApi.previewBankStatement);
const doImport = vi.mocked(accountingApi.importBankStatement);

const csv = () =>
  new File(["contoh"], "statement-0000000000.csv", { type: "text/csv" });
const input = () => screen.getByTestId("bank-statement-input");
const choose = (f: File) =>
  fireEvent.change(input(), { target: { files: [f] } });

const deferred = <T,>() => {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
};

beforeEach(() => {
  vi.clearAllMocks();
});

describe("BankStatementUpload", () => {
  const company = { key: "sample", name: "Sample Company" };
  const partial = () =>
    previewFixture({
      partial: true,
      company,
      account: { number: "0000000017", name: "Sample Company" },
      balance_check: { ok: null, mismatch_positions: [] },
      opening_balance: null,
      closing_balance: null,
      history_segments: null,
    });

  it("keeps the two actions together when the bank date wraps", () => {
    render(
      <BankStatementUpload
        title="Accounting"
        status={<span>Statement status</span>}
        action={<button type="button">Record cash received</button>}
        onImported={vi.fn()}
      />,
    );
    const cash = screen.getByRole("button", { name: "Record cash received" });
    const upload = screen.getByRole("button", { name: "Upload statement" });
    expect(cash.nextElementSibling).toBe(upload);
    expect(upload.parentElement).toHaveClass("flex-nowrap", "shrink-0");
    expect(upload.parentElement).not.toContainElement(
      screen.getByText("Statement status"),
    );
  });

  it.each([0, 1])("labels one new movement with %i stored", async (stored) => {
    const report = previewFixture({
      company,
      row_count: stored + 1,
      stored: { rows: stored, uploaded_at: null, uploaded_by: null },
    });
    preview.mockResolvedValue(report);
    doImport.mockResolvedValue({
      ...importFixture({ company, rows_inserted: 1, rows_duplicate: stored }),
      ...report,
    });
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    const name = stored ? "Import 1 new transaction" : "Import 1 transaction";
    const button = await screen.findByRole("button", { name });
    if (stored) {
      expect(screen.getByText("1 new transaction, 1 already in Kita.")).toBeVisible();
    }
    fireEvent.click(button);
    const ending = stored ? " 1 was already in Kita." : "";
    expect(
      await screen.findByText(`1 transaction added to Sample Company.${ending}`),
    ).toBeVisible();
  });

  it("names the only stored transaction without offering to import it again", async () => {
    preview.mockResolvedValue(
      previewFixture({
        row_count: 1,
        stored: { rows: 1, uploaded_at: null, uploaded_by: null },
      }),
    );
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    expect(
      await screen.findByText(
        "Already in Kita. The transaction in this file was stored. Nothing to do.",
      ),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Import/ })).toBeNull();
  });

  it("requires a fresh confirmation of the proposed BNI account for each partial CSV", async () => {
    preview.mockResolvedValue(partial());
    doImport.mockResolvedValue(importFixture({ company }));
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    const first = await screen.findByRole("checkbox", { name: /BNI.*0000000017/ });
    expect(screen.getByText(/partial export/i)).toBeVisible();
    expect(screen.queryByText(/does not add up|^OK$|Statement of/)).toBeNull();
    expect(screen.getByRole("button", { name: /Import 3/ })).toBeDisabled();
    fireEvent.click(first);
    expect(screen.getByRole("button", { name: /Import 3/ })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: /Cancel/ }));
    const second = csv();
    choose(second);
    const fresh = await screen.findByRole("checkbox", { name: /BNI.*0000000017/ });
    expect(fresh).not.toBeChecked();
    expect(doImport).not.toHaveBeenCalled();
    fireEvent.click(fresh);
    fireEvent.click(screen.getByRole("button", { name: /Import 3/ }));
    await screen.findByText(/transactions added/);
    expect(doImport).toHaveBeenCalledExactlyOnceWith(second, "0000000017");
  });

  it("can save a full statement when all movements exist but their balances are missing", async () => {
    const report = previewFixture({ company, balances_to_verify: 3 });
    report.stored.rows = report.row_count;
    preview.mockResolvedValue(report);
    doImport.mockResolvedValue(
      importFixture({ company, rows_inserted: 0, rows_duplicate: 3, balances_verified: 3 }),
    );
    const onImported = vi.fn();
    const onRecognised = vi.fn();
    render(<BankStatementUpload onImported={onImported} onRecognised={onRecognised} />);
    const pdf = new File(["test"], "full.pdf", { type: "application/pdf" });
    choose(pdf);
    const save = await screen.findByRole("button", { name: "Save full statement" });
    expect(screen.getByText(/no new transactions will be added/i)).toBeVisible();
    expect(screen.queryByText(/Already in Kita|Import 0/)).toBeNull();
    expect(onRecognised).not.toHaveBeenCalled();
    expect(doImport).not.toHaveBeenCalled();
    fireEvent.click(save);
    expect(await screen.findByText(/Full statement saved.*3 balances verified/)).toBeVisible();
    expect(doImport).toHaveBeenCalledExactlyOnceWith(pdf);
    expect(onImported).toHaveBeenCalledExactlyOnceWith(company.key);
  });

  it("reports a repeated BNI inquiry without offering another import", async () => {
    const report = partial();
    report.stored.rows = report.row_count;
    preview.mockResolvedValue(report);
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    expect(await screen.findByText(/Already in Kita/)).toBeVisible();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.queryByRole("button", { name: /Import/ })).toBeNull();
    expect(doImport).not.toHaveBeenCalled();
  });
  const gap = { after: "2026-11-25T16:05:00", before: "2026-11-26T11:58:00" };
  const missing = "Missing from this account's history: nothing between Wed 25 Nov 16:05 and Thu 26 Nov 11:58. Download that period from the bank and upload it.";
  const undated = "Part of this account's history is missing. Download the full period from the bank and upload it.";

  it("U0: the input takes a PDF as well as a CSV, a PDF is previewed like a CSV, and the page names the formats", async () => {
    preview.mockResolvedValue(previewFixture());
    render(<BankStatementUpload onImported={vi.fn()} />);
    expect(input().getAttribute("accept")).toMatch(/\.csv/);
    expect(input().getAttribute("accept")).toMatch(/\.pdf/);
    expect(
      screen.getByText(
        /CIMB Niaga.*Mandiri.*BNI.*CSV.*Mandiri.*BNI.*Permata.*PDF.*IDR/,
      ),
    ).toBeInTheDocument();
    const pdf = new File(["contoh"], "statement-0000000000.pdf", {
      type: "application/pdf",
    });
    choose(pdf);
    await screen.findByRole("button", { name: /import 3 transactions/i });
    expect(preview).toHaveBeenCalledWith(pdf);
  });

  it("U1: preview on choose; import is not called until the user clicks Import", async () => {
    preview.mockResolvedValue(previewFixture());
    render(<BankStatementUpload onImported={vi.fn()} />);
    expect(screen.getByLabelText(/upload bank statement \(csv or pdf\)/i)).toBe(
      input(),
    );
    const f = csv();
    choose(f);

    await screen.findByRole("button", { name: /import 3 transactions/i });
    expect(preview).toHaveBeenCalledTimes(1);
    expect(doImport).not.toHaveBeenCalled();

    expect(screen.getByText(/0000000000 · CONTOH PT/)).toBeInTheDocument();
    expect(screen.getByText("2026-01-02 to 2026-01-30")).toBeInTheDocument();
    expect(screen.getByText("OK")).toBeInTheDocument();
    expect(screen.getByText("transfer in")).toBeInTheDocument();
    expect(doImport).not.toHaveBeenCalled();
  });

  it("an account the bank gives by number only shows the number alone", async () => {
    preview.mockResolvedValue(
      previewFixture({ account: { number: "0000000000", name: "" } }),
    );
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    await screen.findByRole("button", { name: /import 3 transactions/i });
    expect(screen.getByText("0000000000")).toBeInTheDocument();
    expect(screen.queryByText(/0000000000 ·/)).toBeNull();
  });

  it("shows amounts with cents, the period without T, and kinds with spaces", async () => {
    preview.mockResolvedValue(
      previewFixture({
        period: { first: "2026-11-01T19:31:25", last: "2026-11-17T15:31:06" },
        opening_balance: "361900825.55",
        closing_balance: "1500000.00",
        kinds: { government_fee: { count: 1, total: "250000.50" } },
      }),
    );
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    await screen.findByText("Rp 361.900.825,55");
    expect(screen.getByText("Rp 1.500.000")).toBeInTheDocument();
    expect(screen.getByText("Rp 250.000,50")).toBeInTheDocument();
    expect(
      screen.getByText("2026-11-01 19:31:25 to 2026-11-17 15:31:06"),
    ).toBeInTheDocument();
    expect(screen.getByText("government fee")).toBeInTheDocument();
  });

  it("U2: Import is disabled and a warning shows when the balance check fails", async () => {
    preview.mockResolvedValue(
      previewFixture({
        balance_check: { ok: false, mismatch_positions: [2, 5] },
      }),
    );
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());

    const btn = await screen.findByRole("button", {
      name: /import 3 transactions/i,
    });
    expect(btn).toBeDisabled();
    expect(screen.getByText("2 mismatches")).toBeInTheDocument();
    expect(screen.getByText(/running balance does not add up/i)).toBeVisible();
    fireEvent.click(btn);
    expect(doImport).not.toHaveBeenCalled();
  });

  it("U3: import receives the very File object that was previewed, then refreshes", async () => {
    preview.mockResolvedValue(previewFixture());
    doImport.mockResolvedValue(
      importFixture({
        company,
        gaps: [gap],
        rows_inserted: 2,
        rows_duplicate: 1,
      }),
    );
    const onImported = vi.fn();
    render(<BankStatementUpload onImported={onImported} />);
    const f = csv();
    choose(f);

    fireEvent.click(
      await screen.findByRole("button", { name: /import 3 transactions/i }),
    );
    await screen.findByText(
      "2 transactions added to Sample Company. 1 was already in Kita.",
    );

    expect(doImport).toHaveBeenCalledTimes(1);
    expect(doImport.mock.calls[0][0]).toBe(f);
    expect(preview.mock.calls[0][0]).toBe(f);
    expect(onImported).toHaveBeenCalledExactlyOnceWith("sample");
    expect(screen.getByText(missing)).toBeVisible();
  });

  it("explains an already stored file, the original card selection and the first three gaps", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-02T16:05:00Z")); // already Dec 3 in Bali
    try {
      preview.mockResolvedValue(
        previewFixture({
          company,
          stored: {
            rows: 3,
            uploaded_at: "2026-12-02T07:41:00Z",
            uploaded_by: "example@example.test",
          },
          gaps: [
            gap,
            ...[27, 28, 29, 30].map((n) => ({
              after: gap.before,
              before: `2026-11-${n}T12:00:00`,
            })),
          ],
        }),
      );
      const onImported = vi.fn();
      const onRecognised = vi.fn();
      render(
        <BankStatementUpload
          onImported={onImported}
          onRecognised={onRecognised}
          selectedCompany={{ key: "second", company_name: "Second Company" }}
        />,
      );
      choose(csv());
      const line = await screen.findByText(
        "Already in Kita. All 3 transactions of this file were stored on Wed 2 Dec at 15:41 by Example. Nothing to do.",
      );
      expect(line.closest('[role="status"]')).toHaveClass(
        "text-[var(--cc-confirm-ink)]",
      );
      expect(screen.queryByRole("button", { name: /import/i })).toBeNull();
      expect(
        screen.getByText(
          "Statement of Sample Company. You had Second Company selected: this file belongs to Sample Company.",
        ),
      ).toBeVisible();
      expect(screen.getByText(missing).closest('[role="status"]')).toHaveClass(
        "text-[var(--state-warning)]",
      );
      expect(screen.getAllByText(/^Missing from this account/)).toHaveLength(3);
      expect(screen.getByText("and 2 more")).toBeVisible();
      expect(onRecognised).toHaveBeenCalledExactlyOnceWith("sample");
      expect(onImported).not.toHaveBeenCalled();
      fireEvent.click(screen.getByRole("button", { name: "Close" }));
      expect(screen.queryByText(/Already in Kita/)).toBeNull();
      expect(doImport).not.toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });

  it("uses today across UTC midnight and omits an unknown uploader", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-03T00:05:00Z"));
    try {
      preview.mockResolvedValue(
        previewFixture({
          stored: {
            rows: 3,
            uploaded_at: "2026-12-02T23:41:00Z",
            uploaded_by: null,
          },
        }),
      );
      const onRecognised = vi.fn();
      render(<BankStatementUpload onImported={vi.fn()} onRecognised={onRecognised} />);
      choose(csv());
      expect(
        await screen.findByText(
          "Already in Kita. All 3 transactions of this file were stored today at 07:41. Nothing to do.",
        ),
      ).toBeVisible();
      expect(
        screen.getByText(
          "This account is not one of the four company accounts: it is kept under Other.",
        ),
      ).toBeVisible();
      expect(onRecognised).toHaveBeenCalledExactlyOnceWith(null);
    } finally {
      vi.useRealTimers();
    }
  });

  it("offers only the new rows and handles a concurrent import without claiming an uploader", async () => {
    preview.mockResolvedValue(
      previewFixture({
        company,
        stored: {
          rows: 1,
          uploaded_at: "2026-12-02T07:41:00Z",
          uploaded_by: "first@example.test",
        },
      }),
    );
    doImport.mockResolvedValue(
      importFixture({
        company,
        nothing_new: true,
        rows_inserted: 0,
        rows_duplicate: 3,
        gaps: [gap],
      }),
    );
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    const btn = await screen.findByRole("button", {
      name: "Import 2 new transactions",
    });
    expect(
      screen.getByText("2 new transactions, 1 already in Kita."),
    ).toHaveClass("text-sm");
    expect(screen.getByText("Statement of Sample Company.")).toBeVisible();
    fireEvent.click(btn);
    expect(
      await screen.findByText(
        "Already in Kita. All 3 transactions of this file were stored. Nothing to do.",
      ),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Close" })).toBeVisible();
    expect(screen.getByText(missing)).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("a backend one release behind (no company, stored or gaps) still previews and imports", async () => {
    const old: Partial<ReturnType<typeof previewFixture>> = previewFixture();
    delete old.company;
    delete old.stored;
    delete old.gaps;
    delete old.history_segments;
    preview.mockResolvedValue(old as ReturnType<typeof previewFixture>);
    const done = importFixture();
    const outcome: Partial<(typeof done)["import"]> = done.import;
    delete outcome.company;
    delete outcome.gaps;
    doImport.mockResolvedValue(done);
    const onImported = vi.fn();
    render(<BankStatementUpload onImported={onImported} />);
    choose(csv());

    fireEvent.click(
      await screen.findByRole("button", { name: /import 3 transactions/i }),
    );
    expect(screen.queryByText(/statement of|kept under other/i)).toBeNull();
    await screen.findByText("3 transactions added.");
    expect(screen.queryByText(/missing from this account/i)).toBeNull();
    expect(onImported).toHaveBeenCalledExactlyOnceWith(undefined);
  });

  it("recognises a stored preview with no company field and explains an undated gap", async () => {
    const report = previewFixture({
      stored: { rows: 3, uploaded_at: null, uploaded_by: null },
      history_segments: 2,
    });
    delete report.company;
    preview.mockResolvedValue(report);
    const onRecognised = vi.fn();
    render(<BankStatementUpload onImported={vi.fn()} onRecognised={onRecognised} />);
    choose(csv());
    expect(await screen.findByText(undated)).toBeVisible();
    expect(onRecognised).toHaveBeenCalledExactlyOnceWith(undefined);
  });

  it("uses the import's history count for an undated gap", async () => {
    preview.mockResolvedValue(previewFixture());
    doImport.mockResolvedValue(importFixture({ history_segments: 2 }));
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    fireEvent.click(await screen.findByRole("button", { name: "Import 3 transactions" }));
    expect(await screen.findByText(undated)).toBeVisible();
  });

  it("says nothing about missing history before the import that may complete it, and names an undated hole beside a dated one", async () => {
    preview.mockResolvedValue(previewFixture({ history_segments: 2 }));
    doImport.mockResolvedValue(
      importFixture({ history_segments: 3, gaps: [gap] }),
    );
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    const start = await screen.findByRole("button", {
      name: "Import 3 transactions",
    });
    expect(screen.queryByText(undated)).toBeNull();
    fireEvent.click(start);
    expect(await screen.findByText(undated)).toBeVisible();
    expect(screen.getByText(missing)).toBeVisible();
  });

  it("rejects a fully stored file with a broken balance", async () => {
    preview.mockResolvedValue(previewFixture({
      balance_check: { ok: false, mismatch_positions: [2] },
      stored: { rows: 3, uploaded_at: null, uploaded_by: null },
    }));
    const onRecognised = vi.fn();
    render(<BankStatementUpload onImported={vi.fn()} onRecognised={onRecognised} />);
    choose(csv());
    expect(await screen.findByRole("alert")).toHaveTextContent(/running balance does not add up/i);
    expect(screen.queryByText(/already in Kita/i)).toBeNull();
    expect(screen.getByRole("button", { name: /import/i })).toBeDisabled();
    expect(onRecognised).not.toHaveBeenCalled();
  });

  it("U4: a preview error shows a plain sentence, toasts, and re-enables the input", async () => {
    preview.mockRejectedValue(new Error("statement has no transactions"));
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());

    expect(await screen.findByRole("alert")).toHaveTextContent(
      PLAIN_STATEMENT,
    );
    expect(toastError).toHaveBeenCalledWith(
      "Statement preview failed",
      PLAIN_STATEMENT,
    );
    expect(input()).toBeEnabled();
    expect(
      screen.queryByRole("button", { name: /import/i }),
    ).not.toBeInTheDocument();
  });

  it.each([
    { top: -16, covered: false, count: 1 },
    { top: 20, covered: true, count: 1 },
    { top: window.innerHeight - 12, covered: false, count: 1 },
    { top: 120, covered: false, count: 0 },
  ])("reveals an obscured upload error once (top=$top, covered=$covered)", async ({
    top,
    covered,
    count,
  }) => {
    const paragraph = HTMLParagraphElement.prototype;
    const rect = vi.spyOn(paragraph, "getBoundingClientRect")
      .mockReturnValue(new DOMRect(20, top, 270, 80));
    const scroll = vi.fn();
    const oldScroll = Object.getOwnPropertyDescriptor(paragraph, "scrollIntoView");
    const oldHit = Object.getOwnPropertyDescriptor(document, "elementFromPoint");
    Object.defineProperty(paragraph, "scrollIntoView", { configurable: true, value: scroll });
    Object.defineProperty(document, "elementFromPoint", {
      configurable: true,
      value: (_x: number, y: number) =>
        covered && y < 48 ? document.body : document.querySelector('[role="alert"]'),
    });
    try {
      preview.mockResolvedValueOnce(previewFixture());
      doImport.mockRejectedValueOnce(new TypeError("Failed to fetch"));
      const { rerender } = render(<BankStatementUpload onImported={vi.fn()} />);
      choose(csv());
      fireEvent.click(await screen.findByRole("button", { name: /Import 3/ }));
      const alert = await screen.findByRole("alert");
      rerender(<BankStatementUpload onImported={vi.fn()} />);
      expect(scroll).toHaveBeenCalledTimes(count);
      if (count) {
        expect(scroll.mock.contexts[0]).toBe(alert);
        expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ block: "center" }));
      }
      expect(doImport).toHaveBeenCalledTimes(1);
    } finally {
      rect.mockRestore();
      if (oldScroll) Object.defineProperty(paragraph, "scrollIntoView", oldScroll);
      else Reflect.deleteProperty(paragraph, "scrollIntoView");
      if (oldHit) Object.defineProperty(document, "elementFromPoint", oldHit);
      else Reflect.deleteProperty(document, "elementFromPoint");
    }
  });

  it("U4: an import error shows a plain sentence and allows choosing a file again", async () => {
    preview.mockResolvedValue(previewFixture());
    doImport.mockRejectedValue(new Error("bank statement could not be stored"));
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    fireEvent.click(
      await screen.findByRole("button", { name: /import 3 transactions/i }),
    );

    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "The statement could not be saved. Try again; if it happens again, tell Zero.",
      ),
    );
    expect(input()).toBeEnabled();
    preview.mockResolvedValue(previewFixture({ row_count: 9 }));
    choose(csv());
    await screen.findByRole("button", { name: /import 9 transactions/i });
  });

  it.each([
    { reason: new Error(""), saved: true },
    { reason: new TypeError("Failed to fetch"), saved: false },
    { reason: new Error("Internal Server Error"), saved: true },
    { reason: new SyntaxError("private response"), saved: false },
  ])("asks for a fresh preview after a lost receipt ($reason, saved=$saved)", async ({
    reason,
    saved,
  }) => {
    const report = partial();
    const next = partial();
    if (saved) next.stored.rows = next.row_count;
    preview.mockResolvedValueOnce(report);
    doImport.mockRejectedValueOnce(reason);
    const onImported = vi.fn();
    render(<BankStatementUpload onImported={onImported} />);
    const original = csv();
    choose(original);
    fireEvent.click(await screen.findByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: /Import 3/ }));

    const guidance =
      "Kita could not confirm the save. Select the same file again to preview it. Check which transactions are already in Kita before importing.";
    expect(await screen.findByRole("alert")).toHaveTextContent(guidance);
    expect(toastError).toHaveBeenCalledWith("Statement save unconfirmed", guidance);
    expect(screen.queryByRole("button", { name: /Import/ })).toBeNull();
    expect(preview).toHaveBeenCalledTimes(1);
    expect(input()).toBeEnabled();

    preview.mockResolvedValueOnce(next);
    choose(original);
    if (saved) {
      expect(await screen.findByText(/Already in Kita/)).toBeVisible();
      expect(screen.queryByRole("button", { name: /Import/ })).toBeNull();
    } else {
      expect(await screen.findByRole("checkbox")).not.toBeChecked();
      expect(screen.getByRole("button", { name: /Import 3/ })).toBeDisabled();
    }
    expect(screen.queryByRole("alert")).toBeNull();
    expect(doImport).toHaveBeenCalledTimes(1);
    expect(onImported).not.toHaveBeenCalled();
  });

  it("U5: a second click while the import is pending sends one request; controls are disabled", async () => {
    preview.mockResolvedValue(previewFixture());
    const d = deferred<ReturnType<typeof importFixture>>();
    doImport.mockReturnValue(d.promise);
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    const btn = await screen.findByRole("button", {
      name: /import 3 transactions/i,
    });
    fireEvent.click(btn);
    fireEvent.click(btn);
    fireEvent.click(btn);

    expect(doImport).toHaveBeenCalledTimes(1);
    expect(btn).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    expect(input()).toBeDisabled();

    d.resolve(importFixture());
    await screen.findByText("3 transactions added to Other.");
    expect(doImport).toHaveBeenCalledTimes(1);
    expect(input()).toBeEnabled();
  });

  it("choosing a new file discards the previous result; Cancel discards the preview", async () => {
    preview.mockResolvedValue(previewFixture());
    doImport.mockResolvedValue(importFixture());
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    fireEvent.click(
      await screen.findByRole("button", { name: /import 3 transactions/i }),
    );
    await screen.findByText(/transactions added to/);

    const d = deferred<ReturnType<typeof previewFixture>>();
    preview.mockReturnValue(d.promise);
    choose(csv());
    await waitFor(() =>
      expect(screen.queryByText(/transactions added to/)).toBeNull(),
    );
    d.resolve(previewFixture({ row_count: 4 }));
    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(screen.queryByText("CONTOH PT", { exact: false })).toBeNull();
  });

  it("F4: Cancel in the same tick as Import does not reset the card while the import is in flight", async () => {
    preview.mockResolvedValue(previewFixture());
    const d = deferred<ReturnType<typeof importFixture>>();
    doImport.mockReturnValue(d.promise);
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    const importBtn = await screen.findByRole("button", {
      name: /import 3 transactions/i,
    });
    const cancel = screen.getByRole("button", { name: "Cancel" });
    act(() => {
      importBtn.click();
      cancel.click();
    });
    expect(doImport).toHaveBeenCalledTimes(1);
    expect(input()).toBeDisabled();
    expect(screen.getByText(/0000000000 · CONTOH PT/)).toBeInTheDocument();
    d.resolve(importFixture());
    await screen.findByText(/transactions added to/);
  });

  it("N3a: Cancel then Import in one tick imports nothing", async () => {
    preview.mockResolvedValue(previewFixture());
    render(<BankStatementUpload onImported={vi.fn()} />);
    choose(csv());
    const importBtn = await screen.findByRole("button", {
      name: /import 3 transactions/i,
    });
    const cancel = screen.getByRole("button", { name: "Cancel" });
    act(() => {
      cancel.click();
      importBtn.click();
    });
    expect(doImport).not.toHaveBeenCalled();
    expect(input()).toBeEnabled();
  });

  it("81: the upload panel exists only for a phase, message, report or outcome", async () => {
    const heldPreview = deferred<ReturnType<typeof previewFixture>>();
    preview.mockReturnValueOnce(heldPreview.promise);
    render(<BankStatementUpload onImported={vi.fn()} />);
    expect(screen.queryByRole("region", { name: "Bank statement" })).toBeNull();

    choose(csv());
    const previewPanel = await screen.findByRole("region", {
      name: "Bank statement",
    });
    expect(previewPanel).toHaveTextContent("Reading statement…");

    await act(async () => heldPreview.reject(new Error("preview_message")));
    expect(screen.getByRole("alert")).toHaveTextContent(GENERIC_ERROR);
    expect(
      screen.getByRole("region", { name: "Bank statement" }),
    ).toBeInTheDocument();

    preview.mockResolvedValueOnce(previewFixture());
    choose(csv());
    const importButton = await screen.findByRole("button", {
      name: /import 3 transactions/i,
    });
    expect(
      screen.getByRole("region", { name: "Bank statement" }),
    ).toHaveTextContent("CONTOH PT");

    doImport.mockResolvedValueOnce(importFixture());
    fireEvent.click(importButton);
    await screen.findByText("3 transactions added to Other.");
    expect(
      screen.getByRole("region", { name: "Bank statement" }),
    ).toBeInTheDocument();
  });
});
