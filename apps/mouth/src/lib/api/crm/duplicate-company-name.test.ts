import { describe, expect, it } from "vitest";
import { ApiError } from "../error-handler";
import {
  duplicateCompanyIds,
  duplicateCompanyNameWarning,
} from "./duplicate-company-name";

const refused = (detail: unknown) => new ApiError("x", 409, { detail });

describe("duplicateCompanyNameWarning", () => {
  it.each(["possible_duplicate_name", "possible_duplicate_company_name"])(
    "reads %s and says how to go on",
    (error) => {
      expect(
        duplicateCompanyNameWarning(
          refused({ error, message: "Exists (#8)." }),
        ),
      ).toBe("Exists (#8). Submit again to create it anyway.");
    },
  );

  it.each([
    refused({ error: "duplicate_nib", message: "used" }),
    refused("a string"),
    refused(undefined),
    new Error("network"),
    null,
  ])("leaves every other error to the caller (%#)", (error) => {
    expect(duplicateCompanyNameWarning(error)).toBeNull();
  });
});

describe("duplicateCompanyIds", () => {
  it("reads the ids of the same-name warning", () => {
    expect(
      duplicateCompanyIds(
        refused({
          error: "possible_duplicate_name",
          message: "Exists.",
          existing_company_ids: [3, "x", 9],
        }),
      ),
    ).toEqual([3, 9]);
  });

  it("gives none for any other error", () => {
    expect(
      duplicateCompanyIds(
        refused({ error: "duplicate_nib", existing_company_ids: [8] }),
      ),
    ).toEqual([]);
    expect(duplicateCompanyIds(new Error("network"))).toEqual([]);
  });
});
