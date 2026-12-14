import { describe, expect, it } from "vitest";
import { pageIsCurrent, takeFocus } from "../_components/pagedList";

describe("pageIsCurrent", () => {
  it("accepts a page only for the same load and the same number of rows held", () => {
    expect(
      pageIsCurrent({ token: 2, offset: 1000 }, { token: 2, offset: 1000 }),
    ).toBe(true);
    expect(
      pageIsCurrent({ token: 2, offset: 1000 }, { token: 3, offset: 1000 }),
    ).toBe(false);
    expect(
      pageIsCurrent({ token: 2, offset: 1000 }, { token: 2, offset: 999 }),
    ).toBe(false);
  });
});

describe("takeFocus", () => {
  it("focuses the wanted row once and ignores another row or a null element", () => {
    const a = document.createElement("div");
    const b = document.createElement("div");
    a.tabIndex = -1;
    b.tabIndex = -1;
    document.body.append(a, b);
    const want = { current: 7 as number | null };
    takeFocus(null, 7, want);
    expect(want.current).toBe(7);
    takeFocus(a, 8, want);
    expect(document.activeElement).toBe(document.body);
    takeFocus(b, 7, want);
    expect(document.activeElement).toBe(b);
    expect(want.current).toBeNull();
    takeFocus(a, 7, want);
    expect(document.activeElement).toBe(b);
  });
});
