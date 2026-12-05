import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TransferList } from "../_components/TransferList";
import { inboxItem } from "./fixtures";

const row = (txn_id: number, light: string) =>
  inboxItem({ txn_id, light: light as never });

const renderList = (
  rows: ReturnType<typeof row>[],
  openedId: number | null = null,
  onOpen = vi.fn(),
) => {
  render(<TransferList rows={rows} openedId={openedId} onOpen={onOpen} />);
  return { list: screen.getByRole("list", { name: "Transfers" }), onOpen };
};

const order = (list: HTMLElement) =>
  Array.from(list.querySelectorAll("li")).map(
    (li) =>
      li.getAttribute("data-testid") ??
      li.querySelector("button")?.getAttribute("data-testid"),
  );

describe("TransferList headings", () => {
  it("shows the three headings with their counts, recorded under ready and unknown under pick", () => {
    renderList([
      row(1, "green"),
      row(2, "recorded"),
      row(3, "yellow"),
      row(4, "mauve"),
      row(5, "red"),
    ]);
    expect(
      screen.getByRole("heading", { name: "Ready (2)" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Pick the invoice (2)" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Look for the invoice (1)" }),
    ).toBeInTheDocument();
  });

  it("shows no heading for an empty group", () => {
    renderList([row(1, "green"), row(2, "red")]);
    expect(screen.getByTestId("cc-group-ready")).toBeInTheDocument();
    expect(screen.getByTestId("cc-group-nomatch")).toBeInTheDocument();
    expect(screen.queryByTestId("cc-group-choose")).not.toBeInTheDocument();
  });

  it("shows only its own heading when one group has rows", () => {
    renderList([row(1, "yellow"), row(2, "yellow")]);
    expect(screen.getAllByRole("heading")).toHaveLength(1);
    expect(screen.getByTestId("cc-group-choose")).toHaveTextContent(
      "Pick the invoice (2)",
    );
  });

  it("puts each heading before the rows of its group and keeps the given order", () => {
    const { list } = renderList([
      row(1, "green"),
      row(2, "recorded"),
      row(3, "yellow"),
      row(4, "red"),
      row(5, "red"),
    ]);
    expect(order(list)).toEqual([
      "cc-group-ready",
      "inbox-row-1",
      "inbox-row-2",
      "cc-group-choose",
      "inbox-row-3",
      "cc-group-nomatch",
      "inbox-row-4",
      "inbox-row-5",
    ]);
  });

  it("gathers rows given out of group order under one heading each", () => {
    const { list } = renderList([
      row(1, "red"),
      row(2, "green"),
      row(3, "yellow"),
      row(4, "green"),
      row(5, "red"),
    ]);
    expect(order(list)).toEqual([
      "cc-group-ready",
      "inbox-row-2",
      "inbox-row-4",
      "cc-group-choose",
      "inbox-row-3",
      "cc-group-nomatch",
      "inbox-row-1",
      "inbox-row-5",
    ]);
  });

  it("keeps the headings inside the Transfers list, as non-buttons with the situation class and a dot", () => {
    const { list } = renderList([
      row(1, "green"),
      row(2, "yellow"),
      row(3, "red"),
    ]);
    const expected = {
      "cc-group-ready": "cc-s-confirm",
      "cc-group-choose": "cc-s-choose",
      "cc-group-nomatch": "cc-s-nomatch",
    };
    for (const [id, cls] of Object.entries(expected)) {
      const li = within(list).getByTestId(id);
      expect(li.tagName).toBe("LI");
      expect(li).toHaveClass(
        cls,
        "sticky",
        "top-0",
        "z-10",
        "bg-[var(--cc-wash)]",
      );
      expect(within(li).getByRole("heading").tagName).toBe("H2");
      expect(within(li).queryByRole("button")).not.toBeInTheDocument();
      expect(li.querySelector('span[aria-hidden="true"]')).toHaveClass(
        "rounded-full",
        "bg-[var(--cc-mark)]",
      );
    }
  });

  it("words the red group as an instruction, with no claim about amounts", () => {
    renderList([row(1, "red")]);
    const heading = screen.getByRole("heading");
    expect(heading).toHaveTextContent(/^Look for the invoice \(1\)$/);
    expect(heading).not.toHaveTextContent(/amount|fits|no invoice/i);
  });

  it("leaves room under the sticky heading for a row that focus scrolls to", () => {
    const { list } = renderList([row(1, "green"), row(2, "red")]);
    expect(list).toHaveClass("scroll-pt-9", "overflow-y-auto");
  });

  it("still opens a row on click and marks the opened row", () => {
    const { onOpen } = renderList([row(1, "green"), row(2, "red")], 2);
    fireEvent.click(screen.getByTestId("inbox-row-1"));
    expect(onOpen).toHaveBeenCalledWith(1);
    expect(screen.getByTestId("inbox-row-2")).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(screen.getAllByTestId("cc-marker")).toHaveLength(1);
    expect(screen.getByTestId("inbox-row-1")).not.toHaveAttribute(
      "aria-current",
    );
  });
});

describe("TransferList tap", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    document.getElementById("cc-opened")?.remove();
  });
  const screenOf = (phone: boolean, still = false) =>
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches:
        query === "(max-width: 767px)"
          ? phone
          : query === "(prefers-reduced-motion: reduce)" && still,
    }));
  const panel = () => {
    const opened = document.createElement("section");
    opened.id = "cc-opened";
    opened.scrollIntoView = vi.fn();
    document.body.append(opened);
    return opened;
  };

  it("takes her to the opened transfer on a phone", () => {
    screenOf(true);
    const opened = panel();
    const { onOpen } = renderList([row(1, "yellow"), row(2, "yellow")], 1);
    fireEvent.click(screen.getByTestId("inbox-row-2"));
    expect(onOpen).toHaveBeenCalledWith(2);
    expect(opened.scrollIntoView).toHaveBeenCalledWith({
      block: "start",
      behavior: "smooth",
    });
  });

  it("jumps without motion when she asked for less motion", () => {
    screenOf(true, true);
    const opened = panel();
    renderList([row(1, "yellow"), row(2, "yellow")], 1);
    fireEvent.click(screen.getByTestId("inbox-row-2"));
    expect(opened.scrollIntoView).toHaveBeenCalledWith({
      block: "start",
      behavior: "auto",
    });
  });

  it("leaves the page where it is from md up, where the panel sits beside the list", () => {
    screenOf(false);
    const opened = panel();
    const { onOpen } = renderList([row(1, "yellow"), row(2, "yellow")], 1);
    fireEvent.click(screen.getByTestId("inbox-row-2"));
    expect(onOpen).toHaveBeenCalledWith(2);
    expect(opened.scrollIntoView).not.toHaveBeenCalled();
  });
});
