import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { ReconciliationBody } from "../_components/ReconciliationViews";
import type { BankDateState } from "../_components/useBankDate";

vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { getDoneToday: vi.fn() },
}));
vi.mock("@/lib/logger", () => ({ logger: { error: vi.fn() } }));

const noop = () => undefined;
const heading = (day: string | null | undefined) => {
  render(
    <ReconciliationBody
      view="done"
      work={null}
      bankDate={{} as BankDateState}
      done={null}
      doneStatus="loading"
      doneUnavailable={false}
      linkedIgnored={null}
      onRetryInbox={noop}
      onRetryDone={noop}
      onShowDone={noop}
      onUpload={noop}
      dayNav={
        day === undefined
          ? undefined
          : { day, today: "2026-12-04", onChange: noop }
      }
    />,
  );
  return screen.getByRole("heading", { level: 2 });
};

describe("Done view heading", () => {
  it("says Done today without a day control", () => {
    expect(heading(undefined)).toHaveTextContent(/^Done today$/);
  });

  it("says Done today when the day control is on today", () => {
    expect(heading(null)).toHaveTextContent(/^Done today$/);
  });

  it("names the day on an earlier day", () => {
    expect(heading("2026-12-02")).toHaveTextContent(/^Done on Wed 2 Dec$/);
  });
});
