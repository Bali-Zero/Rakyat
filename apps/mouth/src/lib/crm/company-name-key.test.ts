import { describe, expect, it } from "vitest";
import { companyNameKey } from "./company-name-key";

// Cases mirror the backend rule (`company_names.py`) the invoice resolver uses.
describe("companyNameKey", () => {
  it.each([
    ["PT Stetsyuk Development Investment", "stetsyukdevelopmentinvestment"],
    ["Stetsyuk Development Investment", "stetsyukdevelopmentinvestment"],
    ["P.T. Bayu Bali Nol", "bayubalinol"],
    ["CV. Maju Jaya", "majujaya"],
    ["PT Bank Rakyat Tbk", "bankrakyat"],
    ["PTB Bayu", "ptbbayu"],
    ["Bayu Tbkx", "bayutbkx"],
    ["Bayu CV", "bayucv"],
    ["  --PT  ", ""],
    ["", ""],
  ])("%j -> %j", (name, key) => {
    expect(companyNameKey(name)).toBe(key);
  });

  it("is empty for null and undefined", () => {
    expect(companyNameKey(null)).toBe("");
    expect(companyNameKey(undefined)).toBe("");
  });
});
