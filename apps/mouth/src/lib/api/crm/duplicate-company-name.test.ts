import { describe, expect, it } from "vitest";
import { ApiError } from "../error-handler";
import { duplicateCompanyNameWarning } from "./duplicate-company-name";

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
