/**
 * The proofs panels fetch and release proof files safely: an answer that arrives after the viewer
 * is gone is released, the long lists fetch five files at first, and the picker keeps the newest
 * search when two answers arrive out of order. Data is invented.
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
import { api } from "@/lib/api";
import { PROOF_DONE } from "../_components/accountingMessages";

const get = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({
  api: {
    get,
    post: vi.fn(),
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
  has_file: true,
  file_type: "image",
  version: 1,
  link: null,
  ...over,
});
const LINK = {
  invoice: { number: "INV-SYN-1", client: "Client A" },
  transfer: null,
};

let created: number;
beforeEach(() => {
  get.mockReset();
  created = 0;
  URL.createObjectURL = vi.fn(() => `blob:synthetic-${++created}`);
  URL.revokeObjectURL = vi.fn();
});

describe("proof files", () => {
  it("releases a file that arrives after the proof was closed", async () => {
    let answer: (v: unknown) => void = () => {};
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise((resolve) => (answer = resolve))),
    );
    get.mockResolvedValue([row(1)]);
    const view = render(<PaymentProofs />);
    await screen.findByTestId("payment-proof");
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    view.unmount();
    answer({
      ok: true,
      status: 200,
      blob: async () => new Blob(["synthetic"]),
    });
    await waitFor(() => expect(URL.createObjectURL).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:synthetic-1"),
    );
  });

  it("fetches five files of a long Attached list, the rest after Show more", async () => {
    const rows = [1, 2, 3, 4, 5, 6, 7].map((id) => row(id, { link: LINK }));
    get.mockImplementation(async (path: string) =>
      path.endsWith("linked") ? rows : [],
    );
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        status: 200,
        blob: async () => new Blob(["synthetic"]),
      })),
    );
    render(<PaymentProofs />);
    fireEvent.click(await screen.findByText("Attached"));
    await waitFor(() =>
      expect(screen.getAllByTestId("payment-proof")).toHaveLength(5),
    );
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(5));
    expect(
      screen.getByRole("button", { name: "Show more (2 left)" }),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show more (2 left)" }));
    await waitFor(() =>
      expect(screen.getAllByTestId("payment-proof")).toHaveLength(7),
    );
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(7));
    expect(screen.queryByRole("button", { name: /Show more/ })).toBeNull();
  });
});

describe("long lists keep the user's place", () => {
  const stubFiles = () =>
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        status: 200,
        blob: async () => new Blob(["synthetic"]),
      })),
    );

  it("keeps an older proof visible, with its Undo, right after it is attached", async () => {
    stubFiles();
    const newer = [1, 2, 3, 4, 5, 6].map((id) => row(id, { link: LINK }));
    let toLink = [row(100, { has_file: false })];
    let linked = newer;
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
      return path.endsWith("linked") ? linked : toLink;
    });
    vi.mocked(api.post).mockResolvedValue({});
    render(<PaymentProofs />);
    fireEvent.click(await screen.findByRole("button", { name: "Attach to…" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Attach to an invoice" }),
    );
    fireEvent.change(
      within(dialog).getByLabelText("Invoice number or client name"),
      { target: { value: "INV-SYN" } },
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Search" }));
    await within(dialog).findByText(/INV-SYN-1 · Client A/);
    linked = [...newer, row(100, { has_file: false, version: 2, link: LINK })];
    toLink = [];
    fireEvent.click(
      within(dialog).getByRole("button", {
        name: "Attach to invoice INV-SYN-1",
      }),
    );
    expect(await screen.findByText(PROOF_DONE)).toBeTruthy();
    // The notice can come before the Attached list it opened: wait for the card, as a user does.
    const mine = (await screen.findByText("synthetic caption 100")).closest(
      '[data-testid="payment-proof"]',
    );
    expect(mine).toBeTruthy();
    expect(
      within(mine as HTMLElement).getByRole("button", { name: "Undo" }),
    ).toBeTruthy();
  });

  it("moves focus to the first card Show more reveals, also when the button goes away", async () => {
    stubFiles();
    const rows = Array.from({ length: 27 }, (_, i) =>
      row(i + 1, { link: LINK }),
    );
    get.mockImplementation(async (path: string) =>
      path.endsWith("linked") ? rows : [],
    );
    render(<PaymentProofs />);
    fireEvent.click(await screen.findByText("Attached"));
    await waitFor(() =>
      expect(screen.getAllByTestId("payment-proof")).toHaveLength(5),
    );
    const first = screen.getByRole("button", { name: "Show more (22 left)" });
    first.focus();
    fireEvent.click(first);
    await waitFor(() =>
      expect(screen.getAllByTestId("payment-proof")).toHaveLength(25),
    );
    expect(document.activeElement?.getAttribute("data-proof-id")).toBe("6");
    const last = screen.getByRole("button", { name: "Show more (2 left)" });
    last.focus();
    fireEvent.click(last);
    await waitFor(() =>
      expect(screen.getAllByTestId("payment-proof")).toHaveLength(27),
    );
    expect(screen.queryByRole("button", { name: /Show more/ })).toBeNull();
    expect(document.activeElement?.getAttribute("data-proof-id")).toBe("26");
  });
});

describe("the attach picker search", () => {
  it("keeps the newest search when the older answer arrives last", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: false,
        status: 404,
        blob: async () => new Blob(["x"]),
      })),
    );
    const waiting: Record<string, (v: unknown) => void> = {};
    get.mockImplementation((path: string) => {
      if (path.includes("/invoices?"))
        return new Promise((resolve) => {
          waiting[path] = resolve;
        });
      return Promise.resolve(
        path.endsWith("linked") ? [] : [row(1, { has_file: false })],
      );
    });
    render(<PaymentProofs />);
    fireEvent.click(await screen.findByRole("button", { name: "Attach to…" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Attach to an invoice" }),
    );
    const field = within(dialog).getByLabelText(
      "Invoice number or client name",
    );
    const search = within(dialog).getByRole("button", { name: "Search" });
    const invoice = (id: number, number: string) => ({
      id,
      number,
      client: "Client A",
      amount_idr: 1000000,
      paid: true,
      day: "2026-12-01",
    });
    fireEvent.change(field, { target: { value: "OLD" } });
    fireEvent.click(search);
    fireEvent.change(field, { target: { value: "NEW" } });
    fireEvent.click(search);
    await waitFor(() => expect(Object.keys(waiting)).toHaveLength(2));
    waiting[BASE + "/invoices?q=NEW"]([invoice(2, "INV-NEW-1")]);
    expect(await within(dialog).findByText(/INV-NEW-1/)).toBeTruthy();
    waiting[BASE + "/invoices?q=OLD"]([invoice(1, "INV-OLD-1")]);
    await new Promise((r) => setTimeout(r, 20));
    expect(within(dialog).queryByText(/INV-OLD-1/)).toBeNull();
    expect(within(dialog).getByText(/INV-NEW-1/)).toBeTruthy();
  });
});
