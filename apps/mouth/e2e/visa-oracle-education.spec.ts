import { startPublicVisaScenario as startVisaScenario } from "./visa-oracle-scenario";
import { expect, test } from "@playwright/test";
import {
  createInterviewSnapshot,
  flowReducer,
  initialFlowState,
} from "../src/app/(visa-oracle)/visa-oracle/_lib/flow";
import { translate } from "../src/app/(visa-oracle)/visa-oracle/_lib/i18n";
import { makeVisaOracleResponse } from "../src/app/(visa-oracle)/visa-oracle/_lib/visa-oracle-public-test-fixture";

const resumeKey = "visa-oracle:v2:resume:v1";

for (const language of ["en", "id"] as const) {
  test(`student can resume and review both specialised programmes in ${language}`, async ({
    page,
    baseURL,
  }) => {
    const now = await startVisaScenario(page);
    const facts: Record<string, string> = {
      in_indonesia: "no",
      holds_stay_permit: "no",
      nationalities: "IT",
      birth_date: "1990-02-03",
      category: "study",
      trip_scope: "single",
      sponsor_category: "EDUCATION",
      study_level: "UNDERGRADUATE",
      study_admission_confirmed: "yes",
      study_sponsor_confirmed: "yes",
    };
    let state = flowReducer(initialFlowState(language), { type: "ADVANCE" });
    for (const [questionId, value] of Object.entries(facts)) {
      expect(state.history[state.history.length - 1]).toEqual({
        kind: "question",
        questionId,
      });
      state = flowReducer(state, {
        type: "ANSWER",
        questionId,
        value,
        today: now,
      });
    }
    const envelope = JSON.stringify({
      schemaVersion: 1,
      savedAtIso: now.toISOString(),
      expiresAtIso: new Date(+now + 7200000).toISOString(),
      snapshot: createInterviewSnapshot(state, now),
    });
    await page.addInitScript(
      ({ key, value }) => {
        if (!sessionStorage.getItem(key)) sessionStorage.setItem(key, value);
      },
      { key: resumeKey, value: envelope },
    );
    const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
    response.decision.candidates[0].product_code = "E30B";
    response.display.candidates[0].product_code = "E30B";
    const requests: string[] = [];
    await page.route("**/*", async (route) => {
      const request = route.request();
      if (new URL(request.url()).origin !== new URL(baseURL!).origin)
        return route.abort();
      if (new URL(request.url()).pathname === "/api/visa-oracle/evaluate") {
        requests.push(request.postData() ?? "");
        return route.fulfill({ json: response });
      }
      if (request.method() !== "GET" && request.method() !== "HEAD")
        return route.abort();
      return route.continue();
    });
    await page.goto(`/visa-oracle?lang=${language}`);
    const button = (name: string) =>
      page.getByRole("button", { name, exact: true });
    const heading = (name: string) =>
      page.getByRole("heading", { name, exact: true });
    await expect(
      heading(translate(language, "q.study_kek_campus")),
    ).toBeVisible();
    await button(translate(language, "q.boolean.yes")).click();
    await expect(
      heading(translate(language, "q.study_formal_exchange")),
    ).toBeVisible();
    await page.reload();
    await expect(
      heading(translate(language, "q.study_formal_exchange")),
    ).toBeVisible();
    await button(translate(language, "q.boolean.yes")).click();
    await page.getByRole("textbox", { name: /./ }).fill("365");
    await button(translate(language, "question.continue")).click();
    await page
      .getByRole("checkbox", {
        name: translate(language, "q.review_gate.item.none"),
      })
      .check();
    await button(translate(language, "confirmation.cta")).click();
    await button(translate(language, "confirmation.cta")).click();
    await expect(
      page.getByRole("heading", {
        level: 1,
        name: translate(language, "education.review"),
      }),
    ).toBeVisible();
    await expect(
      heading(translate(language, "education.e30e.title")),
    ).toBeVisible();
    await expect(
      heading(translate(language, "education.e30f.title")),
    ).toBeVisible();
    await expect(page.locator(".oracle-candidate-list")).toHaveCount(0);
    expect(requests).toHaveLength(1);
    expect(requests[0]).not.toMatch(/study_kek_campus|study_formal_exchange/);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
  });
}
