import { describe, expect, it } from "vitest";

import nextConfig from "../../next.config";

describe("the old recovery screens lead to the one door", () => {
  it.each(["/portal/magic-link", "/portal/forgot-password"])(
    "%s redirects to the sign-in screen",
    async (source) => {
      const redirects = await nextConfig.redirects!();
      expect(redirects.filter((r) => r.source === source)).toEqual([
        {
          source,
          destination: "/portal/login-upgraded",
          permanent: true,
        },
      ]);
    },
  );
});
