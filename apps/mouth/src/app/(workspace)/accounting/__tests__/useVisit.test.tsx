/**
 * One visit is the uninterrupted time one key is on screen. These cases pin when a visit ends
 * and that it never comes back, which is what the open transfer's handlers rely on.
 */

import { StrictMode } from "react";
import { render } from "@testing-library/react";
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
const last = () => asked[asked.length - 1];
const of = (from: number, to = asked.length) =>
  asked.slice(from, to).map((entry) => entry.live());

beforeEach(() => {
  asked.length = 0;
  whileRendering = null;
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
