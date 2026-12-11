import { beforeEach, describe, expect, it } from "vitest";
import { MAX_PINS, loadPins, savePins, togglePin } from "./pinnedMessages";

const now = new Date("2026-12-11T03:00:00Z");

describe("togglePin", () => {
  it("pins newest first and unpins on second toggle", () => {
    let pins = togglePin([], { id: "1", content: "first" }, now);
    pins = togglePin(pins, { id: "2", content: "second" }, now);
    expect(pins.map((p) => p.id)).toEqual(["2", "1"]);
    pins = togglePin(pins, { id: "1", content: "first" }, now);
    expect(pins.map((p) => p.id)).toEqual(["2"]);
  });

  it(`keeps at most ${MAX_PINS} pins, dropping the oldest`, () => {
    let pins = togglePin([], { id: "a", content: "a" }, now);
    for (const id of ["b", "c", "d"]) pins = togglePin(pins, { id, content: id }, now);
    expect(pins).toHaveLength(MAX_PINS);
    expect(pins.map((p) => p.id)).not.toContain("a");
  });

  it("collapses whitespace and caps the preview", () => {
    const [pin] = togglePin([], { id: "x", content: `  hi\n\n${"y".repeat(300)}` }, now);
    expect(pin.preview.startsWith("hi y")).toBe(true);
    expect(pin.preview.length).toBeLessThanOrEqual(120);
  });
});

describe("loadPins / savePins", () => {
  beforeEach(() => window.localStorage.clear());

  it("round-trips through localStorage", () => {
    const pins = togglePin([], { id: "1", content: "hello" }, now);
    savePins(pins);
    expect(loadPins()).toEqual(pins);
  });

  it("returns [] for corrupt storage", () => {
    window.localStorage.setItem("bz.portal.chat.pinned.v1", "{not json");
    expect(loadPins()).toEqual([]);
  });
});
