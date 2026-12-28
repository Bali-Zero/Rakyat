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
  rowError = null,
}: {
  rowError?: string | null;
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
      rowError={rowError}
      onRetry={noop}
      onChooseAnother={noop}
      onPick={noop}
      onLink={noop}
      onSkip={noop}
      onClassify={noop}
      onConfirmed={noop}
      exclusive={exclusive}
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
      expect(screen.getByRole("button", { name: /^Confirm payment/ })).toBeDisabled();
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
    fireEvent.click(screen.getByTestId("cc-show-paid"));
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
  it("shows the five likeliest invoices, with the rest behind one link and no inner scroll box", () => {
    renderPanel({
      item: inboxItem({
        amount_idr: 3_300_000,
        description: "TRANSFER CONTOH",
        company_key: "contoh",
        open_candidates: 12,
      }),
      candidates: many(100, 12),
    });
    const rows = () => screen.getAllByTestId(/^cc-cand-/);
    expect(rows().map((row) => row.dataset.testid)).toEqual(
      [100, 101, 102, 103, 104].map((id) => `cc-cand-${id}`),
    );
    expect(screen.getByTestId("cc-more-open")).toHaveTextContent(
      "Show 7 more invoices",
    );
    expect(document.querySelectorAll(".overflow-y-auto")).toHaveLength(0);
    expect(screen.queryByText(/closest are shown/)).toBeNull();
    expect(screen.queryByText(/invoices have this amount/)).toBeNull();
    fireEvent.click(screen.getByTestId("cc-more-open"));
    expect(rows()).toHaveLength(12);
    expect(screen.queryByTestId("cc-more-open")).toBeNull();
    expect(document.querySelectorAll(".overflow-y-auto")).toHaveLength(0);
  });

  it("says the one remaining invoice in the singular and shows a short list whole", () => {
    renderPanel({ candidates: many(100, 6) });
    expect(screen.getAllByTestId(/^cc-cand-/)).toHaveLength(5);
    expect(screen.getByTestId("cc-more-open")).toHaveTextContent(
      "Show 1 more invoice",
    );
    expect(screen.getByTestId("cc-more-open")).not.toHaveTextContent("invoices");
  });

  it("keeps the invoices already marked paid behind their own link, with their count", () => {
    renderPanel({ candidates: many(100, 3), recorded: many(200, 9) });
    expect(screen.getAllByTestId(/^cc-cand-/)).toHaveLength(3);
    expect(screen.queryByTestId("cc-more-open")).toBeNull();
    expect(screen.queryByText("Already marked paid")).toBeNull();
    const link = screen.getByTestId("cc-show-paid");
    expect(link).toHaveTextContent("Show invoices already marked paid (9)");
    fireEvent.click(link);
    expect(screen.getAllByTestId(/^cc-cand-/)).toHaveLength(12);
    expect(screen.getByRole("heading", { name: "Already marked paid" })).toBeInTheDocument();
    expect(screen.queryByTestId("cc-show-paid")).toBeNull();
  });

  it("lets both links wrap on a narrow phone instead of running off the screen", () => {
    renderPanel({ candidates: many(100, 8), recorded: many(200, 9) });
    for (const id of ["cc-more-open", "cc-show-paid"]) {
      const link = screen.getByTestId(id);
      expect(link.className).toContain("whitespace-normal");
      expect(link.className).toContain("max-w-full");
      expect(link.className).not.toContain("whitespace-nowrap");
    }
  });

  it("opens a row to link with its recorded invoices showing and the suggestion picked", () => {
    const paid = candidate({ invoice_id: 207, invoice_number: "INV-207" });
    renderPanel({
      situation: "link",
      item: inboxItem({
        amount_idr: 3_300_000,
        company_key: "contoh",
        open_candidates: 0,
        recorded_candidates: 1,
        suggestion: paid,
      }),
      candidates: many(100, 2),
      recorded: [paid],
      pick: null,
      pair: false,
    });
    expect(screen.queryByTestId("cc-show-paid")).toBeNull();
    const row = screen.getByTestId("cc-cand-207");
    expect(row).toHaveTextContent("Suggested");
    expect(screen.getByRole("heading", { name: "Already marked paid" })).toBeInTheDocument();
  });

  it("shows the recorded invoices when one of them is the pick, whatever the tab", () => {
    const paid = candidate({ invoice_id: 207, invoice_number: "INV-207" });
    renderPanel({
      candidates: many(100, 2),
      recorded: [paid],
      pick: { txnId: 1, candidate: paid, group: "recorded" },
    });
    expect(screen.queryByTestId("cc-show-paid")).toBeNull();
    expect(within(screen.getByTestId("cc-cand-207")).getByRole("radio")).toBeChecked();
  });

  it("keeps a picked invoice in view even when it is beyond the first five", () => {
    const list = many(100, 12);
    renderPanel({
      candidates: list,
      pick: { txnId: 1, candidate: list[9], group: "open" },
    });
    expect(screen.getAllByTestId(/^cc-cand-/)).toHaveLength(12);
    expect(within(screen.getByTestId("cc-cand-109")).getByRole("radio")).toBeChecked();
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
    expect(row).toHaveClass("grid-cols-[18px_36px_minmax(0,1fr)]");
    expect(row).toHaveTextContent(number);
    expect(row).toHaveTextContent(client);
    expect(row.querySelector(".truncate")).toBeNull();
  });

  it("opens classification for no match and keeps the correct footer actions", () => {
    renderPanel({ situation: "nomatch", candidates: [] });
    expect(screen.getByTestId("cc-nothing")).toHaveTextContent(
      "No open invoice of the receiving company fits this amount.",
    );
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

describe("the answer sits next to the choice", () => {
  const short = candidate({
    invoice_id: 31,
    invoice_number: "INV-031",
    invoice_amount_idr: 3_700_000,
    amount_delta_idr: -400_000,
    reasons: ["Less than the invoice"],
  });
  const longer = candidate({
    invoice_id: 32,
    invoice_number: "INV-032",
    invoice_amount_idr: 3_800_000,
    amount_delta_idr: -500_000,
    reasons: ["Less than the invoice"],
  });
  const same = candidate({
    invoice_id: 33,
    invoice_amount_idr: 3_300_000,
    reasons: ["Same amount"],
  });

  it("asks about a difference right under the picked invoice, before the next one", () => {
    renderPanel({
      candidates: [short, longer],
      pick: { txnId: 1, candidate: short, group: "open" },
    });
    const answer = screen.getByTestId("cc-answer");
    expect(screen.getByTestId("cc-cand-31").nextElementSibling).toBe(answer);
    expect(answer.nextElementSibling).toBe(screen.getByTestId("cc-cand-32"));
    expect(answer).toHaveTextContent(/400\.000 less than the invoice/);
    expect(answer).toHaveClass("bg-[var(--cc-sel)]");
    expect(screen.getByTestId("cc-cand-31")).not.toHaveClass("border-b");
    expect(screen.getByTestId("cc-cand-32")).toHaveClass("border-b");
  });

  it("moves the question with the pick", () => {
    renderPanel({
      candidates: [short, longer],
      pick: { txnId: 1, candidate: longer, group: "open" },
    });
    expect(screen.getByTestId("cc-cand-31").nextElementSibling).toBe(
      screen.getByTestId("cc-cand-32"),
    );
    expect(screen.getByTestId("cc-cand-32").nextElementSibling).toBe(
      screen.getByTestId("cc-answer"),
    );
    expect(screen.getByTestId("cc-answer")).toHaveTextContent(
      /500\.000 less than the invoice/,
    );
  });

  it("asks the email question of an old payment under the pick; the foot keeps the buttons and the note", () => {
    renderPanel({
      candidates: [same],
      pick: { txnId: 1, candidate: same, group: "open" },
    });
    const answer = screen.getByTestId("cc-answer");
    expect(screen.getByTestId("cc-cand-33").nextElementSibling).toBe(answer);
    expect(within(answer).getAllByRole("radio")).toHaveLength(2);
    expect(
      within(answer).getByTestId("confirm-email-note"),
    ).toBeInTheDocument();
    expect(
      within(screen.getByTestId("cc-foot")).queryByRole("radio"),
    ).toBeNull();
  });

  it("brings the email question and Confirm right under a pick that asks nothing else", () => {
    renderPanel({
      item: inboxItem({
        amount_idr: 3_300_000,
        txn_date: new Date().toISOString().slice(0, 10),
        company_key: "contoh",
        open_candidates: 1,
      }),
      candidates: [same],
      pick: { txnId: 1, candidate: same, group: "open" },
    });
    const answer = screen.getByTestId("cc-answer");
    expect(screen.getByTestId("cc-cand-33").nextElementSibling).toBe(answer);
    expect(answer.children).toHaveLength(2);
    expect(answer.firstElementChild).toBe(
      screen.getByRole("group", { name: "Send the 'payment received' emails?" }),
    );
    expect(answer.lastElementChild).toBe(screen.getByTestId("cc-foot"));
    expect(
      within(answer).getByRole("button", { name: /^Confirm payment/ }),
    ).toBeEnabled();
  });

  it("brings Confirm and the errors under the question of the picked row", () => {
    renderPanel({
      candidates: [short, longer],
      pick: { txnId: 1, candidate: short, group: "open" },
      rowError: "Could not save. Try again.",
    });
    const answer = screen.getByTestId("cc-answer");
    const foot = within(answer).getByTestId("cc-foot");
    expect(answer.lastElementChild).toBe(foot);
    expect(screen.getAllByTestId("cc-foot")).toHaveLength(1);
    expect(within(foot).getByRole("alert")).toHaveTextContent(
      "Could not save. Try again.",
    );
    expect(answer.nextElementSibling).toBe(screen.getByTestId("cc-cand-32"));
  });

  it("says under a recorded payment why it cannot be linked, with Link right there", () => {
    const refused = candidate({
      invoice_id: 35,
      invoice_number: "INV-035",
      invoice_amount_idr: 2_301_459,
      link_allowed: false,
      link_fx_idr: null,
      link_excess_idr: 955_459,
    });
    renderPanel({
      situation: "link",
      candidates: [],
      recorded: [refused],
      pick: { txnId: 1, candidate: refused, group: "recorded" },
    });
    const answer = screen.getByTestId("cc-answer");
    expect(screen.getByTestId("cc-cand-35").nextElementSibling).toBe(answer);
    expect(within(answer).getByTestId("cc-link-refused")).toHaveTextContent(
      "by Rp 955.459",
    );
    expect(
      within(answer).getByRole("button", { name: "Link payment" }),
    ).toBeDisabled();
  });

  it("asks under the sure card, before the link to choose another", () => {
    renderPanel({
      situation: "confirm",
      candidates: [same],
      pick: { txnId: 1, candidate: same, group: "open" },
      pair: true,
    });
    const answer = screen.getByTestId("cc-answer");
    expect(answer.previousElementSibling).toHaveClass("rounded-xl");
    expect(answer.nextElementSibling).toBe(
      screen.getByRole("button", { name: /choose a different invoice/i }),
    );
    expect(answer).not.toHaveClass("bg-[var(--cc-sel)]");
  });

  it("keeps the question just above the foot when no list shows the pick", () => {
    renderPanel({
      candidates: [longer],
      pick: { txnId: 1, candidate: short, group: "open" },
    });
    const answer = screen.getByTestId("cc-answer");
    expect(answer.nextElementSibling).toBe(screen.getByTestId("cc-foot"));
    expect(screen.getByTestId("cc-cand-32").nextElementSibling).toBeNull();
    expect(answer).toHaveTextContent(/400\.000 less than the invoice/);
  });

  it("keeps the foot in the flow of the panel, at its end while nothing is picked, with the errors", () => {
    renderPanel({ rowError: "Could not save. Try again." });
    const foot = screen.getByTestId("cc-foot");
    expect(foot).not.toHaveClass("sticky");
    expect(within(foot).getByRole("alert")).toHaveTextContent(
      "Could not save. Try again.",
    );
    expect(foot.nextElementSibling).toBeNull();
    expect(screen.getByTestId("cc-opened")).toHaveClass("scroll-mt-16");
  });

  it("stands in a screen-tall room on a phone, so the tap can bring its top under the header while it loads", () => {
    renderPanel();
    const panel = screen.getByTestId("cc-opened");
    expect(panel).toHaveClass("scroll-mt-16");
    // the card keeps the height of its content
    expect(panel.className).not.toMatch(/min-h-/);
    expect(panel.parentElement).toBe(screen.getByTestId("cc-opened-room"));
    expect(panel.parentElement).toHaveClass("min-w-0", "max-md:min-h-lvh");
  });
});

describe("a line that says no invoice fits names the company it looked at, and leads to the search", () => {
  const ours = {
    key: "contoh",
    company_name: "PT Contoh",
    bank_name: null,
    account_number: null,
    data_through: null,
    statements: 1,
    to_reconcile: 1,
  };
  const every = "Search by name: it also finds the other companies' invoices.";
  const searchField = () =>
    screen.getByRole("searchbox", {
      name: "Search a client, a company or an invoice number",
    });

  it("with no invoice at all, names the company; its link takes her to the search field", () => {
    renderPanel({ situation: "nomatch", candidates: [], company: ours });
    expect(screen.getByTestId("cc-nothing")).toHaveTextContent(
      `No open invoice of PT Contoh fits this amount. ${every}`,
    );
    expect(searchField()).not.toHaveFocus();
    fireEvent.click(screen.getByTestId("cc-nothing-search"));
    expect(searchField()).toHaveFocus();
    expect(screen.getByText("What is this money?")).toBeInTheDocument();
  });

  it("with invoices of other amounts only, names the company; its link takes her to the search field", () => {
    renderPanel({
      company: ours,
      item: inboxItem({ amount_idr: 3_300_000, company_key: "contoh" }),
      candidates: [
        candidate({
          invoice_amount_idr: 5_000_000,
          reasons: ["possible partial payment (transfer < invoice)"],
        }),
      ],
    });
    expect(screen.getByTestId("cc-no-same-amount")).toHaveTextContent(
      `No open invoice of PT Contoh fits this amount. ${every}`,
    );
    fireEvent.click(screen.getByTestId("cc-no-same-search"));
    expect(searchField()).toHaveFocus();
  });

  it("before the paid invoices of the amount, names the company", () => {
    renderPanel({
      company: ours,
      item: inboxItem({
        amount_idr: 3_300_000,
        company_key: "contoh",
        recorded_candidates: 1,
      }),
      candidates: [],
      recorded: [
        candidate({
          invoice_amount_idr: 3_300_000,
          reasons: ["exact amount match"],
        }),
      ],
    });
    expect(screen.getByTestId("cc-no-same-amount")).toHaveTextContent(
      "No open invoice of PT Contoh has this amount. One invoice already marked paid has it:",
    );
  });

  it.each([null, "other", "account:999000111"])(
    "on an account no company of the registry owns (%s) the line stays as it was, with no link",
    (key) => {
      renderPanel({
        situation: "nomatch",
        candidates: [],
        company: {
          ...ours,
          key: key ?? "other",
          company_name: "Unassigned bank account",
        },
        item: inboxItem({ amount_idr: 3_300_000, company_key: key }),
      });
      expect(screen.getByTestId("cc-nothing").textContent).toBe(
        "No open invoice fits this amount.",
      );
      expect(screen.queryByTestId("cc-nothing-search")).toBeNull();
    },
  );

  it("on an owned account whose company list has not loaded, the line speaks of the receiving company and keeps the search", () => {
    renderPanel({
      item: inboxItem({ amount_idr: 3_300_000, company_key: "contoh" }),
      candidates: [
        candidate({
          invoice_amount_idr: 5_000_000,
          reasons: ["possible partial payment (transfer < invoice)"],
        }),
      ],
    });
    expect(screen.getByTestId("cc-no-same-amount").textContent).toBe(
      `No open invoice of the receiving company fits this amount. ${every}`,
    );
    fireEvent.click(screen.getByTestId("cc-no-same-search"));
    expect(searchField()).toHaveFocus();
  });

  it("a company row without a name reads the same as one not loaded yet", () => {
    renderPanel({
      situation: "nomatch",
      candidates: [],
      company: { ...ours, company_name: "" },
    });
    expect(screen.getByTestId("cc-nothing").textContent).toBe(
      `No open invoice of the receiving company fits this amount. ${every}`,
    );
  });
});

describe("a full list when the light counted no open invoice of the amount", () => {
  const ours = {
    key: "contoh",
    company_name: "PT Contoh",
    bank_name: null,
    account_number: null,
    data_through: null,
    statements: 1,
    to_reconcile: 1,
  };
  const twenty = Array.from({ length: 20 }, (_, i) =>
    candidate({
      invoice_id: i + 1,
      practice_id: i + 501,
      invoice_amount_idr: 5_000_000,
      reasons: ["possible partial payment (transfer < invoice)"],
    }),
  );
  const paid = [
    candidate({
      invoice_id: 90,
      practice_id: 590,
      invoice_amount_idr: 3_300_000,
      reasons: ["exact amount match"],
    }),
  ];
  const panel = (
    open: number | undefined,
    withPaid: boolean,
    key: string | null = "contoh",
  ) =>
    renderPanel({
      company: key === "contoh" ? ours : undefined,
      item: inboxItem({
        amount_idr: 3_300_000,
        company_key: key,
        // An item the page got from an older server has no count: undefined, read as unknown.
        open_candidates: open as number,
        recorded_candidates: withPaid ? 1 : 0,
      }),
      candidates: twenty,
      recorded: withPaid ? paid : [],
    });
  const line = () => screen.getByTestId("cc-no-same-amount");
  const FULL_OF =
    "None of the 20 likeliest open invoices of PT Contoh has this amount.";
  const PAID_ONE = "One invoice already marked paid has it:";

  it("(a) paid invoices of the amount and a count of 0: the definite company line, no search button", () => {
    panel(0, true);
    expect(line().textContent).toBe(
      `No open invoice of PT Contoh has this amount. ${PAID_ONE}`,
    );
    expect(screen.queryByTestId("cc-no-same-search")).toBeNull();
  });

  it("(b) a count of 1 (an FX-band invoice the light counted): the full-list line names the company, with the search", () => {
    panel(1, true);
    expect(line().textContent).toBe(
      `${FULL_OF} Search by name for the others. ${PAID_ONE}`,
    );
    expect(screen.getByTestId("cc-no-same-search")).toBeInTheDocument();
  });

  it("(c) no paid of the amount and a count of 0: the no-fit line, with the search of every company", () => {
    panel(0, false);
    expect(line().textContent).toBe(
      "No open invoice of PT Contoh fits this amount. Search by name: it also finds the other companies' invoices.",
    );
    expect(screen.getByTestId("cc-no-same-search")).toBeInTheDocument();
  });

  it("(d) no paid of the amount and a count of 2: the full-list line names the company, with the search", () => {
    panel(2, false);
    expect(line().textContent).toBe(
      `${FULL_OF} Search by name for the others.`,
    );
    expect(screen.getByTestId("cc-no-same-search")).toBeInTheDocument();
  });

  it("(e) an owned account, company list not loaded: the lines speak of the receiving company", () => {
    const loading = (open: number, withPaid: boolean) =>
      renderPanel({
        item: inboxItem({
          amount_idr: 3_300_000,
          company_key: "contoh",
          open_candidates: open,
          recorded_candidates: withPaid ? 1 : 0,
        }),
        candidates: twenty,
        recorded: withPaid ? paid : [],
      });
    const { unmount } = loading(0, true);
    expect(line().textContent).toBe(
      `No open invoice of the receiving company has this amount. ${PAID_ONE}`,
    );
    unmount();
    loading(2, false);
    expect(line().textContent).toBe(
      "None of the 20 likeliest open invoices of the receiving company has this amount. Search by name for the others.",
    );
  });

  it("(e) no receiver: the same lines without a company", () => {
    const { unmount } = panel(0, true, "other");
    expect(line().textContent).toBe(
      `No open invoice has this amount. ${PAID_ONE}`,
    );
    expect(screen.queryByTestId("cc-no-same-search")).toBeNull();
    unmount();
    panel(2, true, "other");
    expect(line().textContent).toBe(
      `None of the 20 likeliest open invoices has this amount. Search by name for the others. ${PAID_ONE}`,
    );
  });

  it("(e) no receiver, no paid: the full-list line without a company, or the plain no-fit line", () => {
    const { unmount } = panel(2, false, "other");
    expect(line().textContent).toBe(
      "None of the 20 likeliest invoices has this amount. Search by name for the others.",
    );
    unmount();
    panel(0, false, "other");
    expect(line().textContent).toBe("No open invoice fits this amount.");
  });

  it("(f) an older item with no count and a full list keeps the doubt and the search, paid or not", () => {
    const { unmount } = panel(undefined, true);
    expect(line().textContent).toBe(
      `${FULL_OF} Search by name for the others. ${PAID_ONE}`,
    );
    expect(screen.getByTestId("cc-no-same-search")).toBeInTheDocument();
    unmount();
    panel(undefined, false);
    expect(line().textContent).toBe(
      `${FULL_OF} Search by name for the others.`,
    );
    expect(screen.getByTestId("cc-no-same-search")).toBeInTheDocument();
  });
});
