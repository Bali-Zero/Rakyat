import { describe, expect, it } from "vitest";
import {
  legacyProfileFields,
  readableSystemContent,
} from "./legacy-profile-event";

describe("legacy profile notification (pre-DAI-217)", () => {
  it("turns the old raw-key line into the system label", () => {
    expect(
      readableSystemContent("Your profile has been updated: status."),
    ).toBe("Profile updated: Status.");
    expect(
      readableSystemContent(
        "Your profile has been updated: visa expiry, passport number.",
      ),
    ).toBe("Profile updated: Visa expiry, Passport number.");
  });

  it("drops the cut-off last key of a truncated timeline line", () => {
    expect(
      legacyProfileFields(
        "Your profile has been updated: passport number, passport expiry, visa type, visa expiry, address, ci...",
      ),
    ).toEqual([
      "Passport number",
      "Passport expiry",
      "Visa type",
      "Visa expiry",
      "Address",
    ]);
  });

  it("never invents a label for an unknown key", () => {
    expect(
      readableSystemContent("Your profile has been updated: shoe size."),
    ).toBe("Profile updated.");
  });

  it.each([
    "Your profile has been updated. Status: Active.",
    "Your profile has been updated. Passport number updated.",
    "We received your passport scan.",
  ])("leaves the current text unchanged: %s", (text) => {
    expect(readableSystemContent(text)).toBe(text);
    expect(legacyProfileFields(text)).toBeNull();
  });
});
