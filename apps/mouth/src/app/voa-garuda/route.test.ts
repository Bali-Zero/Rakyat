import { expect, it } from "vitest";
import { GET } from "./route";

it("keeps the locale and campaign on the gated public VOA journey", () => {
  const response = GET(
    new Request("https://example.invalid/voa-garuda?lang=id&utm_source=travel"),
  );
  expect(response.status).toBe(308);
  expect(response.headers.get("location")).toBe(
    "/visa/voa?lang=id&utm_source=travel",
  );
});
