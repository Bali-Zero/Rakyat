// COM-129: violet belongs to the Zantara widget alone. The table of contents
// painted its active item, its mobile button and the reading bar with it.
// Every class the three components can render is checked, the active state
// included.
import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  FloatingToc,
  ReadingProgress,
  TableOfContents,
} from "./TableOfContents";

const ZANTARA_HUE = /\b(violet|fuchsia|purple)\b/;
const CONTENT = "## First part\n\ntext\n\n### Second part\n\ntext";

let report: (id: string) => void;

beforeEach(() => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(callback: IntersectionObserverCallback) {
        report = (id) =>
          callback(
            [
              { isIntersecting: true, target: { id } },
            ] as unknown as IntersectionObserverEntry[],
            this as unknown as IntersectionObserver,
          );
      }
      observe() {}
      disconnect() {}
    },
  );
});
afterEach(() => vi.unstubAllGlobals());

const classes = (root: HTMLElement) =>
  [...root.querySelectorAll("[class]")].map(
    (el) => el.getAttribute("class") ?? "",
  );

const buttonFor = (root: HTMLElement, text: string) =>
  [...root.querySelectorAll("li button")].find((b) => b.textContent === text);

describe("the table of contents keeps to the brand palette", () => {
  it("the active item is copper, and differs from an inactive one", () => {
    const { container } = render(<TableOfContents content={CONTENT} />);
    const inactive = buttonFor(container, "First part")?.className;
    act(() => report("first-part"));
    const active = buttonFor(container, "First part")?.className;

    expect(active).toContain("text-[var(--r19-copper)]");
    expect(active).not.toBe(inactive);
    expect(classes(container).filter((c) => ZANTARA_HUE.test(c))).toEqual([]);
  });

  it("the mobile button", () => {
    const { container, getByLabelText } = render(
      <FloatingToc content={CONTENT} />,
    );
    const button = getByLabelText("Open table of contents");
    expect(button.className).toContain("bg-[var(--r19-copper)]");
    expect(classes(container).filter((c) => ZANTARA_HUE.test(c))).toEqual([]);
  });

  it("the reading progress bar", () => {
    const { container } = render(<ReadingProgress />);
    expect(classes(container).length).toBeGreaterThan(1);
    expect(classes(container).filter((c) => ZANTARA_HUE.test(c))).toEqual([]);
  });

  it("positive control: the rule catches the classes it was written for", () => {
    for (const old of [
      "text-violet-400 border-violet-400 bg-violet-400/5",
      "hover:bg-violet-500",
      "from-violet-500 to-fuchsia-500",
      "bg-purple-500/5",
    ])
      expect(old).toMatch(ZANTARA_HUE);
  });
});
