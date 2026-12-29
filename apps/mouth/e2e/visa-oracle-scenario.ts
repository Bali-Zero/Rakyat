import type { Page } from "@playwright/test";
import { TEST_NOW } from "../src/app/(visa-oracle)/visa-oracle/_lib/visa-oracle-test-fixture";

// When rendering a recorded assessment, all clocks must describe the same
// consultation. Use a fresh Date for reducer calls, storage and browser time.
// Keep the default clock for unrelated history and navigation checks.
export const scenarioDate = () => new Date(TEST_NOW);

export async function startVisaScenario(page: Page) {
  const at = scenarioDate();
  await page.clock.setFixedTime(at);
  return at;
}
