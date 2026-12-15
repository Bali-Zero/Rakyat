// The mobile table-of-contents button sat at bottom-4 right-4 (z-40), inside
// the box of the Zantara FAB (bottom 24 / right 24, z-50), so the FAB covered
// it on every article. The fix moves the button to the other corner instead
// of raising its z-index: the two must never share the right edge.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/analytics", () => ({ trackZantaraFAB: vi.fn() }));
vi.mock("@balizero/core/components/BZLogo", () => ({ BZLogo: () => null }));

import { ZantaraFAB } from "@/components/site/ZantaraFAB";
import { FloatingToc } from "./TableOfContents";

const CONTENT = "## First part\n\ntext\n\n### Second part\n\ntext";
const RIGHT = /(^|\s)(md:|sm:)?-?right-/;
const LEFT = /(^|\s)left-\d/;

afterEach(cleanup);

describe("the mobile TOC button does not sit under the Zantara FAB", () => {
  it("the FAB holds the bottom-right corner", () => {
    render(<ZantaraFAB />);
    const fab = screen.getByRole("button", { name: /ask zantara/i });
    expect(fab.style.right).toBe("24px");
    expect(fab.style.left).toBe("");
  });

  it("the TOC button is anchored to the left edge, not the right", () => {
    render(<FloatingToc content={CONTENT} />);
    const button = screen.getByLabelText("Open table of contents");
    expect(button.className).toMatch(LEFT);
    expect(button.className).not.toMatch(RIGHT);
    // Not solved by stacking: it keeps its own layer below the FAB.
    expect(button.className).toContain("z-40");
  });

  it("positive control: the rule catches the old placement", () => {
    expect("fixed bottom-4 right-4 z-40 p-3").toMatch(RIGHT);
    expect("fixed bottom-4 right-4 z-40 p-3").not.toMatch(LEFT);
  });
});
