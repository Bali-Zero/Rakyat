import { describe, expect, it } from "vitest";
import { formatIDRCompact } from "@balizero/core/utils";

import { formatPrice } from "./mapHelpers";

describe("formatPrice", () => {
  it("returns a dash for a missing or zero price", () => {
    expect(formatPrice(0)).toBe("—");
    expect(formatPrice(undefined as unknown as number)).toBe("—");
  });

  it("uses the shared jt short form", () => {
    expect(formatPrice(50_000_000)).toBe(`${formatIDRCompact(50_000_000)} / are`);
    expect(formatPrice(50_000_000)).toContain("jt");
  });

  it("uses miliar, never B or M", () => {
    const out = formatPrice(1_250_000_000);
    expect(out).toContain("miliar");
    expect(out).not.toMatch(/\d[MB]\b|\bB \/|\bM \//);
  });
});
