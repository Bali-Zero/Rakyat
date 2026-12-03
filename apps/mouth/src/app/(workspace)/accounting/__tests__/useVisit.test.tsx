/**
 * One visit is the uninterrupted time one key is on screen. These cases pin, against React's
 * lifecycle, when a visit ends and that one that ended is not live again: what the open
 * transfer's handlers rely on.
 */

import {
  Activity,
  StrictMode,
  Suspense,
  startTransition,
  type ReactNode,
} from "react";
import { act, render } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { useVisit } from "../_components/useVisit";

type Asked = { key: string | null; live: () => boolean };
const asked: Asked[] = [];
let whileRendering: (() => void) | null = null;

function Child() {
  whileRendering?.();
  return null;
}
function Probe({ k }: { k: string | null }) {
  const live = useVisit(k);
  asked.push({ key: k, live });
  return <Child />;
}
/** While set, the boundary below shows its fallback and React hides what it was showing. */
let blocked: Promise<void> | null = null;
function Gate() {
  if (blocked) throw blocked;
  return null;
}
function Hidable({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<i data-testid="fallback" />}>
      {children}
      <Gate />
    </Suspense>
  );
}
const never = new Promise<void>(() => {});
function Pending({ k }: { k: string }) {
  if (k === "b") throw never;
  return null;
}
const last = () => asked[asked.length - 1];
const of = (from: number, to = asked.length) =>
  asked.slice(from, to).map((entry) => entry.live());

beforeEach(() => {
  asked.length = 0;
  whileRendering = null;
  blocked = null;
});

describe("useVisit", () => {
  it("renders of one visit share it: what an earlier render kept stays live", () => {
    const view = render(<Probe k="a" />);
    view.rerender(<Probe k="a" />);
    view.rerender(<Probe k="a" />);
    expect(asked.length).toBeGreaterThanOrEqual(3);
    expect(of(0)).not.toContain(false);
  });

  it("a visit ends when the key changes", () => {
    const view = render(<Probe k="a" />);
    const first = asked.length;
    view.rerender(<Probe k="b" />);
    expect(of(0, first)).not.toContain(true);
    expect(last()).toMatchObject({ key: "b" });
    expect(last().live()).toBe(true);
  });

  it("a visit does not come back: the same key shown again later is another one", () => {
    const view = render(<Probe k="a" />);
    const first = asked.length;
    view.rerender(<Probe k="b" />);
    const second = asked.length;
    view.rerender(<Probe k="a" />);
    expect(of(0, first)).not.toContain(true);
    expect(of(first, second)).not.toContain(true);
    expect(last()).toMatchObject({ key: "a" });
    expect(last().live()).toBe(true);
  });

  it("a visit ends when the component leaves the screen", () => {
    const view = render(<Probe k="a" />);
    expect(last().live()).toBe(true);
    view.unmount();
    expect(of(0)).not.toContain(true);
  });

  it("the same key mounted again is another visit", () => {
    const view = render(<Probe k="a" />);
    view.unmount();
    const first = asked.length;
    render(<Probe k="a" />);
    expect(of(0, first)).not.toContain(true);
    expect(last().live()).toBe(true);
  });

  it("no key is a visit like any other, and ends when a key comes", () => {
    const view = render(<Probe k={null} />);
    expect(last().live()).toBe(true);
    const first = asked.length;
    view.rerender(<Probe k="a" />);
    expect(of(0, first)).not.toContain(true);
    expect(last().live()).toBe(true);
  });

  it("on screen follows the commit: while the next visit renders, the earlier one is still live and the next is not yet", () => {
    const view = render(<Probe k="a" />);
    const earlier = last();
    const seen: boolean[][] = [];
    whileRendering = () => seen.push([earlier.live(), last().live()]);
    view.rerender(<Probe k="b" />);
    whileRendering = null;
    expect(seen.length).toBeGreaterThan(0);
    for (const [before, next] of seen) {
      expect(before).toBe(true);
      expect(next).toBe(false);
    }
    expect(earlier.live()).toBe(false);
    expect(last().live()).toBe(true);
  });

  it("every function rendered for a new key is the new visit's, the first pass React discards included", () => {
    const view = render(<Probe k="a" />);
    const first = asked.length;
    view.rerender(<Probe k="b" />);
    const forTheNewKey = asked.slice(first);
    expect(forTheNewKey.length).toBeGreaterThanOrEqual(2);
    expect(forTheNewKey.map((entry) => entry.live())).not.toContain(false);
  });

  it("a render with another key that React abandons ends nothing: the visit on screen stays live", async () => {
    const tree = (k: string) => (
      <Suspense fallback={<i data-testid="fallback" />}>
        <Probe k={k} />
        <Pending k={k} />
      </Suspense>
    );
    const view = render(tree("a"));
    const earlier = last();
    await act(async () => {
      startTransition(() => view.rerender(tree("b")));
    });
    // the render for "b" suspended inside a transition: React goes on showing "a"
    expect(view.queryByTestId("fallback")).toBeNull();
    const forB = asked.filter((entry) => entry.key === "b");
    expect(forB.length).toBeGreaterThan(0);
    expect(forB.map((entry) => entry.live())).not.toContain(true);
    expect(earlier.live()).toBe(true);
  });

  it("a visit ends when React hides the component with its state kept, and shown again is another visit", async () => {
    const tree = () => (
      <Hidable>
        <Probe k="a" />
      </Hidable>
    );
    const view = render(tree());
    expect(last().live()).toBe(true);

    let release = () => {};
    blocked = new Promise<void>((resolve) => {
      release = resolve;
    });
    view.rerender(tree());
    expect(view.getByTestId("fallback")).toBeInTheDocument();
    expect(of(0)).not.toContain(true);

    const whileHidden = asked.length;
    blocked = null;
    await act(async () => {
      release();
    });
    expect(view.queryByTestId("fallback")).toBeNull();
    expect(of(0, whileHidden)).not.toContain(true);
    expect(last().live()).toBe(true);
  });

  it("the same when an Activity hides it and shows it again", () => {
    const tree = (mode: "visible" | "hidden") => (
      <Activity mode={mode}>
        <Probe k="a" />
      </Activity>
    );
    const view = render(tree("visible"));
    expect(last().live()).toBe(true);
    view.rerender(tree("hidden"));
    expect(of(0)).not.toContain(true);
    const whileHidden = asked.length;
    view.rerender(tree("visible"));
    expect(of(0, whileHidden)).not.toContain(true);
    expect(last().live()).toBe(true);
  });

  it("under StrictMode a visit is live once mounted and over when the key changes or the component leaves", () => {
    const view = render(
      <StrictMode>
        <Probe k="a" />
      </StrictMode>,
    );
    expect(last().live()).toBe(true);
    const first = asked.length;
    view.rerender(
      <StrictMode>
        <Probe k="b" />
      </StrictMode>,
    );
    expect(of(0, first)).not.toContain(true);
    expect(last().live()).toBe(true);
    view.unmount();
    expect(of(0)).not.toContain(true);
  });
});
