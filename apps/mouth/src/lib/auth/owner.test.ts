import { describe, expect, it } from "vitest";

import { isMarginReader, isOwner } from "./owner";

describe("isOwner", () => {
  it("accepts configured owner email addresses", () => {
    expect(isOwner("zero@balizero.com")).toBe(true);
    expect(isOwner("antonellosiano@balizero.com")).toBe(true);
  });

  it("normalizes casing and whitespace before checking owner access", () => {
    expect(isOwner("  ZERO@BALIZERO.COM ")).toBe(true);
  });

  it("rejects missing or non-owner email addresses", () => {
    expect(isOwner(null)).toBe(false);
    expect(isOwner(undefined)).toBe(false);
    expect(isOwner("team@balizero.com")).toBe(false);
  });
});

describe("isMarginReader", () => {
  it("is the owner and the accountant, and no other admin", () => {
    expect(isMarginReader("zero@balizero.com")).toBe(true);
    expect(isMarginReader(" Asya@BaliZero.com ")).toBe(true);
    expect(isMarginReader("subhi@balizero.com")).toBe(false);
    expect(isMarginReader("team@balizero.com")).toBe(false);
    expect(isMarginReader(null)).toBe(false);
  });
});
