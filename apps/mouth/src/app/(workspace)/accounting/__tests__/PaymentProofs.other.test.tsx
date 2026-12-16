/**
 * The other posts of the payment groups: a collapsed, read-only section below the proofs. Data is invented.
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

beforeEach(() => {
  get.mockReset();
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, blob: async () => new Blob(["synthetic"]) })));
  URL.createObjectURL = vi.fn(() => "blob:synthetic-1");
  URL.revokeObjectURL = vi.fn();
  get.mockImplementation(async (path: string) => (path.endsWith("other") ? [row(7), row(8, { group: "BNI payments group" })] : []));
});

describe("PaymentProofs other posts", () => {
  it("asks for nothing until opened, and the proofs count is untouched", async () => {
    render(<PaymentProofs />);
    expect(await screen.findByRole("heading", { name: "Proofs to attach (0)" })).toBeTruthy();
    expect(get).not.toHaveBeenCalledWith("/api/crm/accounting/payment-proofs?state=other");
    expect(screen.getByText("Other posts in the payment groups")).toBeTruthy();
  });

  it("lists the other posts once opened, with no attach and no undo", async () => {
    render(<PaymentProofs />);
    await screen.findByRole("heading", { name: "Proofs to attach (0)" });
    fireEvent.click(screen.getByText("Other posts in the payment groups"));
    expect(await screen.findByText("Other posts in the payment groups (2)")).toBeTruthy();
    expect(get).toHaveBeenCalledWith("/api/crm/accounting/payment-proofs?state=other");
    const cards = screen.getAllByTestId("payment-proof");
    expect(cards).toHaveLength(2);
    expect(within(cards[0]).getByText("synthetic caption 7")).toBeTruthy();
    expect(within(cards[1]).getByText(/BNI payments group/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Attach to/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Undo/ })).toBeNull();
  });

  it("opens one in the viewer through the same file route, without an attach picker", async () => {
    render(<PaymentProofs />);
    fireEvent.click(await screen.findByText("Other posts in the payment groups"));
    fireEvent.click((await screen.findAllByRole("button", { name: /Enlarge the proof from Sender A/ }))[0]);
    await waitFor(() => expect(screen.getByRole("dialog")).toBeTruthy());
    expect((fetch as unknown as ReturnType<typeof vi.fn>).mock.calls.some((c) => String(c[0]).endsWith("/payment-proofs/7/file"))).toBe(true);
    expect(screen.queryByRole("button", { name: /Attach/ })).toBeNull();
  });
});
