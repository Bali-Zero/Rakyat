import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import {
  PracticeClientCard,
  PracticeDetailsCard,
  PracticeMoneyCard,
  PracticeNotesCard,
  PracticeStatusHistoryCard,
} from "./PracticeCockpitCards";

vi.mock("@balizero/core", () => ({
  Money: ({ value }: { value: number }) => <span>Rp {value}</span>,
}));

const change = vi.fn();
const startPrice = vi.fn();
const priceChange = vi.fn();
const savePrice = vi.fn();
const cancelPrice = vi.fn();

function money(
  overrides: Partial<ComponentProps<typeof PracticeMoneyCard>> = {},
) {
  return (
    <PracticeMoneyCard
      actualPrice={400}
      canEdit
      editingPrice={null}
      history={[]}
      invoiceCompanyName="PT Made Up"
      invoicePickerId="invoice-picker"
      invoicePickerOpen={false}
      isSavingPrice={false}
      onCancelPriceEdit={cancelPrice}
      onPriceChange={priceChange}
      onSavePrice={savePrice}
      onStartPriceEdit={startPrice}
      onToggleInvoicePicker={change}
      paymentStatus="unpaid"
      priceValue="200"
      quotedPrice={200}
      status="on_process"
      {...overrides}
    />
  );
}

describe("PracticeCockpitCards", () => {
  it("renders client rows, safe links, and a fallback name", () => {
    const { rerender } = render(
      <PracticeClientCard
        clientId={14}
        email="maya@example.test"
        lead="Raka"
        name="Maya Example"
        nationality="Indonesian"
        phone="+62 (812) 123-456"
      />,
    );
    expect(screen.getByRole("link", { name: "Maya Example" })).toHaveAttribute(
      "href",
      "/clients/14",
    );
    expect(
      screen.getByRole("link", { name: "+62 (812) 123-456" }),
    ).toHaveAttribute("href", "https://wa.me/62812123456");
    expect(
      screen.getByRole("link", { name: "maya@example.test" }),
    ).toHaveAttribute("href", "mailto:maya@example.test");
    expect(screen.getByText("Indonesian")).toBeInTheDocument();
    expect(screen.getByText("Raka")).toBeInTheDocument();
    expect(screen.queryByText(/Contact details are shown/)).toBeNull();

    rerender(<PracticeClientCard clientId={14} />);
    expect(screen.getByRole("link", { name: "Client #14" })).toHaveAttribute(
      "href",
      "/clients/14",
    );
    expect(screen.getByText(/Contact details are shown/)).toBeInTheDocument();
    expect(screen.queryByText("Lead")).toBeNull();
  });

  it("shows Change only to editors and follows the picker state", async () => {
    const user = userEvent.setup();
    const { rerender } = render(money({ canEdit: false }));
    expect(screen.queryByRole("button", { name: "Change" })).toBeNull();
    rerender(money({ invoicePickerOpen: true }));
    const button = screen.getByRole("button", { name: "Change" });
    expect(button).toHaveAttribute("aria-controls", "invoice-picker");
    expect(button).toHaveAttribute("aria-expanded", "true");
    await user.click(button);
    expect(change).toHaveBeenCalledOnce();

    button.blur();
    rerender(money({ invoicePickerOpen: false }));
    expect(screen.getByRole("button", { name: "Change" })).toHaveFocus();
  });

  it("edits each price with the right field and never saves blank or while saving", () => {
    const { rerender } = render(money());
    fireEvent.click(
      screen.getByRole("button", { name: /Rp 200, edit quoted price/ }),
    );
    expect(startPrice).toHaveBeenCalledWith("quoted");
    rerender(money({ editingPrice: "quoted" }));
    const quoted = screen.getByLabelText("Quoted price");
    expect(quoted).toHaveFocus();
    fireEvent.change(quoted, { target: { value: "222" } });
    expect(priceChange).toHaveBeenLastCalledWith("222");
    fireEvent.keyDown(quoted, { key: "Enter" });
    expect(savePrice).toHaveBeenLastCalledWith("quoted_price");

    rerender(money({ editingPrice: "actual", priceValue: "444" }));
    fireEvent.keyDown(screen.getByLabelText("Final price"), { key: "Enter" });
    expect(savePrice).toHaveBeenLastCalledWith("actual_price");

    rerender(money({ editingPrice: "actual", priceValue: "" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(cancelPrice).toHaveBeenCalled();
    fireEvent.keyDown(screen.getByLabelText("Final price"), { key: "Escape" });
    expect(cancelPrice).toHaveBeenCalledTimes(2);

    rerender(money({ editingPrice: "actual", isSavingPrice: true }));
    fireEvent.keyDown(screen.getByLabelText("Final price"), { key: "Enter" });
    expect(savePrice).toHaveBeenCalledTimes(2);
    expect(screen.getByLabelText("Saving")).toBeInTheDocument();
  });

  it("returns focus to the started price edit only after an unmount loses focus", () => {
    const { rerender } = render(money());
    rerender(money({ editingPrice: "quoted" }));
    rerender(money({ editingPrice: null }));
    expect(
      screen.getByRole("button", { name: /Rp 200, edit quoted price/ }),
    ).toHaveFocus();
  });

  it("does not steal focus after a price editor has lost it to another control", () => {
    const { rerender } = render(
      <>
        <button type="button">Elsewhere</button>
        {money({ editingPrice: "quoted" })}
      </>,
    );
    const elsewhere = screen.getByRole("button", { name: "Elsewhere" });
    elsewhere.focus();
    rerender(
      <>
        <button type="button">Elsewhere</button>
        {money()}
      </>,
    );
    expect(screen.getByRole("button", { name: "Elsewhere" })).toHaveFocus();
  });

  it("uses plain values when prices cannot be edited", () => {
    render(money({ canEdit: false }));
    expect(screen.getByText("Rp 200")).toBeInTheDocument();
    expect(screen.queryByTitle("Click to edit")).toBeNull();
  });

  it.each([
    ["paid", "Paid"],
    ["partial", "Partly paid"],
    ["unpaid", "Awaiting payment"],
    ["unknown", "Awaiting payment"],
  ])("renders the %s payment tone", (paymentStatus, label) => {
    render(money({ paymentStatus }));
    expect(screen.getByText(label)).toBeInTheDocument();
  });

  it("renders details conditionally and makes priority an editor control only when allowed", () => {
    const cycle = vi.fn();
    const now = vi
      .spyOn(Date, "now")
      .mockReturnValue(new Date("2026-01-01").getTime());
    const { rerender } = render(
      <PracticeDetailsCard
        canEdit
        createdAt="2026-01-01"
        expiryDate="2026-01-31"
        formatDate={(date) => `date:${date}`}
        formatLongSpan={(days) => `${days} days`}
        isUpdatingPriority={false}
        onCyclePriority={cycle}
        priority="urgent"
      />,
    );
    const priority = screen.getByRole("button", {
      name: "Urgent, cycle priority",
    });
    fireEvent.click(priority);
    expect(cycle).toHaveBeenCalledOnce();
    expect(screen.getByText("date:2026-01-31")).toBeInTheDocument();
    expect(screen.getByText("30d left")).toBeInTheDocument();
    expect(screen.queryByText("Started")).toBeNull();
    rerender(
      <PracticeDetailsCard
        canEdit
        formatDate={(date) => date}
        formatLongSpan={(days) => `${days}`}
        isUpdatingPriority
        onCyclePriority={cycle}
        priority="normal"
      />,
    );
    expect(
      screen.getByRole("button", { name: "Normal, cycle priority" }),
    ).toBeDisabled();
    rerender(
      <PracticeDetailsCard
        canEdit={false}
        formatDate={(date) => date}
        formatLongSpan={(days) => `${days}`}
        isUpdatingPriority={false}
        priority={null}
      />,
    );
    expect(screen.getByText("Normal")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /cycle priority/ })).toBeNull();
    now.mockRestore();
  });

  it("shows five newest history rows, then the remaining entries", async () => {
    const user = userEvent.setup();
    const entries = Array.from({ length: 7 }, (_, index) => ({
      at:
        index === 6
          ? "not-a-date"
          : `2026-11-${String(20 - index).padStart(2, "0")}T12:00:00.000Z`,
      by: index === 1 ? null : `Member ${index}`,
      from: index === 0 ? null : "waiting_documents",
      to: "sending_invoice",
    }));
    render(<PracticeStatusHistoryCard entries={entries} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(5);
    expect(screen.getByRole("button", { name: "Show all 7" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(screen.getByText("Member 0")).toBeInTheDocument();
    expect(screen.queryByText("· Member 1")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Show all 7" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(7);
    expect(screen.getByRole("button", { name: "Show fewer" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    const invalidTime = screen.getAllByText("—").at(-1)?.closest("time");
    expect(invalidTime).not.toHaveAttribute("datetime");
  });

  it("states when no history exists", () => {
    render(<PracticeStatusHistoryCard />);
    expect(screen.getByText("No change recorded yet.")).toBeInTheDocument();
    expect(screen.queryByRole("list")).toBeNull();
  });

  it("edits notes with keyboard safeguards and no initial button focus", () => {
    const start = vi.fn();
    const save = vi.fn();
    const cancel = vi.fn();
    const { rerender } = render(
      <PracticeNotesCard
        canEdit
        isEditing={false}
        isSaving={false}
        notes={"Line one\nLine two"}
        onCancel={cancel}
        onChange={vi.fn()}
        onSave={save}
        onStartEdit={start}
        value="draft"
      />,
    );
    const edit = screen.getByRole("button", { name: "Edit notes" });
    expect(document.activeElement).not.toBe(edit);
    fireEvent.click(edit);
    expect(start).toHaveBeenCalledOnce();
    rerender(
      <PracticeNotesCard
        canEdit
        isEditing
        isSaving={false}
        notes="saved"
        onCancel={cancel}
        onChange={vi.fn()}
        onSave={save}
        onStartEdit={start}
        value="draft"
      />,
    );
    const textarea = screen.getByLabelText("Notes");
    expect(textarea).toHaveFocus();
    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });
    fireEvent.keyDown(textarea, { key: "Escape" });
    expect(save).toHaveBeenCalledOnce();
    expect(cancel).toHaveBeenCalledOnce();
    rerender(
      <PracticeNotesCard
        canEdit
        isEditing
        isSaving
        notes="saved"
        onCancel={cancel}
        onChange={vi.fn()}
        onSave={save}
        onStartEdit={start}
        value="draft"
      />,
    );
    fireEvent.keyDown(screen.getByLabelText("Notes"), {
      key: "Enter",
      metaKey: true,
    });
    expect(save).toHaveBeenCalledOnce();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    expect(screen.getByTestId("notes-saving-spinner")).toBeInTheDocument();
  });

  it("returns focus to Edit notes after the control unmounts and preserves no-notes mode", () => {
    const { rerender } = render(
      <PracticeNotesCard
        canEdit
        isEditing={false}
        isSaving={false}
        onCancel={vi.fn()}
        onChange={vi.fn()}
        onSave={vi.fn()}
        onStartEdit={vi.fn()}
        value=""
      />,
    );
    expect(screen.getByText("No notes yet.")).toBeInTheDocument();
    rerender(
      <PracticeNotesCard
        canEdit
        isEditing
        isSaving={false}
        onCancel={vi.fn()}
        onChange={vi.fn()}
        onSave={vi.fn()}
        onStartEdit={vi.fn()}
        value="draft"
      />,
    );
    rerender(
      <PracticeNotesCard
        canEdit
        isEditing={false}
        isSaving={false}
        onCancel={vi.fn()}
        onChange={vi.fn()}
        onSave={vi.fn()}
        onStartEdit={vi.fn()}
        value=""
      />,
    );
    expect(screen.getByRole("button", { name: "Edit notes" })).toHaveFocus();
  });

  it("keeps colours token-based", () => {
    const css = readFileSync(
      "src/app/(workspace)/process/[id]/PracticeCockpitCards.module.css",
      "utf8",
    );
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(css).not.toMatch(/--state-danger|--bz-red/);
  });
});
