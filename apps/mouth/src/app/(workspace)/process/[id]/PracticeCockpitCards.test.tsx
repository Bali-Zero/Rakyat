import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import {
  PracticeClientCard,
  PracticeDetailsCard,
  PracticeMoneyCard,
  PracticeNotesCard,
  PracticeStatusHistoryCard,
} from "./PracticeCockpitCards";
import styles from "./PracticeCockpitCards.module.css";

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
    const whatsapp = screen.getByRole("link", { name: "+62 (812) 123-456" });
    expect(whatsapp).toHaveAttribute("href", "https://wa.me/62812123456");
    expect(whatsapp).toHaveAttribute("target", "_blank");
    expect(whatsapp).toHaveAttribute("rel", "noopener noreferrer");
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

  it("keeps the fallback client link without a muted line when phone or email exists", () => {
    const { rerender } = render(
      <PracticeClientCard clientId={7} phone="+62 812 123 456" />,
    );
    expect(screen.getByRole("link", { name: "Client #7" })).toBeInTheDocument();
    expect(screen.queryByText(/Contact details are shown/)).toBeNull();

    rerender(<PracticeClientCard clientId={7} email="client7@example.test" />);
    expect(screen.getByRole("link", { name: "Client #7" })).toBeInTheDocument();
    expect(screen.queryByText(/Contact details are shown/)).toBeNull();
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

  it("does not steal focus from another control when the invoice picker closes", () => {
    const { rerender } = render(
      <>
        <input aria-label="Elsewhere" />
        {money({ invoicePickerOpen: true })}
      </>,
    );
    const elsewhere = screen.getByLabelText("Elsewhere");
    elsewhere.focus();
    rerender(
      <>
        <input aria-label="Elsewhere" />
        {money({ invoicePickerOpen: false })}
      </>,
    );
    expect(screen.getByLabelText("Elsewhere")).toHaveFocus();
  });

  it("uses The client when no invoice company is supplied", () => {
    const { rerender } = render(money({ invoiceCompanyName: undefined }));
    expect(screen.getByText("The client")).toBeInTheDocument();

    rerender(money({ invoiceCompanyName: null }));
    expect(screen.getByText("The client")).toBeInTheDocument();

    rerender(money({ invoiceCompanyName: "PT Example" }));
    expect(screen.getByText("PT Example")).toBeInTheDocument();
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

  it.each([
    ["quoted", "Quoted price", "", "quoted_price"],
    ["quoted", "Quoted price", "222", "quoted_price"],
    ["actual", "Final price", "", "actual_price"],
    ["actual", "Final price", "444", "actual_price"],
  ])(
    "prevents Enter's default action for a %s price editor with %s",
    (kind, label, priceValue, field) => {
      const cancel = vi.fn();
      const save = vi.fn();
      render(
        money({
          editingPrice: kind as "quoted" | "actual",
          onCancelPriceEdit: cancel,
          onSavePrice: save,
          priceValue,
        }),
      );

      expect(
        fireEvent.keyDown(screen.getByLabelText(label), { key: "Enter" }),
      ).toBe(false);
      if (priceValue) {
        expect(save).toHaveBeenCalledWith(field);
        expect(cancel).not.toHaveBeenCalled();
      } else {
        expect(cancel).toHaveBeenCalledOnce();
        expect(save).not.toHaveBeenCalled();
      }
    },
  );

  it("keeps price editors unavailable without edit permission or a price callback", () => {
    const { rerender } = render(
      money({ canEdit: false, editingPrice: "quoted" }),
    );
    expect(screen.queryByLabelText("Quoted price")).toBeNull();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();

    rerender(
      money({
        canEdit: true,
        editingPrice: "actual",
        onSavePrice: undefined,
      }),
    );
    expect(screen.queryByLabelText("Final price")).toBeNull();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("cancels each non-empty price editor with Escape instead of saving", () => {
    const cancel = vi.fn();
    const save = vi.fn();
    const { rerender } = render(
      money({
        editingPrice: "quoted",
        onCancelPriceEdit: cancel,
        onSavePrice: save,
        priceValue: "222",
      }),
    );
    fireEvent.keyDown(screen.getByLabelText("Quoted price"), { key: "Escape" });
    expect(cancel).toHaveBeenCalledOnce();
    expect(save).not.toHaveBeenCalled();

    rerender(
      money({
        editingPrice: "actual",
        onCancelPriceEdit: cancel,
        onSavePrice: save,
        priceValue: "444",
      }),
    );
    fireEvent.keyDown(screen.getByLabelText("Final price"), { key: "Escape" });
    expect(cancel).toHaveBeenCalledTimes(2);
    expect(save).not.toHaveBeenCalled();
  });

  it.each(["a", "1", " ", "Tab", "ArrowUp"])(
    "leaves a price edit open and unsaved on the key %j",
    (key) => {
      const cancel = vi.fn();
      const save = vi.fn();
      render(
        money({
          editingPrice: "quoted",
          onCancelPriceEdit: cancel,
          onSavePrice: save,
          priceValue: "222",
        }),
      );

      expect(
        fireEvent.keyDown(screen.getByLabelText("Quoted price"), { key }),
      ).toBe(true);
      expect(save).not.toHaveBeenCalled();
      expect(cancel).not.toHaveBeenCalled();
    },
  );

  it.each([" ", "   ", "\t"])(
    "cancels a price edit whose field holds only blanks (%j)",
    (priceValue) => {
      const cancel = vi.fn();
      const save = vi.fn();
      render(
        money({
          editingPrice: "actual",
          onCancelPriceEdit: cancel,
          onSavePrice: save,
          priceValue,
        }),
      );

      fireEvent.keyDown(screen.getByLabelText("Final price"), { key: "Enter" });
      expect(cancel).toHaveBeenCalledTimes(1);
      fireEvent.click(screen.getByRole("button", { name: "Save" }));
      expect(cancel).toHaveBeenCalledTimes(2);
      expect(save).not.toHaveBeenCalled();
    },
  );

  it.each([
    ["quoted", "Quoted price", "222"],
    ["actual", "Final price", "444"],
  ])(
    "does not save a %s price again while Enter is held down",
    (kind, label, priceValue) => {
      const cancel = vi.fn();
      const save = vi.fn();
      render(
        money({
          editingPrice: kind as "quoted" | "actual",
          onCancelPriceEdit: cancel,
          onSavePrice: save,
          priceValue,
        }),
      );

      expect(
        fireEvent.keyDown(screen.getByLabelText(label), {
          key: "Enter",
          repeat: true,
        }),
      ).toBe(false);
      expect(save).not.toHaveBeenCalled();
      expect(cancel).not.toHaveBeenCalled();
    },
  );

  it.each([/Rp 200, edit quoted price/, /Rp 400, edit final price/])(
    "does not reopen a price edit from %s while Enter is held down",
    (name) => {
      render(money());
      const button = screen.getByRole("button", { name });

      expect(fireEvent.keyDown(button, { key: "Enter", repeat: true })).toBe(
        false,
      );
      expect(fireEvent.keyDown(button, { key: "Enter" })).toBe(true);
      expect(fireEvent.keyDown(button, { key: " ", repeat: true })).toBe(true);
    },
  );

  it("returns focus to the final price's own button when its edit ends", () => {
    const { rerender } = render(money());
    rerender(money({ editingPrice: "actual", priceValue: "400" }));
    rerender(money({ editingPrice: null }));
    expect(
      screen.getByRole("button", { name: /Rp 400, edit final price/ }),
    ).toHaveFocus();
    expect(
      screen.getByRole("button", { name: /Rp 200, edit quoted price/ }),
    ).not.toHaveFocus();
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
    ["paid", "on_process", "Paid", styles.pilldone],
    ["partial", "on_process", "Partly paid", styles.pillwarn],
    ["unpaid", "on_process", "Awaiting payment", styles.pillneed],
    ["unknown", "on_process", "Awaiting payment", styles.pillneed],
    ["unpaid", "inquiry", "Not invoiced yet", styles.pillwait],
    ["unpaid", "cancelled", "Unpaid", styles.pillwait],
  ])("renders the %s payment tone", (paymentStatus, status, label, tone) => {
    render(money({ paymentStatus, status }));
    const pill = screen.getByText(label);
    expect(pill).toHaveClass(styles.pill, tone);
    for (const otherTone of [
      styles.pilldone,
      styles.pillwarn,
      styles.pillneed,
      styles.pillwait,
    ]) {
      if (otherTone !== tone) expect(pill).not.toHaveClass(otherTone);
    }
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
        completedAt="2026-01-03"
        expiryDate="2026-01-31"
        formatDate={(date) => `date:${date}`}
        formatLongSpan={(days) => `${days} days`}
        isUpdatingPriority={false}
        onCyclePriority={cycle}
        priority="urgent"
        startedAt="2026-01-02"
      />,
    );
    const priority = screen.getByRole("button", {
      name: "Urgent, cycle priority",
    });
    fireEvent.click(priority);
    expect(cycle).toHaveBeenCalledOnce();
    expect(screen.getByText("date:2026-01-01")).toBeInTheDocument();
    expect(screen.getByText("date:2026-01-02")).toBeInTheDocument();
    expect(screen.getByText("date:2026-01-03")).toBeInTheDocument();
    expect(screen.getByText("date:2026-01-31")).toBeInTheDocument();
    expect(screen.getByText("30d left")).toBeInTheDocument();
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
    expect(screen.queryByText("Created")).toBeNull();
    expect(screen.queryByText("Started")).toBeNull();
    expect(
      screen.getByRole("button", { name: "Normal, cycle priority" }),
    ).toBeDisabled();
    expect(screen.queryByText("Started")).toBeNull();
    expect(screen.queryByText("Completed")).toBeNull();
    expect(screen.queryByText("Expires")).toBeNull();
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

  it("gives the focus back to the priority button when the write ends with the focus on nothing", () => {
    const details = (updating: boolean) => (
      <>
        <button type="button">Elsewhere</button>
        <PracticeDetailsCard
          canEdit
          formatDate={(date) => date}
          formatLongSpan={(days) => `${days}`}
          isUpdatingPriority={updating}
          onCyclePriority={vi.fn()}
          priority="normal"
        />
      </>
    );
    const { rerender } = render(details(false));
    const priority = screen.getByRole("button", {
      name: "Normal, cycle priority",
    });
    priority.focus();
    rerender(details(true));
    // A browser drops the focus of a control that becomes disabled (jsdom does
    // not, so the test puts the focus on nothing by hand).
    const elsewhere = screen.getByRole("button", { name: "Elsewhere" });
    elsewhere.focus();
    elsewhere.blur();
    rerender(details(false));
    expect(priority).toHaveFocus();
  });

  it("does not move the focus to the priority button when the person went elsewhere", () => {
    const details = (updating: boolean) => (
      <>
        <input aria-label="Elsewhere" />
        <PracticeDetailsCard
          canEdit
          formatDate={(date) => date}
          formatLongSpan={(days) => `${days}`}
          isUpdatingPriority={updating}
          onCyclePriority={vi.fn()}
          priority="normal"
        />
      </>
    );
    const { rerender } = render(details(true));
    const elsewhere = screen.getByLabelText("Elsewhere");
    elsewhere.focus();
    rerender(details(false));
    expect(elsewhere).toHaveFocus();
  });

  it("draws priority as text when editing is unavailable despite a cycle callback", () => {
    render(
      <PracticeDetailsCard
        canEdit={false}
        formatDate={(date) => date}
        formatLongSpan={(days) => `${days}`}
        isUpdatingPriority={false}
        onCyclePriority={vi.fn()}
        priority="urgent"
      />,
    );
    expect(screen.getByText("Urgent")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("does not draw editing controls without their callbacks", () => {
    const { rerender } = render(money({ onToggleInvoicePicker: undefined }));
    expect(screen.queryByRole("button", { name: "Change" })).toBeNull();

    rerender(
      money({
        onCancelPriceEdit: undefined,
        onPriceChange: undefined,
        onSavePrice: undefined,
        onStartPriceEdit: undefined,
      }),
    );
    expect(screen.queryByTitle("Click to edit")).toBeNull();
    expect(screen.getByText("Rp 200")).toBeInTheDocument();
    expect(screen.getByText("Rp 400")).toBeInTheDocument();

    rerender(
      <PracticeDetailsCard
        canEdit
        formatDate={(date) => date}
        formatLongSpan={(days) => `${days}`}
        isUpdatingPriority={false}
        priority="urgent"
      />,
    );
    expect(screen.queryByRole("button", { name: /cycle priority/ })).toBeNull();

    rerender(
      <PracticeNotesCard
        canEdit
        isEditing={false}
        isSaving={false}
        notes="Read-only note"
        onCancel={vi.fn()}
        onChange={vi.fn()}
        onSave={vi.fn()}
        value="Read-only note"
      />,
    );
    expect(screen.queryByRole("button", { name: "Edit notes" })).toBeNull();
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
    const rows = screen.getAllByRole("listitem");
    expect(rows[1]).not.toHaveTextContent("·");
    expect(rows[0]).toHaveTextContent(/ · Member 0$/);
    await user.click(screen.getByRole("button", { name: "Show all 7" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(7);
    expect(screen.getByRole("button", { name: "Show fewer" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    const dashes = screen.getAllByText("—");
    const invalidTime = dashes[dashes.length - 1]?.closest("time");
    expect(invalidTime).not.toHaveAttribute("datetime");
  });

  it("shows Show all at six history entries but not at five", () => {
    const entries = Array.from({ length: 6 }, (_, index) => ({
      at: `2026-11-${String(20 - index).padStart(2, "0")}T12:00:00.000Z`,
      by: null,
      from: null,
      to: "sending_invoice",
    }));
    const { rerender } = render(
      <PracticeStatusHistoryCard entries={entries} />,
    );
    expect(screen.getAllByRole("listitem")).toHaveLength(5);
    expect(
      screen.getByRole("button", { name: "Show all 6" }),
    ).toBeInTheDocument();

    rerender(<PracticeStatusHistoryCard entries={entries.slice(0, 5)} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(5);
    expect(screen.queryByRole("button", { name: /Show all/ })).toBeNull();
  });

  it("collapses the full status history after showing all seven entries", () => {
    const entries = Array.from({ length: 7 }, (_, index) => ({
      at: `2026-11-${String(20 - index).padStart(2, "0")}T12:00:00.000Z`,
      by: null,
      from: "waiting_documents",
      to: "sending_invoice",
    }));
    render(<PracticeStatusHistoryCard entries={entries} />);

    const showAll = screen.getByRole("button", { name: "Show all 7" });
    fireEvent.click(showAll);
    expect(screen.getAllByRole("listitem")).toHaveLength(7);
    const showFewer = screen.getByRole("button", { name: "Show fewer" });
    fireEvent.click(showFewer);
    expect(screen.getAllByRole("listitem")).toHaveLength(5);
    const collapsed = screen.getByRole("button", { name: "Show all 7" });
    expect(collapsed).toHaveAttribute("aria-expanded", "false");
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
    fireEvent.keyDown(textarea, { key: "Enter" });
    expect(save).not.toHaveBeenCalled();
    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });
    fireEvent.keyDown(textarea, { key: "Enter", metaKey: true });
    fireEvent.keyDown(textarea, { key: "Escape" });
    expect(save).toHaveBeenCalledTimes(2);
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
    fireEvent.keyDown(screen.getByLabelText("Notes"), { key: "Escape" });
    expect(save).toHaveBeenCalledTimes(2);
    expect(cancel).toHaveBeenCalledOnce();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    expect(screen.getByTestId("notes-saving-spinner")).toBeInTheDocument();
  });

  it("keeps two-line read-only notes as text without an edit button", () => {
    render(
      <PracticeNotesCard
        canEdit={false}
        isEditing={false}
        isSaving={false}
        notes={"Line one\nLine two"}
        onCancel={vi.fn()}
        onChange={vi.fn()}
        onSave={vi.fn()}
        onStartEdit={vi.fn()}
        value="Line one\nLine two"
      />,
    );
    const note = screen.getByText("Line one\nLine two", {
      normalizer: (text) => text,
    });
    expect(note.textContent).toBe("Line one\nLine two");
    expect(note).toHaveClass(styles.noteText);
    expect(screen.queryByRole("button", { name: "Edit notes" })).toBeNull();
  });

  it("keeps two-line notes as text when edit permission is lost", () => {
    render(
      <PracticeNotesCard
        canEdit={false}
        isEditing
        isSaving={false}
        notes="Read-only note"
        onCancel={vi.fn()}
        onChange={vi.fn()}
        onSave={vi.fn()}
        onStartEdit={vi.fn()}
        value="draft"
      />,
    );
    const note = screen.getByText("Read-only note");
    expect(note).toHaveClass(styles.noteText);
    expect(screen.queryByRole("textbox", { name: "Notes" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit notes" })).toBeNull();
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

  it("keeps the side column at least 300px wide beside the main column, and one column under 1024px", () => {
    const css = readFileSync(
      "src/app/(workspace)/process/[id]/PracticeCockpitCards.module.css",
      "utf8",
    );
    const bodyRules = [...css.matchAll(/\.body\s*\{([\s\S]*?)\}/g)].map(
      (match) => match[1],
    );
    const columns = (rule: string) =>
      [...rule.matchAll(/grid-template-columns:\s*([^;]+);/g)].map(
        (match) => match[1],
      );

    expect(bodyRules).toHaveLength(2);
    expect(columns(bodyRules[0])).toEqual([
      "minmax(0, 2fr) minmax(300px, 1fr)",
    ]);
    expect(columns(bodyRules[1])).toEqual(["minmax(0, 1fr)"]);
    expect(css).toMatch(
      /@media \(max-width: 1023px\) \{\s*\.body \{\s*grid-template-columns: minmax\(0, 1fr\);\s*\}\s*\}/,
    );
    expect(css.match(/@media/g)).toHaveLength(1);
  });

  it("pins each grid column and wraps unbroken note text within its own rule", () => {
    const css = readFileSync(
      "src/app/(workspace)/process/[id]/PracticeCockpitCards.module.css",
      "utf8",
    );
    const rule = (selector: string) =>
      css.match(new RegExp(`${selector}\\s*\\{([\\s\\S]*?)\\}`))?.[1] ?? "";

    expect(rule("\\.main")).toContain("grid-template-columns: minmax(0, 1fr)");
    expect(rule("\\.side")).toContain("grid-template-columns: minmax(0, 1fr)");
    expect(rule("\\.noteText")).toContain("overflow-wrap: anywhere");
    expect(rule("\\.noteText")).toContain("white-space: pre-wrap");
  });

  it("uses the contract payment marks for each pill tone", () => {
    const css = readFileSync(
      "src/app/(workspace)/process/[id]/PracticeCockpitCards.module.css",
      "utf8",
    );
    const baseMark = css.match(/\.pill::before\s*\{([^}]*)\}/m)?.[1];
    const waitMark = css.match(/\.pillwait::before\s*\{([^}]*)\}/m)?.[1];
    const doneMark = css.match(/\.pilldone::before\s*\{([^}]*)\}/m)?.[1];
    const warnMark = css.match(/\.pillwarn::before\s*\{([^}]*)\}/m)?.[1];

    expect(baseMark).toContain("background: currentColor");
    expect(baseMark).not.toContain("border:");
    expect(waitMark).toContain("border: 1.5px solid currentColor");
    expect(doneMark).toContain("rotate(-45deg)");
    expect(warnMark).toContain("clip-path: polygon(");
  });

  it("draws text actions with the approved token-based treatment", () => {
    const css = readFileSync(
      "src/app/(workspace)/process/[id]/PracticeCockpitCards.module.css",
      "utf8",
    );
    const textActionRule = css.match(
      /\.textButton,\s*\.rows \.textButton\s*\{([^}]*)\}/m,
    );

    expect(textActionRule?.[1]).toContain("color: var(--bz-copper-text)");
    expect(textActionRule?.[1]).toContain("text-decoration: underline");
    expect(textActionRule?.[1]).toContain("white-space: nowrap");
    expect(textActionRule?.[1]).toContain("min-height: 24px");
    expect(css).toMatch(
      /\.rows a,\s*\.rows button\s*\{\s*color: var\(--bz-text-1\);/m,
    );
    expect(css).not.toContain("8ch");
  });

  it("marks only text actions with the text-action class", () => {
    render(
      <>
        {money({ editingPrice: "quoted" })}
        <PracticeNotesCard
          canEdit
          isEditing
          isSaving={false}
          notes="Saved note"
          onCancel={vi.fn()}
          onChange={vi.fn()}
          onSave={vi.fn()}
          onStartEdit={vi.fn()}
          value="Draft note"
        />
        {money()}
        <PracticeDetailsCard
          canEdit
          formatDate={(date) => date}
          formatLongSpan={(days) => `${days}`}
          isUpdatingPriority={false}
          onCyclePriority={vi.fn()}
          priority="normal"
        />
      </>,
    );

    expect(
      within(screen.getAllByTestId("practice-money-card")[0]).getByRole(
        "button",
        { name: "Save" },
      ),
    ).toHaveClass(styles.textButton);
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveClass(
      styles.textButton,
    );
    expect(
      within(screen.getByTestId("practice-notes-card")).getByRole("button", {
        name: "Save",
      }),
    ).toHaveClass(styles.textButton);
    for (const priceButton of screen.getAllByTitle("Click to edit", {
      exact: true,
    })) {
      expect(priceButton).not.toHaveClass(styles.textButton);
    }
    expect(
      screen.getByRole("button", { name: /Normal.*cycle priority/ }),
    ).not.toHaveClass(styles.textButton);
  });

  it("keeps the text-action class on Change, Edit notes and the history toggle", () => {
    const entries = Array.from({ length: 7 }, (_, index) => ({
      at: `2026-11-${String(20 - index).padStart(2, "0")}T12:00:00.000Z`,
      by: `Member ${index}`,
      from: "waiting_documents",
      to: "sending_invoice",
    }));
    render(
      <>
        {money({ canEdit: true, onToggleInvoicePicker: vi.fn() })}
        <PracticeNotesCard
          canEdit
          isEditing={false}
          isSaving={false}
          notes="Saved note"
          onCancel={vi.fn()}
          onChange={vi.fn()}
          onSave={vi.fn()}
          onStartEdit={vi.fn()}
          value="Saved note"
        />
        <PracticeStatusHistoryCard entries={entries} />
      </>,
    );

    expect(screen.getByRole("button", { name: "Change" })).toHaveClass(
      styles.textButton,
    );
    expect(screen.getByRole("button", { name: "Edit notes" })).toHaveClass(
      styles.textButton,
    );
    const showAll = screen.getByRole("button", { name: "Show all 7" });
    expect(showAll).toHaveClass(styles.textButton);
    fireEvent.click(showAll);
    expect(screen.getByRole("button", { name: "Show fewer" })).toHaveClass(
      styles.textButton,
    );
  });
});
