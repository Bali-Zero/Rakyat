import { describe, expect, it } from "vitest";
import { ApiError } from "../error-handler";
import { companyIdentifierInUse } from "./duplicate-company-name";

const refused = (detail: unknown) => new ApiError("x", 409, { detail });

describe("companyIdentifierInUse", () => {
  it.each([
    ["nib", "NIB"],
    ["npwp_company", "NPWP"],
  ] as const)("reads duplicate_%s", (field, label) => {
    expect(
      companyIdentifierInUse(
        refused({
          error: `duplicate_${field}`,
          field,
          message: `This ${label} is already used by company #8.`,
          existing_company_id: 8,
        }),
      ),
    ).toEqual({
      companyId: 8,
      field,
      message: `This ${label} is already used by company #8.`,
    });
  });

  it.each([
    refused({
      error: "duplicate_nib",
      field: "nib",
      existing_company_id: null,
    }),
    refused({ error: "duplicate_nib", field: "nib", existing_company_id: "8" }),
    refused({
      error: "duplicate_nib",
      field: "npwp_company",
      existing_company_id: 8,
    }),
    refused({
      error: "duplicate_email",
      field: "email",
      existing_company_id: 8,
    }),
    refused({ error: "possible_duplicate_name", existing_company_ids: [8] }),
    refused("a string"),
    new Error("network"),
    null,
  ])("gives null for any other error (%#)", (error) => {
    expect(companyIdentifierInUse(error)).toBeNull();
  });
});
