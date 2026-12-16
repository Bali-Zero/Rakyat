import { describe, expect, it } from "vitest";
import * as layout from "./layout";

describe("monthly impact route", () => {
  it("is rendered per request and never published as a static payload", () => {
    expect(layout.dynamic).toBe("force-dynamic");
  });
});
