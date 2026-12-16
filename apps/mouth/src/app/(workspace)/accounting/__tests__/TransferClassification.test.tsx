import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { OpenedTransfer } from "../_components/OpenedTransfer";
import { candidate, inboxItem } from "./fixtures";

vi.mock("@/components/ui/toast", () => ({ useToast: () => ({}) }));

const choices = [
  [
    "Client's tax money. We pay the tax office for them",
    "Client's tax money",
    "Client (optional)",
  ],
  [
    "Payment for a case not in Kita yet",
    "Case not in Kita yet",
    "Client (optional)",
  ],
  [
    "Refund or move between our accounts",
    "Refund or internal move",
    "Note (optional)",
  ],
  ["Bank interest or other", "Bank interest or other", "Note (optional)"],
] as const;

function mount(agent: string | null = null, sure = false) {
  const onClassify = vi.fn();
  const c = candidate();
  const panel = (id: number) => (
    <OpenedTransfer
      item={inboxItem({ txn_id: id, payer_name: "Contoh Klien" })}
      rowsCount={2}
      candidates={{
        txn_id: id,
        transfer_amount_idr: 500000,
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
      setAsideLabel={agent}
      rowError={null}
      onConfirmed={vi.fn()}
      exclusive={(write) => write()}
      onLink={vi.fn()}
      onSkip={vi.fn()}
      onPick={vi.fn()}
      onRetry={vi.fn()}
      onChooseAnother={vi.fn()}
      onClassify={onClassify}
    />
  );
  const view = render(panel(1));
  return { onClassify, next: () => view.rerender(panel(2)) };
}

describe("classify the transfer", () => {
  it("keeps the skip control mounted while the next transfer's candidates are loading", () => {
    const waiting = (id: number) => (
      <OpenedTransfer
        item={inboxItem({ txn_id: id })}
        rowsCount={2}
        candidates={null}
        pair={false}
        nothing={false}
        loading
        failed={false}
        locked={false}
        situation="choose"
        pick={null}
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
    const view = render(waiting(1));
    expect(screen.getByTestId("cc-foot")).toBeVisible();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Looking for invoices",
    );
    const skip = screen.getByRole("button", { name: "Not sure, skip" });
    skip.focus();
    view.rerender(waiting(2));
    expect(skip).toHaveFocus();
    expect(
      screen.getByRole("button", { name: /^Confirm payment/ }),
    ).toBeDisabled();
  });
  it.each(choices)(
    "%s saves the stored reason, optionally with collapsed detail",
    (label, reason, field) => {
      const { onClassify } = mount();
      const save = screen.getByRole("button", { name: "Save" });
      expect(save).toBeDisabled();
      const group = screen.getByRole("radiogroup", {
        name: "What is this money?",
      });
      expect(group.querySelector(":checked")).toBeNull();
      fireEvent.click(screen.getByRole("radio", { name: label }));
      const detail = screen.getByRole("textbox", { name: field });
      expect(detail).toHaveAttribute("maxlength", String(198 - reason.length));
      expect(onClassify).not.toHaveBeenCalled();
      fireEvent.click(save);
      expect(onClassify).toHaveBeenLastCalledWith(reason, false);
      fireEvent.change(detail, { target: { value: "   PT   Example Base  " } });
      fireEvent.click(save);
      expect(onClassify).toHaveBeenLastCalledWith(
        reason + ": PT Example Base",
        false,
      );
      fireEvent.change(detail, { target: { value: "x".repeat(201) } });
      fireEvent.click(save);
      expect(onClassify).toHaveBeenLastCalledWith(
        reason + ": " + "x".repeat(198 - reason.length),
        false,
      );
    },
  );
  it.each([
    ["   ", "Bank interest or other"],
    ["  a  \t  b  ", "Bank interest or other: a b"],
  ])("stores the normalized optional detail %j", (detail, expected) => {
    const { onClassify } = mount();
    fireEvent.click(screen.getByRole("radio", { name: "Bank interest or other" }));
    fireEvent.change(screen.getByRole("textbox"), { target: { value: detail } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onClassify).toHaveBeenCalledExactlyOnceWith(expected, false);
  });

  it("ignores a multi-click on Save", () => {
    vi.useFakeTimers();
    try {
      const { onClassify } = mount();
      fireEvent.click(screen.getByRole("radio", { name: "Bank interest or other" }));
      const save = screen.getByRole("button", { name: "Save" });
      expect(save).toBeEnabled();
      fireEvent.click(save, { detail: 2 });
      expect(onClassify).not.toHaveBeenCalled();
      fireEvent.click(save, { detail: 1 });
      expect(onClassify).toHaveBeenCalledExactlyOnceWith("Bank interest or other", false);
    } finally {
      vi.useRealTimers();
    }
  });

  it("offers the agent tile only with a label and sends the set-aside reason without a field", () => {
    const { onClassify } = mount("Example Desk");
    fireEvent.click(
      screen.getByRole("radio", { name: "Money of Example Desk's clients" }),
    );
    expect(screen.queryByRole("textbox")).toBeNull();
    fireEvent.click(
      screen.getByRole("button", { name: "Set aside for Example Desk" }),
    );
    expect(onClassify).toHaveBeenCalledWith("Client of Example Desk", true);
  });
  it("Back preserves the invoice; a new transfer clears the bank line, classification and detail", () => {
    const { next, onClassify } = mount(null, true);
    const open = () =>
      fireEvent.click(
        screen.getByRole("button", { name: "Not a client payment" }),
      );
    fireEvent.click(screen.getByRole("button", { name: "Show bank line" }));
    open();
    expect(screen.queryByRole("radio", { name: /Money of/ })).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: choices[0][0] }));
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Contoh" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Back to the invoices" }),
    );
    expect(
      screen.getByRole("button", { name: /^Confirm payment/ }),
    ).toBeEnabled();
    open();
    fireEvent.click(screen.getByRole("radio", { name: choices[1][0] }));
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "Contoh" },
    });
    const skip = screen.getByRole("button", { name: "Not sure, skip" });
    skip.focus();
    next();
    expect(skip).toHaveFocus();
    expect(
      screen.getByRole("button", { name: "Show bank line" }),
    ).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    open();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: choices[1][0] }));
    expect(screen.getByRole("textbox")).toHaveValue("");
    expect(onClassify).not.toHaveBeenCalled();
  });
});
