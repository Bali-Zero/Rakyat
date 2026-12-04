import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { OpenedTransfer } from "../_components/OpenedTransfer";
import {
  emptyClassification,
  PRESELECTION_NOTE,
  preselectedClassification,
} from "../_components/TransferClassification";
import { candidate, inboxItem } from "./fixtures";

vi.mock("@/components/ui/toast", () => ({ useToast: () => ({}) }));

const TAX = "Client's tax money. We pay the tax office for them";
const TAX_REASON = { tile: "Client's tax money", detail: "" };
const line = (over: { amount_idr?: number; applied_idr?: number; description?: string } = {}) => ({
  amount_idr: 1234567,
  description: "TRANSFER CONTOH",
  ...over,
});

describe("preselectedClassification", () => {
  it("picks the tax tile for an odd amount with nothing to propose", () => {
    expect(preselectedClassification(line(), true)).toEqual(TAX_REASON);
  });
  it("picks nothing for a whole thousand", () => {
    expect(preselectedClassification(line({ amount_idr: 1234000 }), true)).toBe(
      emptyClassification,
    );
  });
  it("reads what is left after applied_idr", () => {
    expect(
      preselectedClassification(line({ amount_idr: 1500000, applied_idr: 500 }), true),
    ).toEqual(TAX_REASON);
    expect(
      preselectedClassification(line({ amount_idr: 1234567, applied_idr: 567 }), true),
    ).toBe(emptyClassification);
  });
  it.each(["BUNGA TABUNGAN DES", "Interest credit", "JASA GIRO 12", "jasa   giro"])(
    "picks nothing when the bank line names interest: %s",
    (description) => {
      expect(preselectedClassification(line({ description }), true)).toBe(
        emptyClassification,
      );
    },
  );
  it.each(["BERBUNGA CONTOH", "DISINTERESTED PARTY", "bungalow villa"])(
    "a word that only contains an interest word is not interest: %s",
    (description) => {
      expect(preselectedClassification(line({ description }), true)).toEqual(
        TAX_REASON,
      );
    },
  );
  it("picks nothing when something is proposed", () => {
    expect(preselectedClassification(line(), false)).toBe(emptyClassification);
  });
});

function mount(over: Parameters<typeof inboxItem>[0] = {}, sure = false) {
  const c = candidate();
  const panel = (id: number, extra = over) => (
    <OpenedTransfer
      item={inboxItem({ txn_id: id, amount_idr: 1234567, ...extra })}
      rowsCount={2}
      candidates={{
        txn_id: id,
        transfer_amount_idr: 1234567,
        candidates: sure ? [c] : [],
        recorded_candidates: [],
      }}
      pair={sure}
      nothing={!sure}
      loading={false}
      failed={false}
      locked={false}
      situation={sure ? "confirm" : "nomatch"}
      pick={sure ? { txnId: id, group: "open", candidate: c } : null}
      rowError={null}
      onConfirmed={vi.fn()}
      exclusive={(write) => write()}
      onLink={vi.fn()}
      onSkip={vi.fn()}
      onPick={vi.fn()}
      onRetry={vi.fn()}
      onChooseAnother={vi.fn()}
      onClassify={vi.fn()}
    />
  );
  const view = render(panel(1));
  return { view, panel };
}
const picked = () =>
  screen
    .getByRole("radiogroup", { name: "What is this money?" })
    .querySelector(":checked");

describe("the tax tile is picked for an odd transfer nothing matches", () => {
  it("opens with the tax tile picked and the line shown", () => {
    mount();
    expect(screen.getByRole("radio", { name: TAX })).toBeChecked();
    expect(screen.getByText(PRESELECTION_NOTE)).toBeVisible();
  });
  it("opens with nothing picked for a whole thousand", () => {
    mount({ amount_idr: 1234000 });
    expect(picked()).toBeNull();
    expect(screen.queryByText(PRESELECTION_NOTE)).toBeNull();
  });
  it("opens with nothing picked for a bank interest line", () => {
    mount({ description: "BUNGA DES" });
    expect(picked()).toBeNull();
  });
  it("picks nothing on a row with proposals whose form she opens by hand", () => {
    mount({}, true);
    fireEvent.click(screen.getByRole("button", { name: "Not a client payment" }));
    expect(picked()).toBeNull();
    expect(screen.queryByText(PRESELECTION_NOTE)).toBeNull();
  });
  it("keeps her change over a re-render and drops the line", () => {
    const { view, panel } = mount();
    fireEvent.click(screen.getByRole("radio", { name: "Bank interest or other" }));
    view.rerender(panel(1));
    expect(screen.getByRole("radio", { name: "Bank interest or other" })).toBeChecked();
    expect(screen.queryByText(PRESELECTION_NOTE)).toBeNull();
  });
  it("keeps a detail she types and drops the line", () => {
    const { view, panel } = mount();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Contoh" } });
    view.rerender(panel(1));
    expect(screen.getByRole("textbox")).toHaveValue("Contoh");
    expect(screen.getByRole("radio", { name: TAX })).toBeChecked();
    expect(screen.queryByText(PRESELECTION_NOTE)).toBeNull();
  });
  it("drops the line when she picks the same tile again after another", () => {
    mount();
    fireEvent.click(screen.getByRole("radio", { name: "Bank interest or other" }));
    fireEvent.click(screen.getByRole("radio", { name: TAX }));
    expect(screen.queryByText(PRESELECTION_NOTE)).toBeNull();
  });
  it("starts again from the rule for another transfer", () => {
    const { view, panel } = mount();
    fireEvent.click(screen.getByRole("radio", { name: "Bank interest or other" }));
    view.rerender(panel(2, { amount_idr: 1234000 }));
    expect(picked()).toBeNull();
    view.rerender(panel(3, { amount_idr: 1234567 }));
    expect(screen.getByRole("radio", { name: TAX })).toBeChecked();
    expect(screen.getByText(PRESELECTION_NOTE)).toBeVisible();
  });
});
