import { render, screen } from "@testing-library/react";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { BZ_SESSION_COOKIE } from "@balizero/core/auth";

import { INTERNAL_ACCESS_COOKIE } from "@/app/(visa-oracle)/visa-oracle/_lib/internal-access";
import { COOKIE as TAX_INTERVIEW_COOKIE } from "@/app/(assessment)/tax_interview/_server/access";
import { ASSESSMENT_COOKIE } from "@/app/api/assessment/_access";
import { classifyTwoSegmentPath } from "@/lib/blog/two-segment-gate";
import { isR19Route } from "@/components/r19/routePolicy";
import { CookiePolicy } from "@/components/privacy/cookies/CookiePolicy";
import { COOKIE_TEXTS, cookiesPath } from "@/components/privacy/cookies/texts";
import { POLICIES, policyPath } from "@/components/privacy/policy";
import { LOCALE_NAMES, LOCALES } from "@/i18n/types";
import { PENDING_COOKIE } from "@/app/visa/voa/auth/contract";
import { VOA_LOCALE_COOKIE } from "@/app/visa/voa/voa-locale";

import CookiePage, { metadata as en } from "./page";
import { metadata as fr } from "../fr/cookies/page";
import { metadata as id } from "../id/cookies/page";
import { metadata as it_ } from "../it/cookies/page";
import { metadata as ru } from "../ru/cookies/page";

const METADATA = { en, id, it: it_, ru, fr };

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
            .querySelector("th span")
            ?.textContent?.split(" / ")
            .includes(name),
        ),
    ).toHaveLength(1);
  });

  it.each(LOCALES)("is the same page in %s", (locale) => {
    const { container } = render(<CookiePolicy locale={locale} />);
    expect(container.firstElementChild).toHaveAttribute("lang", locale);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      COOKIE_TEXTS[locale].title,
    );
    // The times are the same numbers, and each row says its own.
    const numbers = (text: string) => text.match(/\d+/g);
    Object.entries(COOKIE_TEXTS[locale].about).forEach(([name, [lifetime]]) =>
      expect(numbers(lifetime), name).toEqual(
        numbers(
          COOKIE_TEXTS.en.about[name as keyof typeof COOKIE_TEXTS.en.about][0],
        ),
      ),
    );
    // The two pages send the reader to each other in the same language.
    expect(container.querySelector(`a[href="${policyPath(locale)}"]`)).not.toBe(
      null,
    );
    expect(JSON.stringify(POLICIES[locale])).toContain(
      `](${cookiesPath(locale)})`,
    );
    for (const other of LOCALES)
      expect(
        screen.getByRole("link", { name: LOCALE_NAMES[other] }),
      ).toHaveAttribute("href", cookiesPath(other));
    expect(container.textContent).not.toMatch(/\]\(/);
    expect(classifyTwoSegmentPath(cookiesPath(locale))).toBe("pass");
    expect(isR19Route(cookiesPath(locale))).toBe(true);
  });

  it.each(LOCALES)("gives its own title, words and address in %s", (locale) => {
    const { title, description } = COOKIE_TEXTS[locale];
    expect(METADATA[locale]).toMatchObject({
      title,
      description,
      alternates: {
        canonical: `https://balizero.com${cookiesPath(locale)}`,
      },
      openGraph: {
        title: `${title} | Bali Zero`,
        description,
        url: `https://balizero.com${cookiesPath(locale)}`,
        locale: expect.stringMatching(new RegExp(`^${locale}_`)),
      },
      robots: { index: false, follow: false },
    });
  });

  it("says what a sign-in and an unfinished interview leave in the browser", () => {
    const { container } = render(<CookiePage />);
    expect(container).toHaveTextContent(
      "the answers you give to our visa tools, and those of a job interview you have not finished. If you sign in, your browser also holds your sign-in and the name and email of your account, until you sign out, or until our pages remove them after the sign-in has expired.",
    );
  });

  it("knows every file that writes a cookie", () => {
    expect([...writers(SRC), ...writers(join(CORE, "auth"))].sort()).toEqual(
      WRITERS,
    );
  });
});
