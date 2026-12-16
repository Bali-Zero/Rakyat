/**
 * Attaching a payment proof by hand: one obvious button, what she types finds the invoice or the money
 * received, the confirmation says it moves no money, Undo puts the proof back, and the page never says
 * "link". Data is invented.
 */

import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { PaymentProofs, type ProofRow } from "../_components/PaymentProofs";
import { TransferProofs } from "../_components/TransferProofs";
import {
  PROOF_ATTACH_NOTE,
  PROOF_BACK,
  PROOF_CHANGED,
  PROOF_DONE,
} from "../_components/accountingMessages";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api: {
    get,
    post,
    getBaseUrl: () => "https://api.example.invalid",
    getToken: () => "synthetic-token",
    getCsrfToken: () => "synthetic-csrf",
  },
}));
vi.mock("@/lib/logger");

const BASE = "/api/crm/accounting/payment-proofs";
const row = (id: number, over: Partial<ProofRow> = {}): ProofRow => ({
  id,
  group: "Tax payments group",
  sender: "Sender A",
  posted_at: "2026-12-01T02:00:00+00:00",
  caption: [{ text: "synthetic caption " + id, with_file: true, seconds: 3 }],
  has_file: false,
  file_type: "image",
  version: 2,
  link: null,
  ...over,
});
const INVOICE = {
  invoice: { number: "INV-SYN-1", client: "Client A" },
  transfer: null,
};
const TRANSFER = {
  invoice: null,
  transfer: {
    day: "2026-12-02",
    amount_idr: 1500000,
    account: "Another account",
  },
};

let toLink: ProofRow[];
let linked: ProofRow[];
beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: false,
      status: 404,
      blob: async () => new Blob(["x"]),
    })),
  );
  get.mockReset();
  post.mockReset();
  toLink = [row(1)];
  linked = [];
  get.mockImplementation(async (path: string) => {
    if (path.includes("/invoices?"))
      return [
        {
          id: 5,
          number: "INV-SYN-1",
          client: "Client A",
          amount_idr: 1000000,
          paid: true,
          day: "2026-12-01",
        },
      ];
    if (path.endsWith("/movement-span")) return [];
    if (path.includes("/credits?"))
      return [
        {
          id: 9,
          day: "2026-12-02",
          amount_idr: 1500000,
          account: "Another account",
        },
      ];
    return path.endsWith("linked") ? linked : toLink;
  });
  post.mockResolvedValue({});
});

const openPicker = async () => {
  render(<PaymentProofs />);
  fireEvent.click(await screen.findByRole("button", { name: "Attach to…" }));
  return screen.getByRole("dialog");
};

describe("attaching a payment proof", () => {
  it("offers one button and says it moves no money and can be undone", async () => {
    const dialog = await openPicker();
    expect(within(dialog).getByText(PROOF_ATTACH_NOTE)).toBeTruthy();
    expect(PROOF_ATTACH_NOTE).toMatch(/moves no money.*undo/i);
    expect(screen.getAllByRole("button", { name: "Attach to…" })).toHaveLength(
      1,
    );
    expect(post).not.toHaveBeenCalled();
  });

  it("never says link, and the proof reads nothing", async () => {
    const dialog = await openPicker();
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Attach to an invoice" }),
    );
    expect(document.body.textContent).not.toMatch(/\blink/i);
    expect(screen.queryByRole("button", { name: /link/i })).toBeNull();
    expect(document.body.textContent).not.toMatch(
      /suggest|proposed|best match/i,
    );
  });

  it("attaches to an invoice found by what she types, then shows it attached", async () => {
    const dialog = await openPicker();
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Attach to an invoice" }),
    );
    fireEvent.change(
      within(dialog).getByLabelText("Invoice number or client name"),
      { target: { value: "INV-SYN" } },
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Search" }));
    expect(
      await within(dialog).findByText(/INV-SYN-1 · Client A/),
    ).toBeTruthy();
    expect(get).toHaveBeenCalledWith(BASE + "/invoices?q=INV-SYN");
    linked = [row(1, { version: 3, link: INVOICE })];
    toLink = [];
    fireEvent.click(
      within(dialog).getByRole("button", {
        name: "Attach to invoice INV-SYN-1",
      }),
    );
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith(BASE + "/1/link", {
        invoice_id: 5,
        version: 2,
      }),
    );
    expect(await screen.findByText(PROOF_DONE)).toBeTruthy();
    expect(
      await screen.findByText(/Attached to invoice INV-SYN-1 \(Client A\)/),
    ).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(
      screen.getByRole("heading", { name: "Proofs to attach (0)" }),
    ).toBeTruthy();
  });

  it("finds money received by the amount and days she types, starting around the day it was sent", async () => {
    const dialog = await openPicker();
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Attach to a bank transfer" }),
    );
    await waitFor(() =>
      expect(get).toHaveBeenCalledWith(
        BASE + "/credits?day_from=2026-11-28&day_to=2026-12-04",
      ),
    );
    fireEvent.change(
      within(dialog).getByLabelText("Amount received in rupiah"),
      { target: { value: "1.500.000" } },
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Search" }));
    await waitFor(() =>
      expect(get).toHaveBeenCalledWith(
        BASE +
          "/credits?day_from=2026-11-28&day_to=2026-12-04&amount_idr=1500000",
      ),
    );
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Show more days" }),
    );
    await waitFor(() =>
      expect(get).toHaveBeenCalledWith(
        BASE +
          "/credits?day_from=2026-11-21&day_to=2026-12-11&amount_idr=1500000",
      ),
    );
    fireEvent.click(
      await within(dialog).findByRole("button", {
        name: "Attach to the transfer of 2026-12-02",
      }),
    );
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith(BASE + "/1/link", {
        bank_txn_id: 9,
        version: 2,
      }),
    );
  });

  it("undo puts the proof back under Proofs to attach", async () => {
    toLink = [];
    linked = [row(1, { version: 3, link: INVOICE })];
    render(<PaymentProofs />);
    fireEvent.click(await screen.findByText("Attached"));
    const undo = await screen.findByRole("button", { name: "Undo" });
    expect(screen.queryByRole("button", { name: "Attach to…" })).toBeTruthy(); // its bank transfer place is free
    toLink = [row(1, { version: 4 })];
    linked = [];
    fireEvent.click(undo);
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith(BASE + "/1/unlink", {
        what: "invoice",
        version: 3,
      }),
    );
    expect(await screen.findByText(PROOF_BACK)).toBeTruthy();
    expect(
      await screen.findByRole("heading", { name: "Proofs to attach (1)" }),
    ).toBeTruthy();
  });

  it("an attached proof stays visible with an undo for each place and no attach button when both are taken", async () => {
    toLink = [];
    linked = [row(1, { link: { ...INVOICE, transfer: TRANSFER.transfer } })];
    render(<PaymentProofs />);
    fireEvent.click(await screen.findByText("Attached"));
    expect(
      await screen.findByText(/Attached to the bank transfer of 2026-12-02/),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Undo invoice" })).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Undo bank transfer" }),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Attach to…" })).toBeNull();
  });

  it("offers only the place that is still free", async () => {
    toLink = [];
    linked = [row(1, { link: TRANSFER })];
    render(<PaymentProofs />);
    fireEvent.click(await screen.findByText("Attached"));
    fireEvent.click(await screen.findByRole("button", { name: "Attach to…" }));
    const dialog = screen.getByRole("dialog");
    expect(
      within(dialog).queryByRole("button", {
        name: "Attach to a bank transfer",
      }),
    ).toBeNull();
    expect(within(dialog).getByText("Attach to an invoice")).toBeTruthy();
  });

  it("a stale proof is refused in plain words and the lists are read again", async () => {
    const dialog = await openPicker();
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Attach to an invoice" }),
    );
    fireEvent.change(
      within(dialog).getByLabelText("Invoice number or client name"),
      { target: { value: "INV-SYN" } },
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Search" }));
    await within(dialog).findByText(/INV-SYN-1/);
    post.mockRejectedValueOnce(
      Object.assign(new Error("HTTP 409"), { statusCode: 409 }),
    );
    const reads = get.mock.calls.length;
    fireEvent.click(
      within(dialog).getByRole("button", {
        name: "Attach to invoice INV-SYN-1",
      }),
    );
    expect(
      (await within(dialog).findAllByText(PROOF_CHANGED)).length,
    ).toBeGreaterThan(0);
    expect(get.mock.calls.length).toBeGreaterThan(reads);
    expect(screen.queryByText(PROOF_DONE)).toBeNull();
  });
});

describe("the proofs attached to an opened transfer", () => {
  it("says who sent each and when, read-only", async () => {
    get.mockResolvedValue([
      { id: 1, sender: "Sender A", posted_at: "2026-12-01T02:00:00+00:00" },
    ]);
    render(<TransferProofs txnId={7} />);
    expect(
      await screen.findByText("Proof sent by Sender A on 1 Dec 2026"),
    ).toBeTruthy();
    expect(get).toHaveBeenCalledWith(BASE + "/for-transfer/7");
  });

  it("shows nothing when there is none or the read fails", async () => {
    get.mockRejectedValue(new Error("synthetic"));
    const { container } = render(<TransferProofs txnId={7} />);
    await waitFor(() => expect(get).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });
});
