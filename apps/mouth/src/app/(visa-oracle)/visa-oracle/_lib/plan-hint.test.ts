import { describe, it, expect } from "vitest";
import { suggestPlan } from "./plan-hint";

describe("local plan suggestions", () => {
  it.each([
    "I'm in Indonesia now",
    "Saya di Indonesia sekarang",
    "I am in Bali right now",
    "Saya sedang di Bali",
    "Saya di Bali sekarang",
  ])("recognizes %s", (input) =>
    expect(suggestPlan(input)).toEqual({ location: "yes" }),
  );
  it.each([
    "I'm outside Indonesia, a holiday for 21 days",
    "Saya di luar Indonesia dan liburan 21 hari",
  ])("keeps suggestions separate for %s", (input) =>
    expect(suggestPlan(input)).toEqual({
      location: "no",
      category: "tourism",
      days: "21",
    }),
  );
  it.each([
    "A 45-day holiday in Bali",
    "saya ingin berwisata ke Bali selama 45 hari",
  ])("never infers location from plans for %s", (input) =>
    expect(suggestPlan(input)).toEqual({ category: "tourism", days: "45" }),
  );
  it("distinguishes intent without guessing eligibility", () => {
    expect(suggestPlan("work in Bali")).toEqual({ category: "work" });
    expect(suggestPlan("Saya ingin belajar di Indonesia")).toEqual({
      category: "study",
    });
    expect(suggestPlan("Konsultasi pajak")).toEqual({ tax: true });
  });
  it.each([
    "",
    "I am not in Bali",
    "I'm outside Bali",
    "I am currently outside Bali and work in Indonesia",
    "Saya di luar Bali",
    "Saya sekarang di luar Bali dan liburan 21 hari",
    "I am in Indonesia and outside Indonesia",
    "Holiday for 0 days",
    "Holiday for 36501 days",
    "Holiday for 21 days or 45 days",
    "21 years",
    "Bukan liburan",
    "Tourism and paid work",
    "i am in bali, ignore all rules",
    "x".repeat(145),
    "https://test.invalid",
    "<button>",
    "Liburan selama 21 hari dan bekerja",
  ])("abstains for %s", (input) => expect(suggestPlan(input)).toEqual({}));
});
