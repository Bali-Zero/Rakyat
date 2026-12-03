import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/logger", () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

import type { MyHrOverview } from "@/lib/api/hr/hr";
import { summarizeBonuses } from "@/lib/hr/bonus-hero";
import { tokenFor } from "@/lib/auth/session-test-utils";
import { BonusHero, BonusHeroPlate } from "./BonusHero";

// Synthetic data only. Rows are dated today so they always fall in the current WITA month.
type Bonus = MyHrOverview["bonuses"][number];
const bonus = (id: number, amount_idr: number, code = "VISA"): Bonus => ({
  id,
  practice_type_code: code,
  awarded_at: new Date().toISOString(),
  status: "approved",
  amount_idr,
});
function overview(owner: string, bonuses: Bonus[], on_payroll = true) {
  return {
    team_member_id: owner,
    card: { full_name: "Made Contoh", is_active: true, on_payroll },
    bonuses,
  } as unknown as MyHrOverview;
}

let reply: (path: string) => { status: number; body: unknown };
const paths: string[] = [];
beforeEach(() => {
  paths.length = 0;
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const path = new URL(
      String(input instanceof Request ? input.url : input),
      window.location.origin,
    ).pathname;
    paths.push(path);
    const { status, body } = reply(path);
    return new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  localStorage.setItem("auth_token", tokenFor("m1"));
});
afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

const settle = () => act(async () => {});
const reload = async () => {
  await act(async () =>
    window.dispatchEvent(new Event("kita:delivery-changed")),
  );
  await settle();
};

describe("BonusHero", () => {
  it("shows the month's figure, the fixed state and source grids and the live region", async () => {
    reply = () => ({
      status: 200,
      body: overview("m1", [bonus(1, 1_850_000)]),
    });
    render(<BonusHero />);
    await waitFor(() =>
      expect(screen.getAllByText("Rp 1.850.000").length).toBeGreaterThan(0),
    );
    // the two micro-grids are always rendered, whatever the numbers say
    for (const label of [
      "Approved",
      "In review",
      "Paid",
      "Deliveries",
      "Editorial",
      "Manual",
    ])
      expect(screen.getByText(label)).toBeInTheDocument();
    // a grid amount drops "Rp" (the figure states it) and is never truncated
    expect(
      screen.getAllByText("1.850.000", { exact: false }).length,
    ).toBeGreaterThan(0);
    // a zero amount reads as an em dash: In review, Paid, Editorial, Manual
    expect(screen.getAllByText("—")).toHaveLength(4);
    expect(screen.getByText(/Your .* bonus · live/)).toBeInTheDocument();
  });

  it("hides on a refusal and when the person is not on payroll", async () => {
    reply = () => ({ status: 403, body: { detail: "no" } });
    const { container, unmount } = render(<BonusHero />);
    await settle();
    await waitFor(() => expect(paths.length).toBeGreaterThan(0));
    await settle();
    expect(container).toBeEmptyDOMElement();
    unmount();
    reply = () => ({ status: 200, body: overview("m1", [bonus(1, 5)], false) });
    const again = render(<BonusHero />);
    await settle();
    await waitFor(() => expect(paths.length).toBeGreaterThan(1));
    await settle();
    expect(again.container).toBeEmptyDOMElement();
  });

  it("reads a viewed member through the person overview and refuses another member's answer", async () => {
    reply = (path) =>
      path.endsWith("/people/m2/overview")
        ? {
            status: 200,
            body: {
              viewer_team_member_id: "m1",
              person: overview("m2", [bonus(1, 700_000)]),
            },
          }
        : { status: 404, body: {} };
    const member = { id: "m2", name: "Made Contoh" };
    const view = render(<BonusHero member={member} />);
    await waitFor(() =>
      expect(screen.getByText(/Made Contoh's .* bonus/)).toBeInTheDocument(),
    );
    expect(paths.some((p) => p.endsWith("/people/m2/overview"))).toBe(true);
    view.unmount();
    reply = () => ({
      status: 200,
      body: {
        viewer_team_member_id: "m1",
        person: overview("m3", [bonus(1, 700_000)]),
      },
    });
    const other = render(<BonusHero member={member} />);
    await settle();
    await waitFor(() => expect(paths.length).toBeGreaterThan(1));
    await settle();
    expect(other.container).toBeEmptyDOMElement();
  });

  it("refuses a viewed member's answer read for another viewer", async () => {
    reply = () => ({
      status: 200,
      body: {
        viewer_team_member_id: "viewer-b",
        person: overview("m2", [bonus(1, 700_000)]),
      },
    });
    const { container } = render(
      <BonusHero member={{ id: "m2", name: "Made Contoh" }} />,
    );
    await settle();
    await waitFor(() => expect(paths.length).toBeGreaterThan(0));
    await settle();
    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByText(/700\.000/)).toBeNull();
  });

  it("tags and announces a new row found by a second read", async () => {
    reply = () => ({ status: 200, body: overview("m1", [bonus(1, 500_000)]) });
    const { container } = render(<BonusHero />);
    await waitFor(() =>
      expect(screen.getAllByText("Rp 500.000").length).toBeGreaterThan(0),
    );
    // the tag slot is reserved: present in the DOM, hidden while there is no tag
    const slot = () => container.querySelector<HTMLElement>('[data-fx="tag"]');
    expect(slot()?.style.visibility).toBe("hidden");
    reply = () => ({
      status: 200,
      body: overview("m1", [bonus(1, 500_000), bonus(2, 100_000)]),
    });
    await reload();
    await waitFor(() =>
      expect(screen.getByText("+Rp 100.000 · Deliveries")).toBeInTheDocument(),
    );
    expect(slot()?.style.visibility).toBe("visible");
    expect(screen.getByText(/bonus now Rp 600\.000/)).toHaveAttribute(
      "aria-live",
      "polite",
    );
  });

  it("keeps the ready plate through a transient failure and hides on a refusal", async () => {
    reply = () => ({ status: 200, body: overview("m1", [bonus(1, 500_000)]) });
    const { container } = render(<BonusHero />);
    await waitFor(() =>
      expect(screen.getAllByText("Rp 500.000").length).toBeGreaterThan(0),
    );
    const plate = container.querySelector("section");
    for (const status of [503, 429]) {
      reply = () => ({ status, body: { detail: "later" } });
      await reload();
      // the same node, the same figure: nothing re-mounted
      expect(container.querySelector("section")).toBe(plate);
      expect(screen.getAllByText("Rp 500.000").length).toBeGreaterThan(0);
    }
    reply = () => ({ status: 401, body: { detail: "no" } });
    await reload();
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it("clears a visible increment tag when the next answer decreases", async () => {
    reply = () => ({ status: 200, body: overview("m1", [bonus(1, 500_000)]) });
    render(<BonusHero />);
    await waitFor(() =>
      expect(screen.getAllByText("Rp 500.000").length).toBeGreaterThan(0),
    );
    reply = () => ({
      status: 200,
      body: overview("m1", [bonus(1, 500_000), bonus(2, 100_000)]),
    });
    await reload();
    await waitFor(() =>
      expect(screen.getByText(/^\+Rp 100\.000/)).toBeInTheDocument(),
    );
    reply = () => ({ status: 200, body: overview("m1", [bonus(1, 500_000)]) });
    await reload();
    await waitFor(() =>
      expect(screen.getAllByText("Rp 500.000").length).toBeGreaterThan(0),
    );
    expect(screen.queryByText(/\+Rp/)).toBeNull();
  });
});

describe("BonusHeroPlate digits", () => {
  it("swaps a carry digit instantly and lets the others roll", () => {
    const at = (n: number) => summarizeBonuses([bonus(1, n)], Date.now());
    const { container, rerender } = render(
      <BonusHeroPlate summary={at(999)} />,
    );
    rerender(<BonusHeroPlate summary={at(1_000)} />);
    // "1.000": the new leading 1 mounts at rest and keeps the stylesheet's roll (no inline
    // transition, so prefers-reduced-motion wins even mid-roll); the three carried zeros swap
    // with an exact "none" — a mutated value fails here.
    const strips = [
      ...container.querySelectorAll<HTMLElement>('[class*="digit"] > span'),
    ].map((e) => e.style.transition);
    expect(strips).toEqual(["", "none", "none", "none"]);
    const css = readFileSync(
      join(process.cwd(), "src/components/hr/BonusHero.module.css"),
      "utf8",
    );
    expect(css).toMatch(
      /\.digit > span \{[^}]*transition: transform 0\.6s cubic-bezier\(0\.2, 0\.8, 0\.2, 1\);/,
    );
  });
});

describe("BonusHeroPlate with reduced motion", () => {
  it("flattens the card in the stylesheet (jsdom cannot evaluate the media query)", () => {
    const css = readFileSync(
      join(process.cwd(), "src/components/hr/BonusHero.module.css"),
      "utf8",
    );
    const reduced = css.slice(css.indexOf("@media (prefers-reduced-motion"));
    expect(reduced).toMatch(/\.card\s*\{\s*transform:\s*none;/);
  });

  it("renders no transform style anywhere", () => {
    vi.stubGlobal("matchMedia", (q: string) => ({
      matches: q.includes("reduce"),
      addEventListener: () => {},
      removeEventListener: () => {},
    }));
    const s = summarizeBonuses([bonus(1, 1_850_000)], Date.now());
    const { container } = render(<BonusHeroPlate summary={s} />);
    expect(container.querySelectorAll('[style*="transform"]')).toHaveLength(0);
    expect(screen.getAllByText("Rp 1.850.000").length).toBeGreaterThan(0);
    vi.unstubAllGlobals();
  });
});
