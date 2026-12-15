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
function overview(
  owner: string,
  bonuses: Bonus[],
  on_payroll = true,
  full_name = "Made Contoh",
) {
  return {
    team_member_id: owner,
    card: { full_name, is_active: true, on_payroll },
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
  it("keeps all four source totals visible in a mixed month", () => {
    const rows = [
      bonus(1, 50000),
      bonus(2, 50000, "manual"),
      bonus(3, 50000, "editorial_article"),
      bonus(4, 700000, "my_impact"),
    ];
    const summary = summarizeBonuses(rows, Date.now());
    const { container } = render(
      <BonusHeroPlate summary={summary} name="Sample" />,
    );
    expect(summary.total).toBe(850000);
    for (const label of ["My impact", "Manual", "Editorial", "Deliveries"]) {
      expect(container.textContent).toContain(label);
    }
  });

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

  it("keeps the live region empty on mount and fills it only after a settled change", async () => {
    reply = () => ({ status: 200, body: overview("m1", [bonus(1, 500_000)]) });
    const { container } = render(<BonusHero />);
    await waitFor(() =>
      expect(screen.getAllByText("Rp 500.000").length).toBeGreaterThan(0),
    );
    const live = container.querySelector('[aria-live="polite"]');
    expect(live).toHaveTextContent("");
    expect(screen.queryByText(/bonus now/)).toBeNull();
    reply = () => ({
      status: 200,
      body: overview("m1", [bonus(1, 500_000), bonus(2, 100_000)]),
    });
    await reload();
    await waitFor(() =>
      expect(screen.getByText(/bonus now Rp 600\.000/)).toBeInTheDocument(),
    );
  });

  it("marks the plate and its skeleton as protected HR regions", async () => {
    reply = () => ({ status: 200, body: overview("m1", [bonus(1, 500_000)]) });
    const { container } = render(<BonusHero />);
    const mark = '.sentry-block[data-sentry-block=""]';
    expect(container.querySelector(mark)).not.toBeNull(); // the skeleton
    await waitFor(() =>
      expect(container.querySelector("section")).not.toBeNull(),
    );
    expect(container.querySelector(`section${mark}`)).not.toBeNull();
  });

  it("never says Your over another member's plate when the name is blank", async () => {
    reply = () => ({
      status: 200,
      body: {
        viewer_team_member_id: "m1",
        person: overview("m2", [bonus(1, 700_000)], true, ""),
      },
    });
    render(<BonusHero member={{ id: "m2", name: "Made Pilih" }} />);
    await waitFor(() =>
      expect(screen.getByText(/Made Pilih's .* bonus/)).toBeInTheDocument(),
    );
    expect(screen.queryByText(/^Your /)).toBeNull();
  });

  it("hides when a 200 omits the owner or has the wrong shape", async () => {
    reply = () => ({
      status: 200,
      body: { person: overview("m2", [bonus(1, 700_000)]) },
    });
    const a = render(<BonusHero member={{ id: "m2", name: "Made Contoh" }} />);
    await settle();
    await waitFor(() => expect(paths.length).toBeGreaterThan(0));
    await settle();
    expect(a.container).toBeEmptyDOMElement();
    a.unmount();
    // self view whose payload carries no team_member_id
    reply = () => ({
      status: 200,
      body: { card: { on_payroll: true }, bonuses: [bonus(1, 700_000)] },
    });
    const b = render(<BonusHero />);
    await settle();
    await waitFor(() => expect(paths.length).toBeGreaterThan(1));
    await settle();
    expect(b.container).toBeEmptyDOMElement();
    // a person-shaped answer to a self read
    reply = () => ({
      status: 200,
      body: { viewer_team_member_id: "m1", person: overview("m1", []) },
    });
    b.unmount();
    const c = render(<BonusHero />);
    await settle();
    await waitFor(() => expect(paths.length).toBeGreaterThan(2));
    await settle();
    expect(c.container).toBeEmptyDOMElement();
  });

  it("rejects a foreign team_member_id in the self view", async () => {
    reply = () => ({ status: 200, body: overview("m9", [bonus(1, 700_000)]) });
    const { container } = render(<BonusHero />);
    await settle();
    await waitFor(() => expect(paths.length).toBeGreaterThan(0));
    await settle();
    expect(container).toBeEmptyDOMElement();
  });

  it("clears a ready plate when the identity changes", async () => {
    reply = () => ({ status: 200, body: overview("m1", [bonus(1, 500_000)]) });
    const { container } = render(<BonusHero />);
    await waitFor(() =>
      expect(screen.getAllByText("Rp 500.000").length).toBeGreaterThan(0),
    );
    reply = () => ({ status: 200, body: overview("m1", [bonus(1, 500_000)]) });
    localStorage.setItem("auth_token", tokenFor("m4"));
    await act(async () => window.dispatchEvent(new Event("focus")));
    await settle();
    await waitFor(() => expect(container).toBeEmptyDOMElement());
    expect(screen.queryByText("Rp 500.000")).toBeNull();
  });

  it("does not keep the previous member's plate after a switch and a 503", async () => {
    reply = (path) =>
      path.endsWith("/people/m2/overview")
        ? {
            status: 200,
            body: {
              viewer_team_member_id: "m1",
              person: overview("m2", [bonus(1, 700_000)]),
            },
          }
        : { status: 503, body: { detail: "later" } };
    const view = render(<BonusHero member={{ id: "m2", name: "Made Dua" }} />);
    await waitFor(() =>
      expect(screen.getAllByText("Rp 700.000").length).toBeGreaterThan(0),
    );
    view.rerender(<BonusHero member={{ id: "m3", name: "Made Tiga" }} />);
    await settle();
    await waitFor(() =>
      expect(paths.some((p) => p.endsWith("/m3/overview"))).toBe(true),
    );
    await settle();
    expect(screen.queryByText("Rp 700.000")).toBeNull();
    expect(screen.queryByText(/Made Dua/)).toBeNull();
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

describe("BonusHeroPlate animations", () => {
  const proto = HTMLElement.prototype as unknown as { animate?: unknown };
  afterEach(() => {
    delete proto.animate;
    vi.unstubAllGlobals();
  });

  it("cancels every running animation on unmount", () => {
    const cancel = vi.fn();
    const animate = vi.fn(() => ({ cancel }));
    proto.animate = animate;
    const s = summarizeBonuses([bonus(1, 1_850_000)], Date.now());
    const { unmount } = render(<BonusHeroPlate summary={s} />);
    expect(animate).toHaveBeenCalled();
    const started = animate.mock.calls.length;
    unmount();
    expect(cancel).toHaveBeenCalledTimes(started);
  });

  it("cancels running animations when reduced motion turns on", () => {
    const cancel = vi.fn();
    proto.animate = vi.fn(() => ({ cancel }));
    let fire: () => void = () => {};
    const mq = {
      matches: false,
      addEventListener: (_: string, f: () => void) => (fire = f),
      removeEventListener: vi.fn(),
    };
    vi.stubGlobal("matchMedia", () => mq);
    const s = summarizeBonuses([bonus(1, 1_850_000)], Date.now());
    const { container, unmount } = render(<BonusHeroPlate summary={s} />);
    expect(cancel).not.toHaveBeenCalled();
    mq.matches = true;
    act(() => fire());
    expect(cancel).toHaveBeenCalled();
    expect(container.querySelectorAll('[style*="transform"]')).toHaveLength(0);
    unmount();
    expect(mq.removeEventListener).toHaveBeenCalled();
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
