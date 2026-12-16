import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";

import {
  CASE_STARTS_NOTE,
  CASE_STAYS_NOTE,
  LINK_STARTS_NOTE,
  LINK_WAITS_NOTE,
} from "../_components/accountingMessages";

/**
 * What a confirmation does to a case is said in her words: the case starts, or keeps waiting.
 * The names of the stages of the case board ("Sending Invoice", "On Process" and the others) are
 * the team's pipeline words; she does not need them to decide. This parses every screen file of
 * the route, at any depth, its tests left out, and fails on a stage name in what a screen can
 * show: its strings, templates and JSX text. Comments are not read, whatever they hold.
 */
const ROOT = join(process.cwd(), "src/app/(workspace)/accounting");
const SCREENS = (readdirSync(ROOT, { recursive: true }) as string[])
  .filter(
    (name) =>
      /\.tsx?$/.test(name) && !name.split(/[\\/]/).includes("__tests__"),
  )
  .map((name) => join(ROOT, name));

/** The text of every string, template part and JSX text of a source, in order. */
const sentences = (source: string, fileName = "screen.tsx") => {
  const file = ts.createSourceFile(
    fileName,
    source,
    ts.ScriptTarget.Latest,
    false,
    fileName.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
  );
  const texts: string[] = [];
  const visit = (node: ts.Node) => {
    if (
      ts.isStringLiteral(node) ||
      ts.isNoSubstitutionTemplateLiteral(node) ||
      ts.isTemplateHead(node) ||
      ts.isTemplateMiddle(node) ||
      ts.isTemplateTail(node) ||
      ts.isJsxText(node)
    ) {
      texts.push(node.text);
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return texts.join(" ");
};

/** The stage labels of the case board that are not plain words (STATUS_LABELS in lib/api/crm/state-machine.ts), in any case. */
const STAGE = /\b(?:Sending Invoice|On Process|Waiting Documents?)\b/gi;

const named = (source: string, fileName?: string) =>
  [...sentences(source, fileName).replace(/\s+/g, " ").matchAll(STAGE)].map(
    (m) => m[0],
  );

describe("the accounting screens say what happens to a case without its stage name", () => {
  it("the two case notes say starts or keeps waiting", () => {
    expect(CASE_STARTS_NOTE).toBe("A case waiting for this payment starts.");
    expect(CASE_STAYS_NOTE).toBe(
      "The case keeps waiting. Choose Yes to start it and send emails now. Accounting can start a fully settled case later from its page without emailing anyone.",
    );
  });

  it("the two link notes say starts or keeps waiting, word for word", () => {
    expect(LINK_STARTS_NOTE).toBe(
      "Links this transfer to the payment already recorded on the invoice. The invoice is then fully paid, so the case waiting for it starts. You can undo the link from Done today; the case stays started.",
    );
    expect(LINK_WAITS_NOTE).toBe(
      "Links this transfer to the payment already recorded on the invoice. The case keeps waiting. Choose Yes to start it and send emails now. Accounting can start it later from its page without emailing anyone. You can undo the link from Done today.",
    );
  });

  it("no sentence on a screen names a stage of the case board", () => {
    expect(SCREENS.length).toBeGreaterThan(20);
    for (const file of ["page.tsx", "error.tsx", "loading.tsx"]) {
      expect(SCREENS).toContain(join(ROOT, file));
    }
    expect(SCREENS).toContain(join(ROOT, "_components", "PaymentReview.tsx"));
    expect(SCREENS).toContain(
      join(ROOT, "_components", "accountingMessages.ts"),
    );
    expect(SCREENS.filter((path) => path.includes("__tests__"))).toEqual([]);
    const found = SCREENS.flatMap((path) =>
      named(readFileSync(path, "utf8"), path).map(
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

  it("a comment mark inside a string hides no sentence, and JSX is read", () => {
    expect(
      named('const a = "a/*b"; const b = "On Process"; /* c */'),
    ).toHaveLength(1);
    expect(named('const note = "see it // On Process";')).toHaveLength(1);
    expect(named("const n = `${count} cases On Process`;")).toHaveLength(1);
    expect(named("const p = <p>Waiting Documents</p>;")).toHaveLength(1);
    expect(named('const b = <Button title="Sending Invoice" />;')).toHaveLength(
      1,
    );
    expect(named("const p = <p>{/* On Process */}Paid</p>;")).toEqual([]);
  });
});
