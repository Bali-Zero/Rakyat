import { describe, expect, it } from "vitest";
import { createPracticeSchema, flattenErrors } from "./crm.schemas";

const base = { client_id: 7, practice_type_code: "other_custom" };

describe("createPracticeSchema, the service name of a Custom practice", () => {
  it.each([[undefined], [""], ["   "], ["ab"], ["  ab  "]])(
    "refuses a Custom practice whose name is %j",
    (title) => {
      const result = createPracticeSchema.safeParse({ ...base, title });
      expect(result.success).toBe(false);
      if (!result.success)
        expect(flattenErrors(result.error).title).toBe(
          "Enter the name of the service",
        );
    },
  );

  it("accepts 3 and 120 characters, trimmed", () => {
    const three = createPracticeSchema.parse({ ...base, title: " abc " });
    expect(three.title).toBe("abc");
    expect(
      createPracticeSchema.parse({ ...base, title: "x".repeat(120) }).title,
    ).toHaveLength(120);
  });

  it("refuses 121 characters with its own message", () => {
    const result = createPracticeSchema.safeParse({
      ...base,
      title: "x".repeat(121),
    });
    expect(result.success).toBe(false);
    if (!result.success)
      expect(flattenErrors(result.error).title).toBe(
        "Service name is too long",
      );
  });

  it("asks for no name for another service", () => {
    const result = createPracticeSchema.safeParse({
      client_id: 7,
      practice_type_code: "zz_plain",
    });
    expect(result.success).toBe(true);
    if (result.success) expect(result.data.title).toBeUndefined();
  });
});
