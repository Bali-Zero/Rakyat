import { render, screen } from "@testing-library/react";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { BZ_SESSION_COOKIE } from "@balizero/core/auth";

import { INTERNAL_ACCESS_COOKIE } from "@/app/(visa-oracle)/visa-oracle/_lib/internal-access";
import { COOKIE as TAX_INTERVIEW_COOKIE } from "@/app/(assessment)/tax_interview/_server/access";
import { ASSESSMENT_COOKIE } from "@/app/api/assessment/_access";
import { PENDING_COOKIE } from "@/app/visa/voa/auth/contract";
import { VOA_LOCALE_COOKIE } from "@/app/visa/voa/voa-locale";

import CookiePage from "./page";

const SRC = join(process.cwd(), "src");
const CORE = join(process.cwd(), "../../packages/core");

/** The files that write a cookie: a new one must be told on the page, and then added here. */
const WRITERS = [
  "app/api/assessment/_access.ts",
  "app/api/auth/login/route.ts",
  "app/api/tax-interview/unlock/route.ts",
  "app/api/visa-oracle-unlock/route.ts",
  "app/visa/voa/auth/contract.ts",
  "app/visa/voa/auth/route.ts",
  "app/visa/voa/useVoaLocale.ts",
  "hooks/useLanguage.ts",
  "session-bridge.ts",
];

const writers = (root: string) =>
  (readdirSync(root, { recursive: true }) as string[]).filter(
    (file) =>
      /\.tsx?$/.test(file) &&
      !/\.test\.|\.generated\.|node_modules|__tests__/.test(file) &&
      /document\.cookie\s*=[^=]|Max-Age=|cookies(\(\))?\)?\.set\(/.test(
        readFileSync(join(root, file), "utf8"),
      ),
  );

describe("the cookie page", () => {
  it.each([
    BZ_SESSION_COOKIE,
    PENDING_COOKIE,
    VOA_LOCALE_COOKIE,
    ASSESSMENT_COOKIE,
    TAX_INTERVIEW_COOKIE,
    INTERNAL_ACCESS_COOKIE,
    "bz_lang",
    "nz_access_token",
    "nz_csrf_token",
    "garuda_session",
    "garuda_result_session",
    "_ga",
  ])("names %s", (name) => {
    render(<CookiePage />);
    expect(
      screen
        .getAllByRole("row")
        .filter((row) =>
          row
            .querySelector("td span")
            ?.textContent?.split(" / ")
            .includes(name),
        ),
    ).toHaveLength(1);
  });

  it("knows every file that writes a cookie", () => {
    expect([...writers(SRC), ...writers(join(CORE, "auth"))].sort()).toEqual(
      WRITERS,
    );
  });
});
