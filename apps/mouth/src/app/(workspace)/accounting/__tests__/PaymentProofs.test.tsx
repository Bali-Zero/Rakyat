/**
 * The payment proofs on the accounting page: every proof not attached is listed and opens through her
 * own session, with no storage address in the page. Data is invented.
 */

import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { PaymentProofs, type ProofRow } from "../_components/PaymentProofs";

const get = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({
  api: {
    get,
    getBaseUrl: () => "https://api.example.invalid",
    getToken: () => "synthetic-token",
    getCsrfToken: () => "synthetic-csrf",
  },
}));
vi.mock("@/lib/logger");

const row = (id: number, over: Partial<ProofRow> = {}): ProofRow => ({
  id,
  group: "Tax payments group",
  sender: "Sender A",
  posted_at: "2026-12-01T02:00:00+00:00",
  caption: [{ text: "synthetic caption " + id, with_file: true, seconds: 3 }],
  version: 0,
  has_file: true,
  file_type: "image",
  link: null,
  ...over,
});

const fetchMock = vi.fn();
// jsdom's Blob cannot be a Response body, so the answer is a minimal stand-in.
const answer = (ok = true) => ({ ok, status: ok ? 200 : 404, blob: async () => new Blob(["synthetic"]) });
beforeEach(() => {
  get.mockReset();
  fetchMock.mockReset();
  fetchMock.mockImplementation(async () => answer());
  vi.stubGlobal("fetch", fetchMock);
  URL.createObjectURL = vi.fn(() => "blob:synthetic-1");
  URL.revokeObjectURL = vi.fn();
});

const lists = (to: ProofRow[], linked: ProofRow[] = []) =>
  get.mockImplementation(async (path: string) => (path.endsWith("linked") ? linked : to));

describe("PaymentProofs", () => {
  it("counts the proofs to attach and shows each as it arrived", async () => {
    lists([
      row(2, { caption: [
        { text: "synthetic caption 2", with_file: true, seconds: 3 },
        { text: "synthetic second message", with_file: false, seconds: 40 },
      ] }),
      row(1, { group: "BNI payments group", sender: null }),
    ]);
    render(<PaymentProofs />);
    expect(await screen.findByRole("heading", { name: "Proofs to attach (2)" })).toBeTruthy();
    const cards = screen.getAllByTestId("payment-proof");
    expect(cards).toHaveLength(2);
    expect(within(cards[0]).getByText("Sender A")).toBeTruthy();
    expect(within(cards[0]).getByText(/Tax payments group · 1 Dec 2026, 10:00/)).toBeTruthy();
    expect(within(cards[0]).getByText("synthetic caption 2")).toBeTruthy();
    expect(within(cards[0]).getByText("Other messages from the same person within 3 minutes")).toBeTruthy();
    expect(within(cards[0]).getByText("synthetic second message")).toBeTruthy();
    expect(within(cards[1]).getByText("Sender not shown")).toBeTruthy();
    expect(within(cards[1]).getByText(/BNI payments group/)).toBeTruthy();
    expect(get).toHaveBeenCalledWith("/api/crm/accounting/payment-proofs?state=to_link");
  });

  it("says so when nothing waits", async () => {
    lists([]);
    render(<PaymentProofs />);
    expect(await screen.findByText("No payment proofs are waiting.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Proofs to attach (0)" })).toBeTruthy();
  });

  it("shows the image from an object URL fetched with her session, never a store address", async () => {
    lists([row(1)]);
    const { container } = render(<PaymentProofs />);
    const img = (await screen.findByAltText("Payment proof from Sender A")) as HTMLImageElement;
    expect(img.src).toBe("blob:synthetic-1");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("https://api.example.invalid/api/crm/accounting/payment-proofs/1/file");
    expect(init.credentials).toBe("include");
    expect(init.headers.Authorization).toBe("Bearer synthetic-token");
    expect(container.innerHTML).not.toMatch(/drive\.google|googleusercontent|drive_file/i);
    fireEvent.click(screen.getByLabelText("Enlarge the proof from Sender A"));
    expect(screen.getByRole("dialog", { name: "Payment proof from Sender A" })).toBeTruthy();
  });

  it("keeps a proof whose file is not stored yet, with its words", async () => {
    lists([row(1, { has_file: false })]);
    render(<PaymentProofs />);
    expect(await screen.findByText("File not available yet")).toBeTruthy();
    expect(screen.getAllByTestId("payment-proof")).toHaveLength(1);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("keeps a proof whose file the route refuses", async () => {
    fetchMock.mockResolvedValue(answer(false));
    lists([row(1)]);
    render(<PaymentProofs />);
    expect(await screen.findByText("File not available yet")).toBeTruthy();
    expect(screen.getAllByTestId("payment-proof")).toHaveLength(1);
  });

  it("opens a PDF in the viewer with a link to its own tab", async () => {
    lists([row(1, { file_type: "pdf" })]);
    render(<PaymentProofs />);
    fireEvent.click(await screen.findByLabelText("Open the PDF from Sender A"));
    const link = (await screen.findByText("Open the PDF in a new tab")).closest("a") as HTMLAnchorElement;
    expect(link.href).toBe("blob:synthetic-1");
    expect(link.rel).toContain("noopener");
  });

  it("lists more on request and loses none", async () => {
    lists(Array.from({ length: 7 }, (_, i) => row(i + 1, { has_file: false })));
    render(<PaymentProofs />);
    await screen.findByRole("heading", { name: "Proofs to attach (7)" });
    expect(screen.getAllByTestId("payment-proof")).toHaveLength(5);
    fireEvent.click(screen.getByRole("button", { name: "Show more (2 left)" }));
    expect(screen.getAllByTestId("payment-proof")).toHaveLength(7);
  });

  it("says when the list could not be loaded and tries again", async () => {
    get.mockRejectedValueOnce(new Error("synthetic")).mockResolvedValue([row(1, { has_file: false })]);
    render(<PaymentProofs />);
    expect(await screen.findByText(/The payment proofs could not be loaded\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Proofs to attach (1)" })).toBeTruthy();
  });

  it("opens Attached only when asked, with the evidence in words", async () => {
    lists([], [row(3, { has_file: false, link: {
      invoice: { number: "INV-SYN-1", client: "Client A" },
      transfer: { day: "2026-12-01", amount_idr: 1000000, account: "Another account" },
    } })]);
    const { container } = render(<PaymentProofs />);
    await screen.findByText("No payment proofs are waiting.");
    expect(get).toHaveBeenCalledTimes(1);
    const details = container.querySelector("details") as HTMLDetailsElement;
    details.open = true;
    fireEvent(details, new Event("toggle"));
    await waitFor(() => expect(screen.getByText(/Attached to invoice INV-SYN-1 \(Client A\)/)).toBeTruthy());
    expect(get).toHaveBeenCalledWith("/api/crm/accounting/payment-proofs?state=linked");
  });

  it("uses no jargon, no ids and no payment words for a proof", async () => {
    lists([row(41), row(42, { has_file: false })]);
    const { container } = render(<PaymentProofs />);
    await screen.findByRole("heading", { name: "Proofs to attach (2)" });
    const text = container.textContent ?? "";
    expect(text).not.toMatch(/link payment|\bpaid\b|amount|suggest|action|\b4[12]\b|#/i);
    expect(screen.queryByRole("button", { name: /confirm|link/i })).toBeNull();
  });
});
