import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const { approveBonusRun, toast } = vi.hoisted(() => ({
  approveBonusRun: vi.fn(),
  toast: { success: vi.fn(), error: vi.fn() },
}));
vi.mock("@/lib/api/hr/hr", () => ({
  approveBonusRun,
  markBonusRunPaid: vi.fn(),
}));
vi.mock("sonner", () => ({ toast }));

import { ApiError } from "@/lib/api/error-handler";
import {
  editorialCodeLabel,
  parseIdr,
  shortIdr,
} from "@/lib/hr/editorial-format";
import type { Bonus, BonusRun } from "@/types/hr";
import { BonusRuns } from "../../payroll/_components/bonus-runs";
import { BonusRow } from "./bonus-row";

describe("editorial ledger labels", () => {
  it("names both editorial codes and leaves other codes alone", () => {
    expect(editorialCodeLabel("editorial_article")).toBe("Editorial Article");
    expect(editorialCodeLabel("editorial_carousel")).toBe("Editorial Carousel");
    expect(editorialCodeLabel("visa_b211")).toBeNull();
    expect(editorialCodeLabel(null)).toBeNull();
  });

  it.each([
    ["editorial_article", "Editorial Article"],
    ["editorial_carousel", "Editorial Carousel"],
  ])("labels a %s ledger row and shows its reason", (code, label) => {
    const bonus = {
      id: 1,
      practice_type_code: code,
      source: "editorial",
      status: "approved",
      amount_idr: 5000,
      awarded_at: "2026-11-29T04:00:00Z",
      reason: "Fake reason",
    } as Bonus;
    render(
      <ul>
        <BonusRow
          bonus={bonus}
          isAdmin
          onApprove={vi.fn()}
          onReject={vi.fn()}
          onDelete={vi.fn()}
        />
      </ul>,
    );
    expect(screen.getByText(label)).toBeInTheDocument();
    expect(screen.getByText("Editorial")).toBeInTheDocument();
    expect(screen.getByText(/Fake reason/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
  });

  it("parses rupiah strictly and shortens button amounts", () => {
    expect(parseIdr("100.000.000")).toBe(100_000_000);
    expect(parseIdr("5000")).toBe(5000);
    expect(parseIdr("5.00")).toBeNull();
    expect(parseIdr("1e5")).toBeNull();
    expect(shortIdr(50000)).toBe("50k");
    expect(shortIdr(7500)).toBe("7,500");
  });
});

describe("bonus run close with editorial entries pending", () => {
  it("explains where to decide them", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    approveBonusRun.mockRejectedValue(
      new ApiError("refused", 409, { code: "bonus_run_editorial_pending" }),
    );
    const run = {
      bonus_month: "2026-11-01",
      status: "open",
      ended: true,
      due: true,
      can_approve: true,
      opens_on: "2026-12-06",
      proofs_until: "2026-12-05",
      approved_total_idr: 1000,
      approved_count: 1,
      pending_count: 0,
      pending_total_idr: 0,
      held_count: 0,
      held_total_idr: 0,
      expected_payday: null,
      payday_salary_month: "2026-12-01",
    } as unknown as BonusRun;
    render(<BonusRuns runs={[run]} canWrite onChanged={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Approve run" }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Editorial entries in this month still need a decision before the bonus run can be approved. Decide them under Bonuses → Editorial Queue, then approve November 2026 again.",
      ),
    );
  });
});
