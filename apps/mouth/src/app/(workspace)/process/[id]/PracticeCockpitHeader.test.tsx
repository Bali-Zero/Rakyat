import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PracticeTurn } from "@/lib/types/practice-summary";
import {
  PracticeCockpitHeader,
  type PracticeCockpitHeaderProps,
} from "./PracticeCockpitHeader";
import { practiceStepStates } from "./practice-steps";
import turnStyles from "./PracticeTurnStrip.module.css";

const CSS_PATH =
  "src/app/(workspace)/process/[id]/PracticeCockpitHeader.module.css";

const TURN: PracticeTurn = {
  who: "client",
  label: "Client's turn",
  detail: "2 documents missing",
};

function props(
  over: Partial<PracticeCockpitHeaderProps> = {},
): PracticeCockpitHeaderProps {
  return {
    title: "Investor KITAS",
    practiceId: 42,
    clientId: 7,
    clientName: "Fixture Client",
    ownerName: "Fixture Owner",
    stage: null,
    offTrackLabel: null,
    steps: practiceStepStates({
      status: "waiting_documents",
      quotedPrice: 1000,
      canEdit: true,
      jumpingTo: null,
    }),
    turn: null,
    canEdit: true,
    onBack: vi.fn(),
    onEdit: vi.fn(),
    onJump: vi.fn(),
    onCopyLink: vi.fn(),
    onDelete: vi.fn(),
    ...over,
  };
}

const draw = (over: Partial<PracticeCockpitHeaderProps> = {}) => {
  const p = props(over);
  const view = render(<PracticeCockpitHeader {...p} />);
  return { p, ...view };
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-29T12:00:00Z"));
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("PracticeCockpitHeader title row", () => {
  it("draws the title with the practice id tag inside the h1", () => {
    draw();
    const h1 = screen.getByRole("heading", { level: 1 });
    expect(h1).toHaveTextContent("Investor KITAS #42");
    expect(screen.getByRole("heading", { name: "Investor KITAS #42" })).toBe(
      h1,
    );
    expect(h1.querySelector("span")).toHaveTextContent("#42");
    expect(screen.getAllByRole("heading")).toHaveLength(1);
  });

  it("calls onBack from the button named Back, and from nothing else", () => {
    const { p } = draw();
    expect(p.onBack).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(p.onBack).toHaveBeenCalledTimes(1);
    expect(p.onEdit).not.toHaveBeenCalled();
  });

  it("is a header with its test id", () => {
    draw();
    expect(screen.getByTestId("practice-cockpit-header").tagName).toBe(
      "HEADER",
    );
  });
});

describe("PracticeCockpitHeader line under the title", () => {
  it("reads the client's whole name with the client id and the owner", () => {
    draw({
      clientName: "I Wayan Example Putra",
      ownerName: "Ni Made Sample Dewi",
    });
    const line = screen.getByText(/^Client/);
    expect(line).toHaveTextContent(
      "Client I Wayan Example Putra (#7) · Owner Ni Made Sample Dewi",
    );
    expect(screen.getByText("I Wayan Example Putra").tagName).toBe("B");
    expect(screen.getByText("Ni Made Sample Dewi").tagName).toBe("B");
  });

  it("reads Client #id alone when the page gives no name", () => {
    draw({ clientName: undefined });
    const line = screen.getByText(/^Client/);
    expect(line).toHaveTextContent("Client #7 · Owner Fixture Owner");
    expect(line).not.toHaveTextContent("(#7)");
    expect(screen.getByText("#7").tagName).toBe("B");
  });

  it("reads No owner when the page gives no owner", () => {
    draw({ ownerName: undefined });
    const line = screen.getByText(/^Client/);
    expect(line).toHaveTextContent("No owner");
    expect(line).not.toHaveTextContent("Owner Fixture");
  });
});

describe("PracticeCockpitHeader age pill", () => {
  const withDays = (days: number | null, since: string | null = null) =>
    draw({ stage: { days, since } });

  it.each([
    [1, "1d in status"],
    [2, "2d in status"],
    [6, "6d in status"],
    [7, "1w in status"],
    [13, "1w in status"],
    [14, "2w in status"],
    [29, "4w in status"],
    [30, "1mo in status"],
    [59, "1mo in status"],
    [65, "2mo in status"],
  ])("reads %i days as %s", (days, text) => {
    withDays(days);
    expect(screen.getByTestId("stage-age-pill")).toHaveTextContent(text);
  });

  it.each([[0], [null], [-3], [Number.NaN]])(
    "draws no pill for %s days",
    (days) => {
      withDays(days);
      expect(screen.queryByTestId("stage-age-pill")).not.toBeInTheDocument();
    },
  );

  it("draws no pill without a stage", () => {
    draw({ stage: null });
    expect(screen.queryByTestId("stage-age-pill")).not.toBeInTheDocument();
  });

  it("titles the pill with the date the stage began", () => {
    withDays(3, "2026-11-26T12:00:00Z");
    expect(screen.getByTestId("stage-age-pill")).toHaveAttribute(
      "title",
      "Since 26 Nov",
    );
  });

  it("gives the pill no title without a date, or with a date that does not parse", () => {
    const { unmount } = withDays(3, null);
    expect(screen.getByTestId("stage-age-pill")).not.toHaveAttribute("title");
    unmount();
    withDays(3, "not a date");
    expect(screen.getByTestId("stage-age-pill")).not.toHaveAttribute("title");
  });

  it("looks the same at every age: no warning mark on a stale pill", () => {
    const { unmount } = withDays(2);
    const fresh = screen.getByTestId("stage-age-pill");
    const look = [fresh.className, fresh.getAttribute("style")];
    unmount();
    withDays(90);
    const stale = screen.getByTestId("stage-age-pill");
    expect([stale.className, stale.getAttribute("style")]).toEqual(look);
    expect(stale.getAttribute("style")).toBeNull();
  });
});

describe("PracticeCockpitHeader status pill", () => {
  it("draws the status pill before the age pill, both after the owner's name", () => {
    draw({ offTrackLabel: "Cancelled", stage: { days: 3, since: null } });
    const owner = screen.getByText("Fixture Owner");
    const status = screen.getByTestId("status-pill");
    const age = screen.getByTestId("stage-age-pill");
    expect(owner.compareDocumentPosition(status)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
    expect(status.compareDocumentPosition(age)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("draws the off-track label", () => {
    draw({ offTrackLabel: "Cancelled" });
    expect(screen.getByTestId("status-pill")).toHaveTextContent("Cancelled");
  });

  it("draws nothing when the status belongs to a stage", () => {
    draw({ offTrackLabel: null });
    expect(screen.queryByTestId("status-pill")).not.toBeInTheDocument();
  });
});

describe("PracticeCockpitHeader buttons", () => {
  it("draws Edit for an editor and calls onEdit", () => {
    const { p } = draw();
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(p.onEdit).toHaveBeenCalledTimes(1);
  });

  it("draws no Edit for a read-only viewer", () => {
    draw({ canEdit: false });
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("opens a plain group of buttons from More options, without a menu role", () => {
    draw();
    const more = screen.getByRole("button", { name: "More options" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Copy link" })).toBeNull();
    fireEvent.click(more);
    expect(more).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: "Copy link" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Delete process" })).toBeTruthy();
    expect(document.querySelector('[role="menu"]')).toBeNull();
    expect(document.querySelector('[role="menuitem"]')).toBeNull();
    fireEvent.click(more);
    expect(more).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Copy link" })).toBeNull();
  });

  it("copies the link and closes the group", () => {
    const { p } = draw();
    fireEvent.click(screen.getByRole("button", { name: "More options" }));
    fireEvent.click(screen.getByRole("button", { name: "Copy link" }));
    expect(p.onCopyLink).toHaveBeenCalledTimes(1);
    expect(p.onDelete).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Copy link" })).toBeNull();
  });

  it("deletes through onDelete and closes the group", () => {
    const { p } = draw();
    fireEvent.click(screen.getByRole("button", { name: "More options" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete process" }));
    expect(p.onDelete).toHaveBeenCalledTimes(1);
    expect(p.onCopyLink).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Delete process" })).toBeNull();
  });

  it("offers Copy link and no Delete process to a read-only viewer", () => {
    draw({ canEdit: false });
    fireEvent.click(screen.getByRole("button", { name: "More options" }));
    expect(screen.getByRole("button", { name: "Copy link" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Delete process" })).toBeNull();
  });

  it("closes on Escape and gives the focus back to More options", () => {
    draw();
    const more = screen.getByRole("button", { name: "More options" });
    fireEvent.click(more);
    screen.getByRole("button", { name: "Copy link" }).focus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("button", { name: "Copy link" })).toBeNull();
    expect(more).toHaveAttribute("aria-expanded", "false");
    expect(document.activeElement).toBe(more);
  });

  it("stays open on another key", () => {
    draw();
    fireEvent.click(screen.getByRole("button", { name: "More options" }));
    fireEvent.keyDown(document, { key: "Tab" });
    expect(screen.getByRole("button", { name: "Copy link" })).toBeTruthy();
  });

  it("closes on a mouse press outside it, and not on a press inside", () => {
    draw();
    fireEvent.click(screen.getByRole("button", { name: "More options" }));
    fireEvent.mouseDown(screen.getByRole("button", { name: "Copy link" }));
    expect(screen.getByRole("button", { name: "Copy link" })).toBeTruthy();
    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole("button", { name: "Copy link" })).toBeNull();
  });

  it("does not move the focus when it closes on an outside press", () => {
    draw();
    const more = screen.getByRole("button", { name: "More options" });
    fireEvent.click(more);
    fireEvent.mouseDown(document.body);
    expect(document.activeElement).not.toBe(more);
  });
});

describe("PracticeCockpitHeader stages", () => {
  const stepButtons = () => screen.getAllByTestId("practice-step");

  it("draws the five stages in a list with their states", () => {
    draw();
    expect(screen.getAllByRole("listitem")).toHaveLength(5);
    expect(stepButtons().map((b) => b.textContent)).toEqual([
      "Inquiry",
      "Documents",
      "Invoice",
      "Processing",
      "Done",
    ]);
    expect(stepButtons().map((b) => b.getAttribute("data-state"))).toEqual([
      "past",
      "now",
      "next",
      "next",
      "next",
    ]);
  });

  it("marks only the current stage with aria-current", () => {
    draw();
    expect(stepButtons().map((b) => b.getAttribute("aria-current"))).toEqual([
      null,
      "step",
      null,
      null,
      null,
    ]);
  });

  it("marks no stage current for an off-track status", () => {
    draw({
      steps: practiceStepStates({
        status: "cancelled",
        quotedPrice: 1000,
        canEdit: true,
        jumpingTo: null,
      }),
    });
    expect(
      stepButtons().every((b) => b.getAttribute("data-state") === "next"),
    ).toBe(true);
    expect(stepButtons().some((b) => b.hasAttribute("aria-current"))).toBe(
      false,
    );
  });

  it("takes disabled and title from the stage states", () => {
    const steps = practiceStepStates({
      status: "waiting_documents",
      quotedPrice: null,
      canEdit: true,
      jumpingTo: null,
    });
    draw({ steps });
    stepButtons().forEach((button, index) => {
      expect(button).toHaveProperty("disabled", steps[index].disabled);
      expect(button).toHaveAttribute("title", steps[index].title);
    });
    expect(stepButtons()[0]).toBeEnabled();
    expect(stepButtons()[2]).toBeDisabled();
  });

  it("calls onJump with the stage key on a click of an enabled stage", () => {
    const { p } = draw();
    fireEvent.click(stepButtons()[0]);
    expect(p.onJump).toHaveBeenCalledWith("inquiry");
    fireEvent.click(stepButtons()[1]);
    expect(p.onJump).toHaveBeenCalledTimes(1);
  });

  it("marks the stage being jumped to as busy, and no other", () => {
    draw({
      steps: practiceStepStates({
        status: "inquiry",
        quotedPrice: 1000,
        canEdit: true,
        jumpingTo: "waiting_documents",
      }),
    });
    expect(stepButtons().map((b) => b.getAttribute("aria-busy"))).toEqual([
      null,
      "true",
      null,
      null,
      null,
    ]);
  });

  it("shows the date under the current stage only", () => {
    draw({ stage: { days: 3, since: "2026-11-26T12:00:00Z" } });
    const texts = stepButtons().map((b) => b.textContent);
    expect(texts).toEqual([
      "Inquiry",
      "Documentssince 26 Nov",
      "Invoice",
      "Processing",
      "Done",
    ]);
  });

  it("adds the year when the date is not of the current year", () => {
    draw({ stage: { days: 400, since: "2025-03-05T12:00:00Z" } });
    expect(stepButtons()[1]).toHaveTextContent("since 5 Mar 2025");
  });

  it("draws no date when the stage has none or it does not parse", () => {
    const { unmount } = draw({ stage: { days: 3, since: null } });
    expect(screen.queryByText(/since/)).toBeNull();
    unmount();
    draw({ stage: { days: 3, since: "garbage" } });
    expect(screen.queryByText(/since/)).toBeNull();
  });

  it("draws no date without a stage, and none for an off-track status", () => {
    const { unmount } = draw({ stage: null });
    expect(screen.queryByText(/since/)).toBeNull();
    unmount();
    draw({
      stage: { days: 3, since: "2026-11-26T12:00:00Z" },
      steps: practiceStepStates({
        status: "cancelled",
        quotedPrice: 1000,
        canEdit: true,
        jumpingTo: null,
      }),
    });
    expect(screen.queryByText(/since 26 Nov/)).toBeNull();
  });
});

describe("PracticeCockpitHeader turn strip", () => {
  it("draws the strip attached, as the last child of the block", () => {
    draw({ turn: TURN });
    const root = screen.getByTestId("practice-cockpit-header");
    const strip = screen.getByTestId("practice-turn-strip");
    expect(root.lastElementChild).toBe(strip);
    expect(strip).toHaveClass(turnStyles.attached);
    expect(strip).toHaveTextContent("Client's turn");
    expect(strip).toHaveTextContent("2 documents missing");
    expect(root).toHaveAttribute("data-turn-attached", "true");
    expect(screen.getAllByTestId("practice-turn-strip")).toHaveLength(1);
  });

  it("draws no strip without a turn, and the stages close the block", () => {
    draw({ turn: null });
    const root = screen.getByTestId("practice-cockpit-header");
    expect(screen.queryByTestId("practice-turn-strip")).toBeNull();
    expect(root).toHaveAttribute("data-turn-attached", "false");
    expect(root.lastElementChild?.tagName).toBe("OL");
  });
});

describe("PracticeCockpitHeader stylesheet", () => {
  const css = readFileSync(CSS_PATH, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");

  const bodyOf = (selector: string) => {
    const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const match = css.match(new RegExp(`(?:^|\\n)${escaped}\\s*\\{([^}]*)\\}`));
    return match?.[1] ?? "";
  };

  it("holds no literal colour", () => {
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(css).not.toMatch(/\b(?:rgb|rgba|hsl|hsla|oklch|oklab|lab|lch)\(/);
    expect(css).not.toMatch(/--state-danger|--bz-red/);
    const named =
      /:\s*(?:white|black|red|green|blue|gray|grey|orange|yellow|purple|navy|teal|silver|maroon|olive|lime|aqua|fuchsia)\b/i;
    expect(css).not.toMatch(named);
  });

  it("selects the three stage looks by [data-state]", () => {
    for (const state of ["past", "now", "next"]) {
      expect(css).toMatch(new RegExp(`\\.step\\[data-state="${state}"\\]`));
    }
    expect(css).not.toMatch(/\.past\b|\.now\b/);
  });

  it("paints the past stage on --bz-panel-line and the current one on --bz-on-panel", () => {
    const past = bodyOf('.step[data-state="past"]::before');
    const pastDot = bodyOf('.step[data-state="past"]::after');
    expect(past).toContain("var(--bz-panel-line)");
    expect(pastDot).toContain("var(--bz-panel-line)");
    expect(past + pastDot).not.toContain("--bz-on-panel");
    const nowDot = bodyOf('.step[data-state="now"]::after');
    const nowLabel = bodyOf('.step[data-state="now"]');
    expect(nowDot).toContain("var(--bz-on-panel)");
    expect(nowDot).toMatch(/box-shadow:\s*0 0 0 5px/);
    expect(nowDot).not.toContain("--bz-panel-line");
    expect(nowLabel).toContain("var(--bz-on-panel)");
    expect(nowLabel).toMatch(/font-weight:\s*600/);
  });

  it("does not dim a disabled stage", () => {
    expect(css).not.toMatch(/opacity/);
    expect(css).not.toMatch(/:disabled\s*\{[^}]*opacity/);
  });

  it("takes the surface from the navy token", () => {
    expect(bodyOf(".steps")).toContain("var(--bz-kita-surface-navy)");
    expect(bodyOf(".titleBand")).toContain("var(--bz-kita-surface-navy)");
    expect(bodyOf(".titleBand")).toMatch(/min-height:\s*104px/);
    expect(bodyOf(".titleBand")).toMatch(/padding:\s*24px 26px 6px/);
    expect(bodyOf(".titleBand")).toMatch(/border-radius:\s*18px 18px 0 0/);
    expect(bodyOf(".steps")).toMatch(/padding:\s*20px 26px/);
  });

  it("sizes the title at 28px in the card's family, and the group on card tokens", () => {
    const title = bodyOf(".title");
    expect(title).toMatch(/font-size:\s*28px/);
    expect(title).toMatch(/font-family:\s*var\(--font-serif\)/);
    expect(title).toMatch(/font-weight:\s*600/);
    expect(title).toMatch(/letter-spacing:\s*-0\.02em/);
    const group = bodyOf(".optionsGroup");
    expect(group).toContain("var(--bz-card)");
    expect(group).toContain("var(--bz-border)");
    expect(bodyOf(".option")).toContain("var(--bz-text-1)");
    expect(bodyOf(".optionDanger")).toContain("var(--bz-copper-text)");
  });

  it("keeps every declared font size at or above 11px", () => {
    const sizes = [...css.matchAll(/font-size:\s*(\d+)px/g)].map((m) =>
      Number(m[1]),
    );
    expect(sizes).not.toHaveLength(0);
    expect(Math.min(...sizes)).toBeGreaterThanOrEqual(11);
    expect(sizes).toContain(11);
  });

  it("outlines the focus of the controls on the navy in --bz-on-panel", () => {
    const focus = css.match(
      /\.back:focus-visible,\s*\.control:focus-visible,\s*\.step:focus-visible\s*\{([^}]*)\}/,
    )?.[1];
    expect(focus).toMatch(/outline:\s*2px solid var\(--bz-on-panel\)/);
  });

  it("outlines the focus of the group's buttons in --bz-text-1, on their light card", () => {
    expect(bodyOf(".option:focus-visible")).toMatch(
      /outline:\s*2px solid var\(--bz-text-1\)/,
    );
    expect(bodyOf(".optionsGroup")).toMatch(/background:\s*var\(--bz-card\)/);
  });

  it("draws the dot of a stage to come on the navy with a paper border at 55%, the base naming no colour", () => {
    const next = bodyOf('.step[data-state="next"]::after');
    expect(next).toMatch(
      /border-color:\s*color-mix\(in srgb, var\(--bz-on-panel\) 55%, transparent\)/,
    );
    expect(next).toMatch(/background:\s*var\(--bz-kita-surface-navy\)/);
    const base = bodyOf(".step::after");
    expect(base).not.toContain("var(--bz-");
    expect(base).not.toMatch(/background/);
  });

  it("makes the block a container and moves the buttons under the title below 520px", () => {
    expect(bodyOf(".root")).toMatch(/container-type:\s*inline-size/);
    const query = css.match(
      /@container \(max-width: 519px\)\s*\{([\s\S]*?)\n\}/,
    )?.[1];
    expect(query).toContain(".titleBand");
    expect(query).toMatch(/flex-direction:\s*column/);
    expect(css).not.toMatch(/@media/);
  });

  const narrow = () =>
    css.match(/@container \(max-width: 519px\)\s*\{([\s\S]*?)\n\}/)?.[1] ?? "";
  const inNarrow = (selector: string) => {
    const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return narrow().match(new RegExp(`${escaped}\\s*\\{([^}]*)\\}`))?.[1] ?? "";
  };

  it("declares the rules that keep the stages in one row with whole words", () => {
    const steps = bodyOf(".steps");
    expect(steps).toMatch(/grid-auto-flow:\s*column/);
    expect(steps).toMatch(/grid-auto-columns:\s*minmax\(min-content, 1fr\)/);
    expect(steps).not.toMatch(/minmax\(0, 1fr\)/);
    expect(bodyOf(".step")).toMatch(/overflow-wrap:\s*break-word/);
    expect(css).not.toMatch(/overflow-wrap:\s*anywhere/);
    expect(bodyOf(".stepItem")).toMatch(/min-width:\s*0/);
    expect(css).not.toMatch(/text-overflow|overflow:\s*hidden/);
  });

  it("opens the group of options rightward, inside the viewport, when the block is narrow", () => {
    expect(bodyOf(".optionsGroup")).toMatch(/right:\s*0/);
    const group = inNarrow(".optionsGroup");
    expect(group).toMatch(/right:\s*auto/);
    expect(group).toMatch(/left:\s*0/);
  });

  it("tightens the stages when the block is narrow: 14px sides, 4px after a label, 11px", () => {
    const steps = inNarrow(".steps");
    expect(steps).toMatch(/padding-right:\s*14px/);
    expect(steps).toMatch(/padding-left:\s*14px/);
    const step = inNarrow(".step");
    expect(step).toMatch(/padding-right:\s*4px/);
    expect(step).toMatch(/font-size:\s*11px/);
  });

  it("paints the ring of the current stage on --bz-on-panel alone", () => {
    const now = bodyOf('.step[data-state="now"]::after');
    for (const property of ["border-color", "background", "box-shadow"]) {
      const value =
        now.match(new RegExp(`${property}:\\s*([^;]*);`))?.[1] ?? "";
      expect(value, property).toContain("var(--bz-on-panel)");
    }
    expect([...new Set(now.match(/--[a-z0-9-]+/g))]).toEqual(["--bz-on-panel"]);
  });
});
