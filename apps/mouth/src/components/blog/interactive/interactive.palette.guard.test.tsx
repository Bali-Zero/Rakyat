// COM-129: violet belongs to the Zantara widget alone. The interactive
// article blocks (journey map, comparison table, decision tree) still
// painted headers, badges and nodes with Tailwind purple. Same rule as
// TableOfContents.palette.guard.test.tsx: no violet/purple/fuchsia utility
// class may be emitted. The MDX colour key "purple" stays (articles use it);
// it now renders as brand copper.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { JourneyMap } from "./JourneyMap";

const ZANTARA_CLASS =
  /\b(?:[a-z-]+:)*[a-z]+-(violet|purple|fuchsia)-\d{2,3}\b/g;
const FILES = ["JourneyMap.tsx", "ComparisonTable.tsx", "DecisionTree.tsx"];

const read = (name: string) => readFileSync(join(__dirname, name), "utf8");

describe("interactive article blocks keep to the brand palette", () => {
  it.each(FILES)("%s emits no violet/purple/fuchsia class", (name) => {
    expect(read(name).match(ZANTARA_CLASS) ?? []).toEqual([]);
  });

  it("the purple colour key renders as copper in the table and the tree", () => {
    for (const name of ["ComparisonTable.tsx", "DecisionTree.tsx"]) {
      const purple = read(name)
        .split(/\n\s*purple: \{/)[1]
        ?.split("}")[0];
      expect(purple).toBeDefined();
      expect(purple).toContain("var(--r19-copper)");
    }
  });

  it("the journey map header renders without the Zantara hue", () => {
    const html = renderToStaticMarkup(
      <JourneyMap
        title="T"
        steps={[{ id: "a", title: "First", description: "Do it" }]}
      />,
    );
    expect(html.match(ZANTARA_CLASS) ?? []).toEqual([]);
    expect(html).toContain("var(--r19-copper)");
  });

  it("positive control: the rule catches the classes it was written for", () => {
    for (const old of [
      "from-purple-500/10",
      "bg-purple-500/20 text-purple-400",
      "hover:bg-violet-500",
      "to-fuchsia-500",
    ])
      expect(old.match(ZANTARA_CLASS)?.length).toBeGreaterThan(0);
    expect("purple: {".match(ZANTARA_CLASS)).toBeNull();
  });
});
