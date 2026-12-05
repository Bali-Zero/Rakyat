import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * The list of transfers still to be matched has one name on the page: the tab says "To do" and
 * the sentences say "your to-do list". "Inbox" is the code's own word for it and stays in the
 * code: in names, test ids, comments and log lines. This reads the screens' source and fails on
 * a sentence that would show her the other word.
 */
const ROOT = join(process.cwd(), "src/app/(workspace)/accounting");
const SCREENS = [
  join(ROOT, "page.tsx"),
  ...readdirSync(join(ROOT, "_components"))
    .filter((name) => /\.tsx?$/.test(name))
    .map((name) => join(ROOT, "_components", name)),
];

/** The source without its comments: a comment may say "the inbox", she never reads it. */
const withoutComments = (source: string) =>
  source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`])\/\/.*$/gm, "$1");

/** "inbox" as a word of a sentence: after an article or a describing word, in any case. */
const SAID_INSIDE = /\b(?:the|your|this|an|reconciliation|loading)\s+inbox\b/gi;
/** "Inbox" opening a sentence or standing as a title: the capital tells it from a test id. */
const SAID_FIRST = /["'`>]\s*Inbox\b(?![-\w])/g;

const said = (source: string) => {
  const text = withoutComments(source).replace(/\s+/g, " ");
  return [...text.matchAll(SAID_INSIDE), ...text.matchAll(SAID_FIRST)].map((m) => m[0]);
};

describe("the accounting screens call the list of work by one name", () => {
  it("no sentence on a screen says inbox", () => {
    expect(SCREENS.length).toBeGreaterThan(20);
    const found = SCREENS.flatMap((path) =>
      said(readFileSync(path, "utf8")).map((words) => `${path.slice(ROOT.length + 1)}: ${words}`),
    );
    expect(found).toEqual([]);
  });

  it("the check reads sentences, and leaves the code's own names alone", () => {
    // guilt: the sentences as they were
    expect(said('what: "The transfer goes back to the inbox. No money moves.",')).toHaveLength(1);
    expect(said("<Loader2 /> Loading inbox…")).toHaveLength(1);
    expect(said('error("Failed to load reconciliation inbox", "Please try again");')).toHaveLength(1);
    expect(said("nothing stays in the\n                    inbox.")).toHaveLength(1);
    expect(said("<h2>Inbox</h2>")).toHaveLength(1);
    expect(said('title="Inbox is empty"')).toHaveLength(1);
    // innocence: names, test ids, log lines and comments
    expect(said("import { ReconciliationInbox } from \"./ReconciliationInbox\";")).toEqual([]);
    expect(said("const INBOX_LIMIT = 1000; onRetryInbox={() => void load()}")).toEqual([]);
    expect(said("data-testid={`inbox-row-${item.txn_id}`} data-testid=\"inbox-excess\"")).toEqual([]);
    expect(said('logger.error("accounting inbox load failed", {}, err as Error);')).toEqual([]);
    expect(said("// the transfer goes back to the inbox\n/** Bumped by the inbox after a write. */")).toEqual([]);
    expect(said('"The transfer goes back to your to-do list. No money moves."')).toEqual([]);
  });
});
