import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { ReconciliationBody } from "../_components/ReconciliationViews";
import type { BankDateState } from "../_components/useBankDate";

vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { getDoneToday: vi.fn() },
}));
vi.mock("@/lib/logger", () => ({ logger: { error: vi.fn() } }));

const noop = () => undefined;
const body = (companyEmpty: { name: string | null; waiting: number }) =>
  render(
    <ReconciliationBody
      view="companyEmpty"
      work={null}
      bankDate={{ status: "ok", date: "2026-01-17" } as BankDateState}
      done={{
        day: "2026-01-17",
        timezone: "Asia/Makassar",
        counts: { confirmed: 4, linked: 3, ignored: 0, total: 7 },
        items: [],
        truncated: false,
      }}
      doneStatus="ok"
      doneUnavailable={false}
      linkedIgnored={null}
      onRetryInbox={noop}
      onRetryDone={noop}
      onShowDone={noop}
      onUpload={noop}
      companyEmpty={companyEmpty}
    />,
  );

describe("company-empty view", () => {
  it("says what waits in the other companies, never the day's handled count", () => {
    body({ name: "CV CONTOH TIGA", waiting: 3 });
    const card = screen.getByTestId("cc-company-empty");
    expect(card).toHaveTextContent("Nothing waiting for CV CONTOH TIGA");
    expect(card).toHaveTextContent("3 transfers wait in other companies.");
    expect(card).not.toHaveTextContent("All done for today");
    // the day's handled count (7) is the whole day's, not this company's: never here
    expect(card).not.toHaveTextContent("handled");
    expect(card).not.toHaveTextContent("7");
    expect(screen.queryByTestId("cc-calm")).toBeNull();
  });

  it("uses the singular and a generic name when the company is not known", () => {
    body({ name: null, waiting: 1 });
    const card = screen.getByTestId("cc-company-empty");
    expect(card).toHaveTextContent("Nothing waiting for this company");
    expect(card).toHaveTextContent("1 transfer waits in another company.");
  });
});
