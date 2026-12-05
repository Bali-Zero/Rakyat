import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import {
  CASE_STARTS_NOTE,
  CASE_STAYS_NOTE,
} from "../_components/accountingMessages";

/**
 * What a confirmation does to a case is said in her words: the case starts, or keeps waiting.
 * The names of the stages of the case board ("Sending Invoice", "On Process" and the others) are
 * the team's pipeline words; she does not need them to decide. This reads the source of every
 * screen file of the route, at any depth, its tests left out, and fails on a stage name in a
 * sentence; comments may still name a stage.
 */
const ROOT = join(process.cwd(), "src/app/(workspace)/accounting");
const SCREENS = (readdirSync(ROOT, { recursive: true }) as string[])
  .filter(
    (name) =>
      /\.tsx?$/.test(name) && !name.split(/[\\/]/).includes("__tests__"),
  )
  .map((name) => join(ROOT, name));

const withoutComments = (source: string) =>
  source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`])\/\/.*$/gm, "$1");

/** The stage labels of the case board that are not plain words (STATUS_LABELS in lib/api/crm/state-machine.ts), in any case. */
const STAGE = /\b(?:Sending Invoice|On Process|Waiting Documents?)\b/gi;

const named = (source: string) =>
  [...withoutComments(source).replace(/\s+/g, " ").matchAll(STAGE)].map(
    (m) => m[0],
  );

describe("the accounting screens say what happens to a case without its stage name", () => {
  it("the two case notes say starts or keeps waiting", () => {
    expect(CASE_STARTS_NOTE).toBe("A case waiting for this payment starts.");
    expect(CASE_STAYS_NOTE).toBe(
      "A case waiting for this payment keeps waiting: to start it, choose Yes, which sends the emails.",
    );
  });

  it("no sentence on a screen names a stage of the case board", () => {
    expect(SCREENS.length).toBeGreaterThan(20);
    for (const file of ["page.tsx", "error.tsx", "loading.tsx"]) {
      expect(SCREENS).toContain(join(ROOT, file));
    }
    expect(SCREENS).toContain(join(ROOT, "_components", "PaymentReview.tsx"));
    expect(SCREENS.filter((path) => path.includes("__tests__"))).toEqual([]);
    const found = SCREENS.flatMap((path) =>
      named(readFileSync(path, "utf8")).map(
        (words) => `${path.slice(ROOT.length + 1)}: ${words}`,
      ),
    );
    expect(found).toEqual([]);
  });

  it("the check reads sentences, and leaves comments alone", () => {
    expect(
      named('"A case waiting for this payment moves to On Process."'),
    ).toHaveLength(1);
    expect(
      named('"stays in Sending Invoice: to start it, choose Yes"'),
    ).toHaveLength(1);
    expect(named("`Status: on process`")).toHaveLength(1);
    expect(
      named("// the case moves to On Process\n/** never Sending Invoice */"),
    ).toEqual([]);
    expect(named('const onProcess = status === "on_process";')).toEqual([]);
  });
});
