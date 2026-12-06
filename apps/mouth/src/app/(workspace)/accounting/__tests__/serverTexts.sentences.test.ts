import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { accountingMessage } from "../_components/accountingMessages";
import inventory from "./serverTexts.fixture.json";
import pinned from "./serverTexts.sentences.json";

const FILE = path.join(
  process.cwd(),
  "src/app/(workspace)/accounting/__tests__/serverTexts.sentences.json",
);
const TEXTS = inventory as string[];

// Each text the backend can send, with the sentence she reads for it. The inventory test
// only checks that a text is not the generic sentence: a pattern broadened for a new text
// can take an older text's own sentence away and no case notices. Here that older text
// changes its line. When a sentence is meant to change, regenerate and read the diff:
// UPDATE_SERVER_SENTENCES=1 npx vitest run <this file>
describe("each server text reads its own sentence", () => {
  it("the sentence of every text the backend can send is the one pinned", () => {
    const now = Object.fromEntries(
      TEXTS.map((text) => [text, accountingMessage(new Error(text))]),
    );
    if (process.env.UPDATE_SERVER_SENTENCES) {
      fs.writeFileSync(FILE, JSON.stringify(now, null, 1) + "\n");
    } else {
      expect(now).toEqual(pinned);
    }
  });

  it("pins every text of the inventory, and no other", () => {
    expect(Object.keys(pinned).sort()).toEqual([...TEXTS].sort());
  });
});
