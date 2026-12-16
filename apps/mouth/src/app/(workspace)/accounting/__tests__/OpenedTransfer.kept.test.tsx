/**
 * A handler rendered for one state of the open transfer does nothing when it is called after
 * the state on screen changed. The panel's side of that rule, proved by enumeration: a scan of
 * the component's source (every handler it declares goes through the check), and seven shapes of
 * the rendered panel in which every onClick and onChange is collected, the visit ends (the
 * state changes, it changes and comes back, the panel leaves the screen, React hides it and
 * shows it again) and each kept handler is called. All names and amounts are invented.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { Suspense, type ReactNode } from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  accountingApi,
  type InboxLight,
} from "@/lib/api/workspace/accounting.api";
import { OpenedTransfer } from "../_components/OpenedTransfer";
import { candidate, inboxItem } from "./fixtures";

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({
    error: vi.fn(),
    success: vi.fn(),
    toast: vi.fn(),
    dismiss: vi.fn(),
  }),
}));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { confirm: vi.fn(), searchInvoices: vi.fn() },
}));

type Props = Parameters<typeof OpenedTransfer>[0];
type Handler = (event: unknown) => void;

/** What the page hands the panel; none of it may be reached by a kept handler. */
const page = () => ({
  onRetry: vi.fn(),
  onChooseAnother: vi.fn(),
  onPick: vi.fn(),
  onConfirmed: vi.fn(),
  onInvoiceChanged: vi.fn(),
  onLink: vi.fn(),
  onSkip: vi.fn(),
  onClassify: vi.fn(),
  exclusive: vi.fn(async (write: () => Promise<unknown>) => write()),
});

const propsOf = (element: Element): Record<string, unknown> => {
  const key = Object.keys(element).find((name) =>
    name.startsWith("__reactProps$"),
  );
  return key
    ? (element as unknown as Record<string, Record<string, unknown>>)[key]
    : {};
};
const handlerOf = (element: Element, name: "onClick" | "onChange") =>
  propsOf(element)[name] as Handler;

/** Every onClick and onChange under `root`, each bound to an event it can read. */
const handlersOf = (root: HTMLElement) =>
  Array.from(root.querySelectorAll("*")).flatMap((element) => {
    const event = {
      detail: 1,
      target: { value: "kept from before", checked: true },
      currentTarget: element,
      preventDefault() {},
      stopPropagation() {},
    };
    return [handlerOf(element, "onClick"), handlerOf(element, "onChange")]
      .filter((handler): handler is Handler => typeof handler === "function")
      .map((handler) => () => handler(event));
  });

/** The light is part of the state and of nothing the panel draws: flipping it changes the state alone. */
const transfer = (light: InboxLight, amount = 500000) =>
  inboxItem({
    txn_id: 1,
    amount_idr: amount,
    company_key: "example",
    payer_name: "CONTOH PEMBAYAR",
    light,
  });
const answer = (
  open: ReturnType<typeof candidate>[],
  recorded: ReturnType<typeof candidate>[] = [],
  amount = 500000,
) => ({
  txn_id: 1,
  transfer_amount_idr: amount,
  candidates: open,
  recorded_candidates: recorded,
});
const base = {
  company: {
    key: "example",
    company_name: "PT Example Receiver",
    bank_name: null,
    account_number: null,
    data_through: null,
    statements: 1,
    to_reconcile: 2,
  },
  rowsCount: 2,
  loading: false,
  failed: false,
  locked: false,
  rowError: null,
} satisfies Partial<Props>;

const short = candidate({ invoice_id: 12, invoice_amount_idr: 1_470_000 });
const other = candidate({
  invoice_id: 13,
  other_company: true,
  issuer_company_name: "PT Example Issuer",
});
const open = candidate({ invoice_id: 11 });
const recorded = candidate({ invoice_id: 14 });
const NOTE = "Note (optional)";
const tile = () => screen.getByRole("radio", { name: "Bank interest or other" });

type Shape = {
  amount?: number;
  props: Pick<Props, "candidates" | "pair" | "nothing" | "pick" | "situation"> &
    Partial<Props>;
  prepare?: () => void | Promise<void>;
};
const form: Shape = {
  props: {
    candidates: answer([]),
    pair: false,
    nothing: true,
    pick: null,
    situation: "nomatch",
  },
  prepare: () => {
    fireEvent.click(tile());
    fireEvent.change(screen.getByLabelText(NOTE), {
      target: { value: "an earlier note" },
    });
  },
};
const approval: Shape = {
  props: {
    candidates: answer([other]),
    pair: true,
    nothing: false,
    pick: { txnId: 1, group: "open", candidate: other },
    situation: "confirm",
  },
  prepare: () => {
    fireEvent.click(screen.getByRole("checkbox"));
  },
};
const shapes: [string, Shape][] = [
  [
    "a suggested invoice with a difference answered and the bank line open",
    {
      amount: 1_000_000,
      props: {
        candidates: answer([short], [], 1_000_000),
        pair: true,
        nothing: false,
        pick: { txnId: 1, group: "open", candidate: short },
        situation: "confirm",
      },
      prepare: () => {
        fireEvent.click(screen.getByRole("radio", { name: /Paid in full/ }));
        fireEvent.click(screen.getByRole("button", { name: "Show bank line" }));
      },
    },
  ],
  ["another company's invoice, approved", approval],
  [
    "the invoice table as it opens, nothing typed",
    {
      props: {
        candidates: answer([open], [recorded]),
        pair: false,
        nothing: false,
        pick: null,
        situation: "choose",
      },
    },
  ],
  [
    "the invoice table with a search typed and answered",
    {
      props: {
        candidates: answer([open], [recorded]),
        pair: false,
        nothing: false,
        pick: null,
        situation: "choose",
      },
      prepare: async () => {
        fireEvent.change(screen.getByRole("searchbox"), {
          target: { value: "contoh" },
        });
        await waitFor(() =>
          expect(accountingApi.searchInvoices).toHaveBeenCalled(),
        );
        await act(async () => {});
      },
    },
  ],
  ["the classification form with a tile and a note", form],
  [
    "a recorded payment to link",
    {
      props: {
        candidates: answer([], [recorded]),
        pair: true,
        nothing: false,
        pick: { txnId: 1, group: "recorded", candidate: recorded },
        situation: "link",
      },
    },
  ],
  [
    "candidates that could not be read",
    {
      props: {
        candidates: null,
        failed: true,
        pair: false,
        nothing: false,
        pick: null,
        situation: "choose",
      },
    },
  ],
];
/** While set, the boundary shows its fallback and React hides the panel, its state kept. */
let blocked: Promise<void> | null = null;
function Gate() {
  if (blocked) throw blocked;
  return null;
}
const hidable = (panel: ReactNode) => (
  <Suspense fallback={<i data-testid="hidden" />}>
    {panel}
    <Gate />
  </Suspense>
);
const mount = (shape: Shape) => {
  const calls = page();
  const panel = (light: InboxLight, epoch = 0) => (
    <OpenedTransfer
      {...base}
      {...shape.props}
      item={transfer(light, shape.amount)}
      epoch={epoch}
      {...calls}
    />
  );
  const view = render(hidable(panel("yellow")));
  const show = (light: InboxLight, epoch = 0) =>
    view.rerender(hidable(panel(light, epoch)));
  return { calls, view, show, restart: () => show("red") };
};
/** The ways a visit ends. Coming back shows the state the handlers were kept from, again. */
const endings: [
  string,
  (mounted: ReturnType<typeof mount>) => void | Promise<void>,
][] = [
  ["the state changed", ({ show }) => show("red")],
  [
    "the state changed and came back",
    ({ show }) => {
      show("red");
      show("yellow");
    },
  ],
  ["the panel left the screen", ({ view }) => view.unmount()],
  [
    "React hid the panel and showed it again",
    async ({ show }) => {
      let release = () => {};
      blocked = new Promise<void>((resolve) => {
        release = resolve;
      });
      show("yellow");
      expect(screen.getByTestId("hidden")).toBeInTheDocument();
      blocked = null;
      await act(async () => {
        release();
      });
      expect(screen.queryByTestId("hidden")).toBeNull();
    },
  ],
  ["the page's refresh epoch moved", ({ show }) => show("yellow", 1)],
];
const quiet = (calls: ReturnType<typeof page>) => {
  Object.values(calls).forEach((spy) => spy.mockClear());
  vi.mocked(accountingApi.confirm).mockClear();
  vi.mocked(accountingApi.searchInvoices).mockClear();
};
const reached = (calls: ReturnType<typeof page>) =>
  Object.values(calls).some((spy) => spy.mock.calls.length > 0) ||
  vi.mocked(accountingApi.confirm).mock.calls.length > 0 ||
  vi.mocked(accountingApi.searchInvoices).mock.calls.length > 0;
/** Past the delay a search waits before it asks the server. */
const pastTheSearchDelay = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 300));
  });

beforeEach(() => {
  blocked = null;
  vi.mocked(accountingApi.confirm).mockReset();
  vi.mocked(accountingApi.searchInvoices).mockReset();
  vi.mocked(accountingApi.searchInvoices).mockResolvedValue({
    results: [candidate({ invoice_id: 21 })],
    more: 0,
  });
});

describe("the panel's source: every handler it declares goes through the state check", () => {
  const source = readFileSync(
    join(
      process.cwd(),
      "src/app/(workspace)/accounting/_components/OpenedTransfer.tsx",
    ),
    "utf8",
  );
  const component = source.slice(
    source.indexOf("export function OpenedTransfer("),
  );
  /** Every JSX attribute on<Name>={...} in the text, with its expression. */
  const handlerAttributes = (text: string) => {
    const found: { name: string; expression: string }[] = [];
    const attribute = /\b(on[A-Z][A-Za-z]*)=\{/g;
    let match: RegExpExecArray | null;
    while ((match = attribute.exec(text))) {
      let depth = 1;
      let end = attribute.lastIndex;
      while (depth > 0 && end < text.length) {
        const char = text[end++];
        if (char === "{") depth += 1;
        else if (char === "}") depth -= 1;
      }
      found.push({
        name: match[1],
        expression: text.slice(attribute.lastIndex, end - 1),
      });
    }
    return found;
  };

  it("each on<Name>={...} of the component asks live(), itself or through submit()", () => {
    expect(component.length).toBeGreaterThan(1000);
    const handlers = handlerAttributes(component);
    expect(handlers.map(({ name }) => name).sort()).toEqual(
      [
        "onAnswer",
        "onChange",
        "onChange",
        "onChange",
        "onChange",
        "onClick",
        "onClick",
        "onClick",
        "onClick",
        "onClick",
        "onClick",
        "onClick",
        "onClick",
        "onSearch",
      ].sort(),
    );
    for (const { name, expression } of handlers)
      expect(
        expression,
        `${name}={${expression.trim().slice(0, 60)}…}`,
      ).toMatch(/\blive\(\)|\bsubmit\(\)/);
  });

  it("submit() and the pick handed to every candidate group ask it too", () => {
    expect(component).toMatch(
      /function submit\(\) \{\s*if \(disabled \|\| !live\(\)\) return;/,
    );
    expect(component).toMatch(
      /const pickNow = \(next: CandidatePick \| null\) => \{\s*if \(live\(\)\) onPick\(next\);\s*\};/,
    );
    expect(component).toMatch(/onPick: pickNow,/);
    // the page's onPick is used by pickNow and by the search box (inside its live() check) only
    expect(component.match(/\bonPick\b/g)).toHaveLength(4);
  });

  it("the scan itself sees a handler that skips the check", () => {
    const [bare] = handlerAttributes("<button onClick={() => setShowBank(!showBank)} />");
    expect(bare.name).toBe("onClick");
    expect(bare.expression).not.toMatch(/\blive\(\)|\bsubmit\(\)/);
  });
});

describe("a handler kept from an earlier visit of the open transfer", () => {
  it.each(
    endings.flatMap(([ending, end]) =>
      shapes.map(([name, shape]) => [ending, name, end, shape] as const),
    ),
  )("does nothing once %s: %s", async (_ending, _name, end, shape) => {
    const mounted = mount(shape);
    const { calls, view } = mounted;
    await shape.prepare?.();
    const kept = handlersOf(view.container);
    expect(kept.length).toBeGreaterThan(1);
    quiet(calls);

    await end(mounted);
    const started = view.container.innerHTML;
    for (const call of kept) await act(async () => call());
    await pastTheSearchDelay();

    expect(view.container.innerHTML).toBe(started);
    expect(reached(calls)).toBe(false);
  });

  it.each(shapes)("control, same handlers in their own state do act: %s", async (_, shape) => {
    const { calls, view } = mount(shape);
    await shape.prepare?.();
    const mine = handlersOf(view.container);
    quiet(calls);
    const before = view.container.innerHTML;
    for (const call of mine) await act(async () => call());
    await pastTheSearchDelay();
    expect(view.container.innerHTML !== before || reached(calls)).toBe(true);
  });

  it("after React hid the panel and showed it again, the controls on screen act", async () => {
    const mounted = mount(shapes[0][1]);
    const hideAndShow = endings[3][1];
    await hideAndShow(mounted);
    quiet(mounted.calls);
    fireEvent.click(screen.getByRole("button", { name: "Not sure, skip" }));
    expect(mounted.calls.onSkip).toHaveBeenCalledTimes(1);
    fireEvent.click(
      screen.getByRole("button", { name: "Choose a different invoice" }),
    );
    expect(mounted.calls.onChooseAnother).toHaveBeenCalledTimes(1);
  });

  it("a Back to the invoices kept from before does not close the form she opened again", () => {
    const { restart } = mount({
      props: {
        candidates: answer([open]),
        pair: true,
        nothing: false,
        pick: { txnId: 1, group: "open", candidate: open },
        situation: "confirm",
      },
    });
    const notClient = () =>
      screen.getByRole("button", { name: "Not a client payment" });
    fireEvent.click(notClient());
    const keptBack = handlerOf(
      screen.getByRole("button", { name: "Back to the invoices" }),
      "onClick",
    );

    restart();
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    fireEvent.click(notClient());
    fireEvent.click(tile());
    act(() => keptBack({ detail: 1 }));
    expect(screen.getByTestId("cc-ignore-form")).toBeInTheDocument();
    expect(tile()).toBeChecked();

    fireEvent.click(screen.getByRole("button", { name: "Back to the invoices" }));
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
  });

  it("the approval of another company's invoice does not outlive the state it was given in", async () => {
    const { restart } = mount(approval);
    await approval.prepare?.();
    expect(screen.getByRole("checkbox")).toBeChecked();
    expect(screen.getByRole("button", { name: /^Confirm payment/ })).toBeEnabled();
    // the same invoice stays picked: only the state changes
    restart();
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    expect(screen.getByRole("button", { name: "Choose one above" })).toBeDisabled();
  });

  it("a classification kept from before is not what Save sends: nothing until a new choice", async () => {
    const { calls, restart } = mount(form);
    await form.prepare?.();
    const keptTile = handlerOf(tile(), "onChange");
    const keptNote = handlerOf(screen.getByLabelText(NOTE), "onChange");

    restart();
    act(() => keptNote({ target: { value: "an earlier note, again" } }));
    act(() => keptTile({}));
    expect(tile()).not.toBeChecked();
    expect(screen.queryByLabelText(NOTE)).toBeNull();
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    act(() => handlerOf(save, "onClick")({ detail: 1 }));
    expect(calls.onClassify).not.toHaveBeenCalled();

    fireEvent.click(tile());
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(calls.onClassify).toHaveBeenCalledTimes(1);
    expect(calls.onClassify.mock.calls[0][0]).toBe("Bank interest or other");
  });
});
