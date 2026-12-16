/**
 * Show more pages only the proofs that are not already pinned on screen: pinned rows are visible
 * outside the page counter, the counter indexes the unpinned rows only. Data is invented.
 */

import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import {
  PaymentProofs,
  selectVisible,
  type ProofRow,
} from "../_components/PaymentProofs";
import { api } from "@/lib/api";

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

const row = (id: number, over: Partial<ProofRow> = {}): ProofRow => ({
  id,
  group: "Tax payments group",
  sender: "Sender A",
  posted_at: "2026-12-01T02:00:00+00:00",
  caption: [{ text: "synthetic caption " + id, with_file: true, seconds: 3 }],
  has_file: false,
  file_type: "image",
  version: 1,
  link: null,
  ...over,
});
const LINK = {
  invoice: { number: "INV-SYN-1", client: "Client A" },
  transfer: null,
};
const ids = (rows: ProofRow[]) => rows.map((r) => r.id);
const range = (from: number, to: number) =>
  Array.from({ length: to - from + 1 }, (_, i) => from + i);

beforeEach(() => {
  get.mockReset();
  vi.mocked(api.post).mockReset();
});

describe("selectVisible: the pinned set P and the unpinned rows U", () => {
  const rows = range(1, 30).map((id) => row(id));

  it("shows the first k unpinned rows and counts what is left", () => {
    const s = selectVisible(rows, new Set(), 5);
    expect(ids(s.visible)).toEqual([1, 2, 3, 4, 5]);
    expect(s.left).toBe(25);
    expect(s.nextFocusId).toBe(6);
  });

  it("shows pinned rows on top of the first k unpinned, outside the counter", () => {
    const s = selectVisible(rows, new Set([20, 21, 22]), 5);
    expect(ids(s.visible)).toEqual([1, 2, 3, 4, 5, 20, 21, 22]);
    expect(s.left).toBe(22);
  });

  it("keeps server order when a pinned row sits among the unpinned ones", () => {
    const s = selectVisible(rows, new Set([3, 9]), 5);
    expect(ids(s.visible)).toEqual([1, 2, 3, 4, 5, 6, 9]);
    expect(s.left).toBe(23);
  });

  it("focuses the first unpinned row beyond k, never a pinned one", () => {
    expect(selectVisible(rows, new Set([6, 7]), 5).nextFocusId).toBe(8);
    expect(selectVisible(rows, new Set(), 30).nextFocusId).toBeNull();
    expect(selectVisible(rows, new Set(), 100).left).toBe(0);
  });

  it("ignores a pinned id that is not in the rows", () => {
    const s = selectVisible(rows, new Set([999, 1000]), 5);
    expect(ids(s.visible)).toEqual([1, 2, 3, 4, 5]);
    expect(s.left).toBe(25);
  });

  it("holds the invariants over many (rows, P, k) combinations", () => {
    let seed = 20261214;
    const rnd = (n: number) => {
      seed = (seed * 1103515245 + 12345) % 2147483648;
      return seed % n;
    };
    let combos = 0;
    for (let t = 0; t < 400; t++) {
      const n = rnd(60);
      const all = range(1, n).map((id) => row(id));
      const pinned = new Set<number>();
      const pins = rnd(n + 3);
      for (let i = 0; i < pins; i++) pinned.add(rnd(n + 10) + 1); // some are phantoms
      const k = 5 + 20 * rnd(4);
      const unpinned = all.filter((r) => !pinned.has(r.id));
      const pinnedIn = all.filter((r) => pinned.has(r.id));
      const a = selectVisible(all, pinned, k);
      // 1. |Visible| = |P in rows| + min(k, |U|)
      expect(a.visible.length).toBe(
        pinnedIn.length + Math.min(k, unpinned.length),
      );
      expect(a.left).toBe(unpinned.length - Math.min(k, unpinned.length));
      // 3. no id twice, server order
      expect(new Set(ids(a.visible)).size).toBe(a.visible.length);
      expect(ids(a.visible)).toEqual(
        ids(all).filter((id) => ids(a.visible).includes(id)),
      );
      // every pinned row in the rows is visible
      for (const r of pinnedIn) expect(ids(a.visible)).toContain(r.id);
      // 2. one Show more reveals exactly min(20, left), left drops by the same
      const b = selectVisible(all, pinned, k + 20);
      const step = Math.min(20, a.left);
      expect(b.visible.length - a.visible.length).toBe(step);
      expect(a.left - b.left).toBe(step);
      // the focus target is the first newly revealed row
      if (step > 0) {
        expect(a.nextFocusId).toBe(unpinned[k].id);
        expect(ids(a.visible)).not.toContain(a.nextFocusId);
        expect(ids(b.visible)).toContain(a.nextFocusId);
      } else {
        expect(a.nextFocusId).toBeNull();
      }
      combos++;
    }
    expect(combos).toBe(400);
  });
});

describe("Show more in the panels", () => {
  const stubFiles = () =>
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        status: 200,
        blob: async () => new Blob(["synthetic"]),
      })),
    );
  const cards = () =>
    screen
      .getAllByTestId("payment-proof")
      .map((el) => Number(el.getAttribute("data-proof-id")));

  it("reveals the older proof after twenty proofs were attached without expanding", async () => {
    stubFiles();
    const newer = range(1, 5).map((id) => row(id, { link: LINK }));
    const older = row(6, { link: LINK });
    const mid: ProofRow[] = [];
    let toLink = range(101, 120).map((id) => row(id));
    const linked = () => [...newer, ...mid, older];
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
      return path.endsWith("linked") ? linked() : toLink;
    });
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      const id = Number(/payment-proofs\/(\d+)\/link/.exec(path)?.[1]);
      const moved = toLink.find((r) => r.id === id);
      if (moved) {
        mid.push({ ...moved, version: 2, link: LINK });
        toLink = toLink.filter((r) => r.id !== id);
      }
      return {};
    });
    render(<PaymentProofs />);
    fireEvent.click(await screen.findByText("Attached"));
    await waitFor(() => expect(cards()).toContain(5));
    for (let i = 0; i < 20; i++) {
      const before = toLink.length;
      fireEvent.click(
        (await screen.findAllByRole("button", { name: "Attach to…" }))[0],
      );
      const dialog = await screen.findByRole("dialog");
      fireEvent.click(
        within(dialog).getByRole("button", { name: "Attach to an invoice" }),
      );
      fireEvent.change(
        within(dialog).getByLabelText("Invoice number or client name"),
        { target: { value: "INV-SYN" } },
      );
      fireEvent.click(within(dialog).getByRole("button", { name: "Search" }));
      await within(dialog).findByText(/INV-SYN-1 · Client A/);
      fireEvent.click(
        within(dialog).getByRole("button", {
          name: "Attach to invoice INV-SYN-1",
        }),
      );
      await waitFor(() => expect(toLink.length).toBe(before - 1));
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    }
    // Attached: 5 newer + 20 pinned shown, the older proof is the one left.
    const attached = screen
      .getByText("Attached")
      .closest("details") as HTMLElement;
    const inAttached = () =>
      within(attached)
        .getAllByTestId("payment-proof")
        .map((el) => Number(el.getAttribute("data-proof-id")));
    await waitFor(() => expect(inAttached()).toHaveLength(25));
    expect(
      within(attached).getByRole("button", { name: "Show more (1 left)" }),
    ).toBeTruthy();
    expect(inAttached()).not.toContain(6);
    // 3. server order, no id twice
    expect(inAttached()).toEqual([...range(1, 5), ...range(101, 120)]);
    // Press Show more once: the older proof appears, has focus, the button is gone.
    const button = within(attached).getByRole("button", {
      name: "Show more (1 left)",
    });
    button.focus();
    fireEvent.click(button);
    await waitFor(() => expect(inAttached()).toHaveLength(26));
    expect(inAttached()).toEqual([...range(1, 5), ...range(101, 120), 6]);
    expect(document.activeElement?.getAttribute("data-proof-id")).toBe("6");
    expect(
      within(attached).queryByRole("button", { name: /Show more/ }),
    ).toBeNull();
  }, 60000);

  it("pages the other posts as a plain pager: 5, 25, 27, focus on the first revealed card", async () => {
    stubFiles();
    const other = range(1, 27).map((id) => row(id));
    get.mockImplementation(async (path: string) =>
      path.endsWith("other") ? other : [],
    );
    render(<PaymentProofs />);
    fireEvent.click(
      await screen.findByText(/Other posts in the payment groups/),
    );
    await waitFor(() => expect(cards()).toHaveLength(5));
    const first = screen.getByRole("button", { name: "Show more (22 left)" });
    first.focus();
    fireEvent.click(first);
    await waitFor(() => expect(cards()).toHaveLength(25));
    expect(document.activeElement?.getAttribute("data-proof-id")).toBe("6");
    const last = screen.getByRole("button", { name: "Show more (2 left)" });
    last.focus();
    fireEvent.click(last);
    await waitFor(() => expect(cards()).toHaveLength(27));
    expect(document.activeElement?.getAttribute("data-proof-id")).toBe("26");
    expect(screen.queryByRole("button", { name: /Show more/ })).toBeNull();
    expect(cards()).toEqual(range(1, 27));
  });

  it("moves the focus also when Show more is pressed at the moment the first cards appear", async () => {
    stubFiles();
    const other = range(1, 27).map((id) => row(id));
    get.mockImplementation(async (path: string) =>
      path.endsWith("other") ? other : [],
    );
    render(<PaymentProofs />);
    const summary = await screen.findByText(
      /Other posts in the payment groups/,
    );
    let pressed = false;
    const firstCards = new MutationObserver(() => {
      if (pressed || screen.queryAllByTestId("payment-proof").length !== 5)
        return;
      pressed = true;
      const button = screen.getByRole("button", {
        name: "Show more (22 left)",
      });
      button.focus();
      fireEvent.click(button);
    });
    firstCards.observe(document.body, { childList: true, subtree: true });
    fireEvent.click(summary);
    await waitFor(() => expect(cards()).toHaveLength(25));
    firstCards.disconnect();
    expect(pressed).toBe(true);
    expect(document.activeElement?.getAttribute("data-proof-id")).toBe("6");
  });
});
