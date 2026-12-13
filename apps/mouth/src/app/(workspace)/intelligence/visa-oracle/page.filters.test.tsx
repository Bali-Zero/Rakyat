/**
 * Visa Oracle list: bulk actions act only on the rows on screen, scraper rows
 * count as new, and a filter with no match keeps its controls. Invented rows only.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createContext, useContext, type ReactNode } from "react";

import VisaOraclePage from "./page";
import { intelligenceApi, type StagingItem } from "@/lib/api/intelligence.api";

const h = vi.hoisted(() => ({
  success: vi.fn(),
  error: vi.fn(),
  confirm: vi.fn(),
}));

vi.mock("@/lib/api/intelligence.api");
vi.mock("@/lib/logger");
vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ success: h.success, error: h.error }),
}));
vi.mock("sonner", () => ({
  toast: Object.assign(h.confirm, { dismiss: vi.fn() }),
}));

// Radix Select does not open in jsdom: every option is a plain button.
vi.mock("@/components/ui/select", () => {
  const Ctx = createContext<(v: string) => void>(() => {});
  return {
    Select: ({
      onValueChange,
      children,
    }: {
      onValueChange: (v: string) => void;
      children: ReactNode;
    }) => <Ctx.Provider value={onValueChange}>{children}</Ctx.Provider>,
    SelectTrigger: () => null,
    SelectValue: () => null,
    SelectContent: ({ children }: { children: ReactNode }) => <>{children}</>,
    SelectItem: ({
      value,
      children,
    }: {
      value: string;
      children: ReactNode;
    }) => {
      const set = useContext(Ctx);
      return (
        <button type="button" onClick={() => set(value)}>
          {children}
        </button>
      );
    },
  };
});

function row(id: string, title: string, over: Partial<StagingItem> = {}) {
  return {
    id,
    type: "visa",
    title,
    status: "pending",
    detected_at: "2025-01-02T11:00:00Z",
    source: "https://example.test/rule",
    detection_type: "NEW",
    ...over,
  } as StagingItem;
}

const THREE = [
  row("v-a", "Alpha notice"),
  row("v-b", "Beta notice"),
  row("v-c", "Gamma update"),
];

async function open(items: StagingItem[]) {
  vi.mocked(intelligenceApi.getPendingItems).mockResolvedValue({
    items,
    count: items.length,
  });
  render(<VisaOraclePage />);
  await waitFor(() =>
    expect(
      screen.queryByText("Scanning Intelligence Feed..."),
    ).not.toBeInTheDocument(),
  );
}

async function pick(...titles: string[]) {
  for (const t of titles) {
    await userEvent.click(screen.getByRole("button", { name: `Select ${t}` }));
  }
}

const search = (text: string) =>
  userEvent.type(screen.getByLabelText("Search visa oracle"), text);

/** The action of the most recent confirm toast. */
const lastConfirm = () => h.confirm.mock.calls[h.confirm.mock.calls.length - 1];
const confirmAction = () => {
  const call = lastConfirm();
  return call![1].action as { onClick: () => void };
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(intelligenceApi.approveItem).mockResolvedValue({
    success: true,
    message: "ok",
    id: "x",
  });
  vi.mocked(intelligenceApi.rejectItem).mockResolvedValue({
    success: true,
    message: "ok",
    id: "x",
  } as never);
});

describe("Visa Oracle bulk actions", () => {
  it("approves only the visible selected rows and says what is hidden", async () => {
    await open(THREE);
    await pick("Alpha notice", "Beta notice", "Gamma update");
    await search("Gamma");

    expect(screen.getByText("1 selected")).toBeInTheDocument();
    expect(
      screen.getByText(/2 more selected but hidden by the filter/i),
    ).toBeInTheDocument();

    await userEvent.click(
      screen.getByRole("button", { name: /Approve \(1\)/ }),
    );
    expect(lastConfirm()![0]).toMatch(/Approve 1 item/);
    await act(async () => confirmAction().onClick());

    expect(intelligenceApi.approveItem).toHaveBeenCalledTimes(1);
    expect(intelligenceApi.approveItem).toHaveBeenCalledWith("visa", "v-c");
  });

  it("rejects only the visible selected rows", async () => {
    await open(THREE);
    await pick("Alpha notice", "Beta notice", "Gamma update");
    await search("Gamma");

    await userEvent.click(screen.getByRole("button", { name: /Reject \(1\)/ }));
    expect(lastConfirm()![0]).toMatch(/Reject 1 item/);
    await act(async () => confirmAction().onClick());

    expect(intelligenceApi.rejectItem).toHaveBeenCalledTimes(1);
    expect(intelligenceApi.rejectItem).toHaveBeenCalledWith("visa", "v-c");
  });

  it("acts on the ids confirmed even if the filter changes while the confirm is open", async () => {
    await open(THREE);
    await pick("Alpha notice", "Beta notice", "Gamma update");
    await userEvent.click(
      screen.getByRole("button", { name: /Approve \(3\)/ }),
    );
    const action = confirmAction();

    await search("Gamma");
    await pick("Gamma update"); // also untick the one row still on screen
    await act(async () => action.onClick());

    expect(intelligenceApi.approveItem).toHaveBeenCalledTimes(3);
    const ids = vi
      .mocked(intelligenceApi.approveItem)
      .mock.calls.map((c) => c[1])
      .sort();
    expect(ids).toEqual(["v-a", "v-b", "v-c"]);
  });

  it("reports an error, not a success, when every approve fails, and keeps those rows selected", async () => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(new Error("boom"));
    await open(THREE);
    await pick("Alpha notice", "Beta notice");
    await userEvent.click(
      screen.getByRole("button", { name: /Approve \(2\)/ }),
    );
    await act(async () => confirmAction().onClick());

    expect(h.success).not.toHaveBeenCalled();
    expect(h.error).toHaveBeenCalledWith(
      "Bulk approval failed",
      "0 approved, 2 failed.",
    );
    expect(screen.getByText("2 selected")).toBeInTheDocument();
  });

  it("select-all works on the visible rows only", async () => {
    await open(THREE);
    await pick("Alpha notice");
    await search("Gamma");
    await userEvent.click(screen.getByRole("button", { name: /Select All/ }));
    expect(screen.getByText("1 selected")).toBeInTheDocument();
    expect(
      screen.getByText(/1 more selected but hidden by the filter/i),
    ).toBeInTheDocument();

    await userEvent.clear(screen.getByLabelText("Search visa oracle"));
    // Alpha (picked before) and Gamma are selected, Beta is not.
    expect(screen.getByText("2 selected")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Select All/ }));
    expect(screen.getByText("3 selected")).toBeInTheDocument();
  });
});

describe("Visa Oracle detection kinds and empty filters", () => {
  const scraped = [
    row("v-a", "Alpha notice", { detection_type: "scraper_auto" }),
    row("v-b", "Beta notice", { detection_type: "scraper_auto" }),
  ];

  it("counts scraper rows as new and keeps the controls when no row matches", async () => {
    await open(scraped);
    expect(screen.getByText("2 new · 0 updated")).toBeInTheDocument();
    expect(screen.queryByText(/UPDATED POLICY/)).not.toBeInTheDocument();
    expect(screen.getAllByText(/NEW REGULATION/)).toHaveLength(2);

    await userEvent.click(screen.getByText("New Only"));
    expect(screen.getByText("Alpha notice")).toBeInTheDocument();
    expect(screen.getByText("Beta notice")).toBeInTheDocument();

    await userEvent.click(screen.getByText("Updated Only"));
    expect(
      screen.getByText("No items match your current filters."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Search visa oracle")).toBeInTheDocument();

    await userEvent.click(
      screen.getByRole("button", { name: "Clear filters" }),
    );
    expect(screen.getByText("Alpha notice")).toBeInTheDocument();
    expect(screen.getByText("Beta notice")).toBeInTheDocument();
  });

  it("keeps the search box and its text when a search matches nothing", async () => {
    await open(THREE);
    await search("zzz");
    expect(
      screen.getByText("No items match your current filters."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Search visa oracle")).toHaveValue("zzz");
    await userEvent.click(
      screen.getByRole("button", { name: "Clear filters" }),
    );
    expect(screen.getByLabelText("Search visa oracle")).toHaveValue("");
    expect(screen.getByText("Alpha notice")).toBeInTheDocument();
  });
});
