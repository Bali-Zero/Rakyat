import { describe, expect, it } from "vitest";
import * as layout from "../layout";

describe("agent margin route", () => {
  it("is rendered per request, never prerendered into a static payload", () => {
    expect(layout.dynamic).toBe("force-dynamic");
  });
});
