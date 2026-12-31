import { startPublicVisaScenario as startVisaScenario } from "./visa-oracle-scenario";
import { expect, test } from "@playwright/test";
import {
  createInterviewSnapshot,
  flowReducer,
  initialFlowState,
} from "../src/app/(visa-oracle)/visa-oracle/_lib/flow";
import { QUESTIONS } from "../src/app/(visa-oracle)/visa-oracle/_lib/tree";
import {
  translate,
  type I18nKey,
} from "../src/app/(visa-oracle)/visa-oracle/_lib/i18n";
import { makeVisaOracleResponse } from "../src/app/(visa-oracle)/visa-oracle/_lib/visa-oracle-public-test-fixture";

const cases = [
  {
    activity: "programme",
    paid: false,
    heading: "social.review.programme",
    detail: "social.review.letter_yes",
    links: 3,
  },
  {
    activity: "aid",
    paid: false,
    heading: "social.review.aid",
    detail: "social.review.letter_needed",
    links: 2,
  },
  {
    activity: "programme",
    paid: true,
    heading: "social.review.pay",
    detail: "social.review.local",
    links: 1,
  },
] as const;

for (const language of ["en", "id"] as const) {
  for (const profile of cases) {
    test(`social visits can reach ${profile.heading} in ${language}`, async ({
      page,
      baseURL,
    }, testInfo) => {
      const now = await startVisaScenario(page);
      let state = flowReducer(initialFlowState(language), {
        type: "ADVANCE",
        today: now,
      });
      for (const [questionId, value] of Object.entries({
        in_indonesia: "no",
        holds_stay_permit: "no",
        nationalities: "IT",
        birth_date: "1990-02-03",
      })) {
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
      await page.addInitScript((value) => {
        const key = "visa-oracle:v2:resume:v1";
        if (!sessionStorage.getItem(key)) sessionStorage.setItem(key, value);
      }, envelope);
      const response = makeVisaOracleResponse("NO_SUPPORTED_PATH");
      response.decision.no_path_reasons = [
        {
          code: "DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH",
          rule_ids: [],
          source_refs: [],
        },
      ];

      const requests: string[] = [];
      await page.route("**/*", async (route) => {
        const request = route.request();
        const url = new URL(request.url());
        if (url.origin !== new URL(baseURL!).origin) return route.abort();
        if (url.pathname === "/api/visa-oracle/evaluate") {
          requests.push(request.postData() ?? "");
          return route.fulfill({ json: response });
        }
        if (!["GET", "HEAD"].includes(request.method())) return route.abort();
        return route.continue();
      });
      await page.goto(`/visa-oracle?lang=${language}`);
      const button = (name: string) =>
        page.getByRole("button", { name, exact: true });
      const clickChoice = async (id: string, key: string) => {
        const q = QUESTIONS[id];
        await expect(
          page.getByRole("heading", {
            name: translate(language, q.i18nKey as I18nKey),
            exact: true,
          }),
        ).toBeVisible();
        await button(
          translate(
            language,
            q.options.find((o) => o.key === key)!.labelI18nKey as I18nKey,
          ),
        ).click();
      };
      const tile = page.locator('button[data-category="other"]');
      await expect(tile).toContainText(
        translate(language, "q.category.opt.other"),
      );
      await tile.click();
      await clickChoice("trip_scope", "single");
      await clickChoice("other_purpose", "volunteer");
      await clickChoice("social_activity", profile.activity);
      await clickChoice("other_paid_activity", profile.paid ? "yes" : "no");
      if (profile.paid) {
        await clickChoice("social_payment_source", "indonesia");
        await clickChoice("sponsor_category", "INDIVIDUAL");
        await clickChoice("sponsor_diplomatic_household", "no");
        await clickChoice("work_payer", "yes");
        await clickChoice("work_sponsor_confirmed", "yes");
      } else {
        await clickChoice("social_filing_sponsor", "yes");
        await expect(
          page.getByRole("heading", {
            name: translate(language, "q.social_activity_letter"),
          }),
        ).toBeVisible();
        await page.reload();
        await clickChoice(
          "social_activity_letter",
          profile.activity === "programme" ? "yes" : "no",
        );
      }
      await page.getByRole("textbox", { name: /./ }).fill("30");
      await button(translate(language, "question.continue")).click();
      await clickChoice("entry_pattern", "SINGLE");
      await page
        .getByRole("checkbox", {
          name: translate(language, "q.review_gate.item.none"),
        })
        .check();
      await button(translate(language, "confirmation.cta")).click();
      await button(translate(language, "confirmation.cta")).click();
      const panel = page.getByRole("region", {
        name: translate(language, profile.heading),
      });
      await expect(panel).toBeVisible();
      await expect(panel.getByRole("link")).toHaveCount(profile.links);
      await expect(
        panel.getByText(translate(language, profile.detail)),
      ).toBeVisible();
      await expect(page.locator(".oracle-candidate-list")).toHaveCount(0);
      expect(requests).toHaveLength(1);
      const wire = JSON.parse(requests[0]);
      expect(wire.disclosed_review_flags).toContain("ACTIVITY_BOUNDARY");
      expect(wire.facts["family.sponsor_confirmed"].status).toBe("UNKNOWN");
      expect(wire.facts["intent.purposes"].value).toEqual([
        profile.paid ? "EMPLOYMENT" : "OTHER",
      ]);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
      await testInfo.attach("synthetic-social-request.json", {
        body: requests[0],
        contentType: "application/json",
      });
    });
  }
}
