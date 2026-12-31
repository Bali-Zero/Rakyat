import { expect, type Page, type Request } from "@playwright/test";
import { translate } from "../src/app/(visa-oracle)/visa-oracle/_lib/i18n";
import { TEST_NOW } from "../src/app/(visa-oracle)/visa-oracle/_lib/visa-oracle-test-fixture";
import { TEST_NOW as PUBLIC_NOW } from "../src/app/(visa-oracle)/visa-oracle/_lib/visa-oracle-public-test-fixture";

// When rendering a recorded assessment, all clocks must describe the same
// consultation. Use a fresh Date for reducer calls, storage and browser time.
// Keep the default clock for unrelated history and navigation checks.
export const scenarioDate = () => new Date(TEST_NOW);

export const publicScenarioDate = () => new Date(PUBLIC_NOW);

export function startPublicVisaScenario(page: Page) {
  return startVisaScenario(page, publicScenarioDate());
}

export async function startVisaScenario(page: Page, at = scenarioDate()) {
  await page.clock.setFixedTime(at);
  return at;
}

// Listen before navigation so hydration cannot silently evaluate a saved draft.
export async function resumeAndConfirm(
  page: Page,
  navigation: "open" | "reload" = "open",
) {
  const isEvaluation = (request: Request) =>
    request.method() === "POST" &&
    new URL(request.url()).pathname === "/api/visa-oracle/evaluate";
  let earlyPosts = 0;
  const observe = (request: Request) => {
    if (isEvaluation(request)) earlyPosts++;
  };
  const review = page.locator(".oracle-question");
  const confirm = review.getByRole("button", {
    name: translate("en", "confirmation.cta"),
    exact: true,
  });
  page.on("request", observe);
  try {
    if (navigation === "reload") await page.reload();
    else await page.goto("/visa-oracle");

    await expect(
      review.getByRole("heading", {
        name: translate("en", "confirmation.title"),
        exact: true,
      }),
    ).toBeVisible();
    await expect(page.locator(".oracle-verdict-card")).toHaveCount(0);
    await expect(confirm).toBeEnabled();
    expect(earlyPosts).toBe(0);
  } finally {
    page.off("request", observe);
  }
  const [submitted] = await Promise.all([
    page.waitForRequest(isEvaluation),
    confirm.click(),
  ]);
  return submitted;
}
