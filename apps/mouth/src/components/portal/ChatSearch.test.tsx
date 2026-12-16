import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import ChatSearch, { findMatches } from "./ChatSearch";

const msgs = [
  { id: "1", content: "Passport received" },
  { id: "2", content: "Your KITAS is ready" },
  { id: "3", content: "Please send the passport scan" },
];

describe("findMatches", () => {
  it("returns matching ids newest first, case-insensitive", () => {
    expect(findMatches(msgs, "PASSPORT")).toEqual(["3", "1"]);
  });

  it("ignores accents and empty queries", () => {
    expect(findMatches([{ id: "a", content: "Café" }], "cafe")).toEqual(["a"]);
    expect(findMatches(msgs, "   ")).toEqual([]);
  });
});

describe("ChatSearch", () => {
  it("reports the active match and steps through results", () => {
    const onChange = vi.fn();
    render(<ChatSearch messages={msgs} onChange={onChange} onClose={() => {}} />);
    const input = screen.getByTestId("chat-search-input");

    fireEvent.change(input, { target: { value: "passport" } });
    expect(onChange).toHaveBeenLastCalledWith("3", new Set(["3", "1"]));

    fireEvent.keyDown(input, { key: "Enter" });
    expect(onChange).toHaveBeenLastCalledWith("1", new Set(["3", "1"]));
    expect(screen.getByTestId("chat-search-count").textContent).toMatch(/2\/2/);
  });

  it("clears matches on Escape", () => {
    const onChange = vi.fn();
    const onClose = vi.fn();
    render(<ChatSearch messages={msgs} onChange={onChange} onClose={onClose} />);
    fireEvent.keyDown(screen.getByTestId("chat-search-input"), { key: "Escape" });
    expect(onChange).toHaveBeenLastCalledWith(null, new Set());
    expect(onClose).toHaveBeenCalled();
  });
});
