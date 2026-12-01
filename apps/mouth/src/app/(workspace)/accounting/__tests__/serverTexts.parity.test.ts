import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { extractFromSource, extractServerTexts } from "./extractServerTexts";
import inventory from "./serverTexts.fixture.json";

const BACKEND = path.resolve(process.cwd(), "../backend-rag");
const FIXTURE = path.join(
  process.cwd(),
  "src/app/(workspace)/accounting/__tests__/serverTexts.fixture.json",
);

describe("the fixture of server texts equals what the backend sources can send", () => {
  it("parity (regenerate with UPDATE_SERVER_TEXTS=1 npx vitest run <this file>)", () => {
    const found = extractServerTexts(BACKEND);
    if (process.env.UPDATE_SERVER_TEXTS) {
      fs.writeFileSync(FIXTURE, JSON.stringify(found, null, 1) + "\n");
    } else {
      expect(found).toEqual(inventory);
    }
    expect(found.length).toBeGreaterThanOrEqual(151);
  });

  it("follows a constant and a local variable passed to an error call", () => {
    const src = [
      'MSG = "the first plain text"',
      "def f():",
      '    other = "the second plain text"',
      "    raise ReconcileError(MSG)",
      '    raise OutgoingError(409, other, "some_code")',
      '    raise HTTPException(status_code=500, detail="the third " "plain text")',
    ].join("\n");
    expect([...extractFromSource(src)].sort()).toEqual([
      "the first plain text",
      "the second plain text",
      "the third plain text",
    ]);
  });
});
