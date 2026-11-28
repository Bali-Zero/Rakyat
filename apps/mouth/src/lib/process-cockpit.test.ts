import { afterEach, describe, expect, it, vi } from "vitest";
import { processCockpitMode, showProcessCockpit } from "./process-cockpit";

describe("process cockpit mode", () => {
  afterEach(() => vi.unstubAllEnvs());

  it.each([
    [undefined, "off"],
    ["", "off"],
    [" unknown ", "off"],
    [" PREVIEW ", "preview"],
    ["ADMIN", "admin"],
    ["all", "all"],
  ] as const)("normalizes %j to %s", (raw, expected) => {
    expect(processCockpitMode(raw)).toBe(expected);
  });

  it("reads the literal build-time environment variable", () => {
    vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", " PREVIEW ");
    expect(processCockpitMode()).toBe("preview");
  });

  it.each([
    ["off", false, false, false],
    ["off", true, true, false],
    ["preview", false, false, false],
    ["preview", false, true, false],
    ["preview", true, false, false],
    ["preview", true, true, true],
    ["admin", false, false, false],
    ["admin", false, true, false],
    ["admin", true, false, true],
    ["admin", true, true, true],
    ["all", false, false, true],
    ["all", true, true, true],
  ] as const)(
    "%s with admin=%s preview=%s is %s",
    (mode, isAdmin, preview, expected) => {
      expect(showProcessCockpit(mode, { isAdmin, preview })).toBe(expected);
    },
  );
});
