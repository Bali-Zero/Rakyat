import { describe, expect, it, vi } from "vitest";
import { renderHook } from "@testing-library/react";
import { pageIsCurrent, useLoadMoreFocus } from "../_components/pagedList";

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

describe("useLoadMoreFocus", () => {
  const el = (focusable = true) => {
    const e = document.createElement("div");
    if (focusable) e.tabIndex = -1;
    document.body.append(e);
    return e;
  };
  const setup = () => {
    const rowA = el();
    const rowB = el();
    const button = el();
    const field = el();
    const hook = renderHook(() => useLoadMoreFocus());
    const r = hook.result.current;
    r.rowRef(1)(rowA);
    r.rowRef(2)(rowB);
    r.buttonRef(button);
    r.fallbackRef(field);
    return { hook, r, rowA, rowB, button, field };
  };

  it("takes the first new row that is mounted, and only once", () => {
    const { hook, r, rowB } = setup();
    r.request([9, 2, 1]);
    hook.rerender();
    expect(document.activeElement).toBe(rowB);
    (document.activeElement as HTMLElement).blur();
    hook.rerender();
    expect(document.activeElement).toBe(document.body);
  });

  it("falls back to the button, then to the field, never to the body", () => {
    const { hook, r, button, field } = setup();
    document.body.focus();
    r.request([9]);
    hook.rerender();
    expect(document.activeElement).toBe(button);
    r.buttonRef(null);
    (document.activeElement as HTMLElement).blur();
    r.request([]);
    hook.rerender();
    expect(document.activeElement).toBe(field);
  });

  it("leaves focus alone when it is on another control, and drops the request", () => {
    const { hook, r, rowA, field } = setup();
    field.focus();
    r.request([1]);
    hook.rerender();
    expect(document.activeElement).toBe(field);
    field.blur();
    hook.rerender();
    expect(document.activeElement).not.toBe(rowA);
  });

  it("takes no row that has left the screen", () => {
    const { hook, r, field } = setup();
    r.rowRef(1)(null);
    r.rowRef(2)(null);
    r.request([1, 2]);
    r.buttonRef(null);
    hook.rerender();
    expect(document.activeElement).toBe(field);
  });

  it("treats no active element as free", () => {
    const { hook, r, rowA } = setup();
    const spy = vi
      .spyOn(document, "activeElement", "get")
      .mockReturnValue(null);
    r.request([1]);
    hook.rerender();
    spy.mockRestore();
    expect(document.activeElement).toBe(rowA);
  });

  it("moves focus from the Load more button", () => {
    const { hook, r, button, rowA } = setup();
    button.focus();
    r.request([1]);
    hook.rerender();
    expect(document.activeElement).toBe(rowA);
  });
});
