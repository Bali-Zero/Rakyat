import { readFileSync } from "node:fs";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { PracticeTurn } from "@/lib/types/practice-summary";
import styles from "./PracticeTurnStrip.module.css";
import { PracticeTurnStrip } from "./PracticeTurnStrip";

const turn = (
  who: PracticeTurn["who"],
  detail: string | null = "1 document missing",
) => ({
  who,
  label: who === "done" ? "Done" : "Our turn",
  detail,
});

describe("PracticeTurnStrip", () => {
  it.each(["client", "ours", "accounting", "done"] as const)(
    "uses the %s look",
    (who) => {
      render(<PracticeTurnStrip turn={turn(who)} />);
      const strip = screen.getByTestId("practice-turn-strip");
      expect(strip).toHaveAttribute("data-turn", who);
      expect(strip).toHaveClass(styles[who]);
    },
  );

  it("does not render an absent detail", () => {
    render(<PracticeTurnStrip turn={turn("ours", null)} />);
    expect(screen.queryByText("1 document missing")).not.toBeInTheDocument();
  });

  it("renders nothing for a null turn", () => {
    render(<PracticeTurnStrip turn={null} />);
    expect(screen.queryByTestId("practice-turn-strip")).not.toBeInTheDocument();
  });

  it("uses a cancelled icon distinct from the completed icon", () => {
    const { rerender } = render(
      <PracticeTurnStrip turn={{ who: "done", label: "Done", detail: null }} />,
    );
    const completedIcon = screen
      .getByTestId("practice-turn-strip")
      .querySelector("svg")?.outerHTML;
    rerender(
      <PracticeTurnStrip
        turn={{ who: "done", label: "Cancelled", detail: null }}
      />,
    );
    expect(
      screen.getByTestId("practice-turn-strip").querySelector("svg")?.outerHTML,
    ).not.toBe(completedIcon);
  });

  it("keeps every declared font size at or above 11px", () => {
    const css = readFileSync(
      "src/app/(workspace)/process/[id]/PracticeTurnStrip.module.css",
      "utf8",
    );
    const sizes = [...css.matchAll(/font-size:\s*(\d+)px/g)].map((match) =>
      Number(match[1]),
    );
    expect(sizes).not.toHaveLength(0);
    expect(Math.min(...sizes)).toBeGreaterThanOrEqual(11);
  });

  it("adds only its class when attached", () => {
    const { container, rerender } = render(
      <PracticeTurnStrip turn={turn("client")} />,
    );
    const plain = container.innerHTML;
    expect(screen.getByTestId("practice-turn-strip")).not.toHaveClass(
      styles.attached,
    );
    rerender(<PracticeTurnStrip turn={turn("client")} attached />);
    const strip = screen.getByTestId("practice-turn-strip");
    expect(strip).toHaveClass(styles.attached);
    expect(strip).toHaveClass(styles.client);
    expect(strip).toHaveAttribute("data-turn", "client");
    expect(container.innerHTML.replace(` ${styles.attached}`, "")).toBe(plain);
  });

  it("keeps the words and the icon when attached", () => {
    render(<PracticeTurnStrip turn={turn("ours")} attached />);
    const strip = screen.getByTestId("practice-turn-strip");
    expect(strip).toHaveTextContent("Our turn");
    expect(strip).toHaveTextContent("1 document missing");
    expect(strip.querySelector("svg")).not.toBeNull();
  });

  it("styles attached with the geometry of the joined strip", () => {
    const css = readFileSync(
      "src/app/(workspace)/process/[id]/PracticeTurnStrip.module.css",
      "utf8",
    );
    const rule = css.match(/\.strip\.attached\s*\{([^}]*)\}/)?.[1] ?? "";
    expect(rule).toMatch(/border:\s*0/);
    expect(rule).toMatch(/border-radius:\s*0 0 18px 18px/);
    expect(rule).toMatch(/padding:\s*16px 26px/);
    expect(rule).toMatch(/margin:\s*0 0 24px/);
  });
});
