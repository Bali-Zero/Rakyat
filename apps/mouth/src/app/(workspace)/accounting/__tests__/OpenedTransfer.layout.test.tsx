/** The inline payment review keeps the transfer context and actions readable at any width. */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { OpenedTransfer } from "../_components/OpenedTransfer";
import { candidate, inboxItem } from "./fixtures";

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ error: vi.fn(), success: vi.fn() }),
}));

const noop = vi.fn();
const exclusive = (write: () => Promise<unknown>) => write();
type Candidate = ReturnType<typeof candidate>;

function renderPanel({
  situation = "choose",
  item = inboxItem({
    amount_idr: 3_300_000,
    description: "TRANSFER CONTOH",
    company_key: "contoh",
    open_candidates: 1,
  }),
  candidates = [
    candidate({
      invoice_amount_idr: 3_300_000,
      invoice_number: "INV-2026-011",
      service_name: "KITAS extension",
      bill_to_company: "PT CONTOH",
      invoice_issued_at: "2026-01-15",
      reasons: ["Same amount"],
    }),
  ],
  recorded = [],
  pick = null,
  pair = false,
  company,
}: {
  situation?: "confirm" | "link" | "choose" | "nomatch";
  item?: ReturnType<typeof inboxItem>;
  candidates?: Candidate[];
  recorded?: Candidate[];
  pick?: {
    txnId: number;
    candidate: Candidate;
    group: "open" | "recorded";
  } | null;
  pair?: boolean;
  company?: {
    key: string;
    company_name: string;
    bank_name: string | null;
    account_number: string | null;
    data_through: string | null;
    statements: number;
    to_reconcile: number;
  };
} = {}) {
  return render(
    <OpenedTransfer
      situation={situation}
      item={item}
      rowsCount={2}
      candidates={{
        txn_id: item.txn_id,
        transfer_amount_idr: item.amount_idr,
        candidates,
        recorded_candidates: recorded,
      }}
      loading={false}
      failed={false}
      pair={pair}
      nothing={situation === "nomatch"}
      pick={pick}
      locked={false}
      rowError={null}
      onRetry={noop}
      onChooseAnother={noop}
      onPick={noop}
      onLink={noop}
      onSkip={noop}
      onClassify={noop}
      onConfirmed={noop}
      exclusive={exclusive}
      historical={false}
      company={company}
    />,
  );
}

describe("opened transfer payment panel", () => {
  it.each(["open", "recorded"] as const)(
    "ignores a %s pick belonging to another transfer",
    (group) => {
      const other = candidate({ client_name: "Example Other" });
      renderPanel({ pair: true, pick: { txnId: 72, candidate: other, group } });
      expect(screen.getByRole("button", { name: "Confirm payment" })).toBeDisabled();
      expect(screen.getByTestId("cc-note")).toHaveTextContent("Pick the invoice");
      expect(screen.queryByText("Example Other")).toBeNull();
      expect(screen.getByRole("radio")).not.toBeChecked();
    },
  );

  it("shows money received context, with payer and bank details that can be hidden", () => {
    renderPanel({
      item: inboxItem({
        amount_idr: 3_300_000,
        payer_name: "PENGIRIM CONTOH",
        description: "INVOICE 011",
        company_key: "contoh",
        open_candidates: 1,
      }),
      company: {
        key: "contoh",
        company_name: "PT Contoh",
        bank_name: "Bank Contoh",
        account_number: "1234",
        data_through: null,
        statements: 1,
        to_reconcile: 1,
      },
    });
    const head = screen.getByText("Money received").closest("header");
    expect(head).not.toBeNull();
    expect(head).toHaveTextContent("Money received");
    expect(head).toHaveTextContent("PENGIRIM CONTOH");
    expect(head).toHaveTextContent("Bank Contoh");
    expect(head).toHaveTextContent("PT Contoh");
    expect(screen.queryByTestId("cc-bank-memo")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /show bank line/i }));
    expect(screen.getByTestId("cc-bank-memo")).toHaveTextContent("INVOICE 011");
    fireEvent.click(screen.getByRole("button", { name: /hide bank line/i }));
    expect(screen.queryByTestId("cc-bank-memo")).toBeNull();
  });

  it("uses the description as the payer fallback and names an unassigned account", () => {
    renderPanel({
      item: inboxItem({
        description: "TRANSFER PENGIRIM",
        company_key: null,
        open_candidates: 1,
      }),
    });
    const head = screen.getByText("Money received").closest("header");
    expect(head).not.toBeNull();
    expect(head).toHaveTextContent("TRANSFER PENGIRIM");
    expect(head).toHaveTextContent("Unassigned bank account");
    expect(screen.queryByRole("button", { name: "Show bank line" })).toBeNull();
  });

  it("lists invoice radio choices as quiet identity details and separates recorded invoices", () => {
    const open = candidate({
      invoice_number: "INV-011",
      service_name: "KITAS extension",
      bill_to_company: "PT Contoh",
      invoice_issued_at: "2026-01-15",
      reasons: ["same amount"],
    });
    const paid = candidate({
      invoice_id: 12,
      invoice_number: "INV-012",
      service_name: "VOA",
      reasons: ["already paid"],
    });
    renderPanel({ candidates: [open], recorded: [paid] });
    expect(
      screen.getByRole("heading", { name: "This pays for" }),
    ).toBeInTheDocument();
    const row = screen.getByTestId("cc-cand-11");
    expect(within(row).getByRole("radio")).not.toBeChecked();
    expect(row).toHaveTextContent("CONTOH PT");
    expect(row).toHaveTextContent("INV-011");
    expect(row).toHaveTextContent("KITAS extension");
    expect(row).toHaveTextContent("PT Contoh");
    expect(row).toHaveTextContent("15 Jan");
    expect(row).toHaveTextContent("same amount");
    expect(screen.getByText("Already marked paid")).toBeInTheDocument();
    expect(document.querySelector("[data-testid='cc-band']")).toBeNull();
  });

  const issuedElsewhere = candidate({
    invoice_id: 13,
    client_name: "Example Client",
    other_company: true,
    issuer_company_name: "PT Example Issuer",
    receiver_company_name: "PT Example Receiver",
  });
  const receiverCompany = {
    key: "contoh",
    company_name: "PT Example Receiver",
    bank_name: "Bank Contoh",
    account_number: "1234",
    data_through: null,
    statements: 1,
    to_reconcile: 1,
  };

  it("says whose invoice it is and where the money arrived, only under the other company's row", () => {
    renderPanel({ candidates: [issuedElsewhere, candidate({ invoice_id: 12 })] });
    expect(screen.getByTestId("cc-cand-13")).toHaveTextContent(
      "Invoice of PT Example Issuer — the money arrived at PT Example Receiver",
    );
    expect(screen.getByTestId("cc-cand-12")).not.toHaveTextContent("Invoice of");
  });

  it("asks the other-company question when that row is picked", () => {
    renderPanel({
      candidates: [issuedElsewhere],
      pick: { txnId: 1, candidate: issuedElsewhere, group: "open" },
      company: receiverCompany,
    });
    expect(
      screen.getByRole("group", {
        name: "This invoice is PT Example Issuer's. The money arrived on PT Example Receiver's account.",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("checkbox", {
        name: "Record the payment anyway. The money stays on PT Example Receiver's account.",
      }),
    ).not.toBeChecked();
  });

  const many = (first: number, length: number) =>
    Array.from({ length }, (_, index) =>
      candidate({
        invoice_id: first + index,
        invoice_number: `INV-${first + index}`,
      }),
    );
  const boxOf = (invoiceId: number) =>
    screen.getByTestId(`cc-cand-${invoiceId}`).parentElement as HTMLElement;

  it("keeps a long list of invoices in a box that scrolls, with its heading and its count outside", () => {
    renderPanel({
      item: inboxItem({
        amount_idr: 3_300_000,
        description: "TRANSFER CONTOH",
        company_key: "contoh",
        open_candidates: 30,
      }),
      candidates: many(100, 12),
    });
    const box = boxOf(100);
    expect(box).toHaveClass("max-h-[22rem]", "overflow-y-auto");
    expect(within(box).getAllByRole("radio")).toHaveLength(12);
    expect(box).not.toContainElement(screen.getByText("Open invoices"));
    expect(box).not.toContainElement(
      screen.getByText("30 invoices have this amount; the 12 closest are shown."),
    );
    expect(box).not.toContainElement(screen.getByTestId("cc-foot"));
    expect(box).not.toContainElement(
      screen.getByPlaceholderText(
        "Search a client, a company or an invoice number",
      ),
    );
    expect(document.querySelectorAll(".overflow-y-auto")).toHaveLength(1);
  });

  it("says beside each heading how many invoices its list holds, when more than one", () => {
    const view = renderPanel({
      candidates: many(100, 12),
      recorded: many(200, 9),
    });
    const beside = (heading: string) =>
      screen.getByText(heading).parentElement as HTMLElement;
    expect(screen.getByRole("heading", { name: "Open invoices" })).toBe(
      screen.getByText("Open invoices"),
    );
    expect(beside("Open invoices")).toHaveTextContent(/^Open invoices12 invoices$/);
    expect(beside("Already marked paid")).toHaveTextContent(
      /^Already marked paid9 invoices$/,
    );
    expect(boxOf(100)).not.toContainElement(beside("Open invoices"));
    view.unmount();
    renderPanel({ recorded: many(200, 1) });
    expect(beside("Open invoices")).toHaveTextContent(/^Open invoices$/);
    expect(beside("Already marked paid")).toHaveTextContent(
      /^Already marked paid$/,
    );
  });

  it("gives open and recorded invoices a shorter box each, so both stay in view", () => {
    renderPanel({ candidates: many(100, 12), recorded: many(200, 9) });
    const open = boxOf(100);
    const paid = boxOf(200);
    expect(open).not.toBe(paid);
    for (const box of [open, paid]) {
      expect(box).toHaveClass("max-h-[13rem]", "overflow-y-auto");
      expect(box).not.toHaveClass("max-h-[22rem]");
      expect(box).not.toContainElement(screen.getByText("Open invoices"));
      expect(box).not.toContainElement(
        screen.getByText("Already marked paid"),
      );
    }
    expect(within(open).getAllByRole("radio")).toHaveLength(12);
    expect(within(paid).getAllByRole("radio")).toHaveLength(9);
    expect(
      screen.getByRole("radiogroup", { name: "This pays for" }),
    ).not.toHaveClass("overflow-y-auto");
  });

  it("uses a ticked sure card before offering a different invoice", () => {
    const selected = candidate({
      invoice_number: "INV-011",
      service_name: "KITAS extension",
    });
    renderPanel({
      situation: "confirm",
      candidates: [selected],
      pick: { txnId: 1, candidate: selected, group: "open" },
      pair: true,
    });
    expect(
      screen.getByText("INV-011", { exact: false }).closest(".rounded-xl"),
    ).toHaveClass("bg-[var(--cc-sel)]");
    expect(
      screen.getByRole("button", { name: /choose a different invoice/i }),
    ).toBeInTheDocument();
  });

  it("lets long memo, client and invoice references wrap within the available column", () => {
    const memo = "REFERENCE".repeat(30);
    const number = "INV-" + "7".repeat(70);
    const client = "Contoh".repeat(40);
    renderPanel({
      item: inboxItem({ description: memo }),
      candidates: [candidate({ invoice_number: number, client_name: client })],
    });
    const panel = screen.getByTestId("cc-opened");
    expect(panel).toHaveClass("min-w-0", "[overflow-wrap:anywhere]");
    expect(panel.querySelector("header")).toHaveTextContent(memo);
    const row = screen.getByTestId("cc-cand-11");
    expect(row).toHaveClass("grid-cols-[18px_minmax(0,1fr)]");
    expect(row).toHaveTextContent(number);
    expect(row).toHaveTextContent(client);
    expect(row.querySelector(".truncate")).toBeNull();
  });

  it("opens classification for no match and keeps the correct footer actions", () => {
    renderPanel({ situation: "nomatch", candidates: [] });
    expect(
      screen.getByText("No open invoice fits this amount."),
    ).toBeInTheDocument();
    expect(screen.getByText("What is this money?")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Not sure, skip" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /not a client payment/i }),
    ).toBeNull();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: /payment for a case/i }));
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  });
});
