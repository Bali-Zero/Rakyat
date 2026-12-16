import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { formatIDR, formatIDRCompact } from "@balizero/core/utils";

import { JourneyMap, type JourneyStep } from "./JourneyMap";

function text(html: string): string {
  return html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
}

const plain: JourneyStep[] = [
  { id: "a", title: "First", description: "Do the first thing" },
  { id: "b", title: "Second", description: "Do the second thing" },
];

describe("JourneyMap total time", () => {
  const render = (steps: JourneyStep[], estimatedTotal?: string) =>
    text(
      renderToStaticMarkup(
        <JourneyMap title="T" steps={steps} estimatedTotal={estimatedTotal} />,
      ),
    );

  it("shows no total when no step has a number of days", () => {
    expect(render(plain)).not.toContain("days");
    expect(render([{ ...plain[0], duration: "Depends" }])).not.toContain(
      "~0 days",
    );
  });

  it("shows the sum of the days, or the total the page gives", () => {
    const steps: JourneyStep[] = [
      { ...plain[0], duration: 2 },
      { ...plain[1], duration: 3 },
    ];
    expect(render(steps)).toContain("~5 days");
    expect(render(plain, "1-2 weeks")).toContain("1-2 weeks");
  });
});

describe("JourneyMap amounts", () => {
  it("shows no cost chip when no cost is given", () => {
    const html = renderToStaticMarkup(<JourneyMap title="T" steps={plain} />);
    expect(text(html)).not.toContain("Rp");
    expect(text(html)).toContain("2 steps");
  });

  it("formats numeric costs as full total and compact steps", () => {
    const steps: JourneyStep[] = [
      { ...plain[0], cost: 1_500_000 },
      { ...plain[1], cost: 2_000_000 },
    ];
    const html = renderToStaticMarkup(<JourneyMap title="T" steps={steps} />);
    const t = text(html);
    expect(t).toContain(formatIDR(3_500_000).replace(/\u00a0/g, " "));
    expect(html).toContain(formatIDRCompact(1_500_000));
    expect(html).toContain(formatIDRCompact(2_000_000));
    expect(html).toContain("1,5\u00a0jt");
    expect(t).not.toMatch(/\d(?:[.,]\d)?M\b/);
  });

  it("shows the full form under a million", () => {
    const steps: JourneyStep[] = [{ ...plain[0], cost: 800_000 }];
    const html = renderToStaticMarkup(<JourneyMap title="T" steps={steps} />);
    expect(html).toContain("Rp\u00a0800.000");
  });

  it("shows a string totalCost as given", () => {
    const html = renderToStaticMarkup(
      <JourneyMap title="T" steps={plain} totalCost="IDR 10-15 jt" />,
    );
    expect(text(html)).toContain("IDR 10-15 jt");
  });

  it("renders no cost chip for a numeric step cost of 0", () => {
    const steps: JourneyStep[] = [{ ...plain[0], cost: 0 }];
    const html = renderToStaticMarkup(<JourneyMap title="T" steps={steps} />);
    expect(text(html)).not.toMatch(/(^|\s)0(\s|$)/);
    expect(text(html)).not.toContain("Rp");
  });
});
