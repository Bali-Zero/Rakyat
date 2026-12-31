import { describe, expect, it } from "vitest";
import * as layout from "../layout";

describe("prices and splits route", () => {
  it("is rendered per request, never prerendered into a static payload", () => {
    expect(layout.dynamic).toBe("force-dynamic");
  });
});
