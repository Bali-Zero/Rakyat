import { describe, expect, it } from "vitest";
import { isCustomPractice, practiceHeading } from "./practice-heading";

const custom = {
  practice_type_code: "other_custom",
  practice_type_name: "Custom",
};

describe("practiceHeading", () => {
  it("is the type name, a middle dot and the trimmed title for a Custom practice", () => {
    expect(practiceHeading({ ...custom, title: "  Example service  " })).toBe(
      "Custom · Example service",
    );
  });

  it("falls back to Custom when the type name is missing", () => {
    expect(
      practiceHeading({ practice_type_code: "other_custom", title: "Example" }),
    ).toBe("Custom · Example");
  });

  it.each([[null], [undefined], [""], ["   "]])(
    "is null for a Custom practice whose title is %j",
    (title) => {
      expect(practiceHeading({ ...custom, title })).toBeNull();
    },
  );

  it("is null for another type even with a title", () => {
    expect(
      practiceHeading({
        practice_type_code: "kitas_application",
        practice_type_name: "Investor KITAS",
        title: "Example",
      }),
    ).toBeNull();
    expect(practiceHeading({ title: "Example" })).toBeNull();
  });

  it("knows a Custom practice by the code of its type", () => {
    expect(isCustomPractice(custom)).toBe(true);
    expect(isCustomPractice({ practice_type_code: "x" })).toBe(false);
    expect(isCustomPractice({})).toBe(false);
  });
});
