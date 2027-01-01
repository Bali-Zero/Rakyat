import {
  ALWAYS_EMITTED_FACT_COUNT,
  CONDITIONALLY_EMITTED_FACT_PATHS,
} from "../src/lib/api/applicant-fact-paths";
import { expect, test, type Page, type Route } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync } from "node:fs";
import path from "node:path";
import {
  translate,
  type I18nKey,
} from "../src/app/(visa-oracle)/visa-oracle/_lib/i18n";
import {
  NOTICE_CONDITION_COPY,
  REVIEW_REASON_ELEMENTS,
  buildEngineOutcome,
  isNoPathWithoutDoors,
} from "../src/app/(visa-oracle)/visa-oracle/_lib/engine-adapter";
import {
  makeVisaOracleResponse,
  TEST_SOURCE_ID,
} from "../src/app/(visa-oracle)/visa-oracle/_lib/visa-oracle-public-test-fixture";

import {
  resumeAndConfirm,
  publicScenarioDate as scenarioDate,
  startPublicVisaScenario as startVisaScenario,
} from "./visa-oracle-scenario";

const RESUME_KEY = "visa-oracle:v2:resume:v1";
const SCREENSHOT_DIR = path.resolve(
  process.cwd(),
  "../../docs/audits/screenshots/visa-oracle-v2",
);
const VERDICT_FACTS = {
  in_indonesia: "no",
  // Added 2026-08-24 (P0 offshore-reachability fix, PR #4727): offshore now
  // gates on this question before converging on nationalities — see
  // flow.ts::computeNextNode's "in_indonesia" case. "no" here means the
  // synthesized NO_STAY_PERMIT sentinel resolves the derived fact without a
  // further question (fact-mapper.ts::mapCurrentStatusCode). D19
  // (2026-09-16): `overstay_days` is no longer asked offshore at all, so it
  // is not seeded here either — fact-mapper.ts synthesizes KNOWN 0 from
  // `in_indonesia === "no"` directly.
  holds_stay_permit: "no",
  nationalities: "US",
  birth_date: "1990-01-01",
  category: "tourism",
  trip_scope: "single",
  stay_days: "30",
  entry_pattern: "SINGLE",
  review_gate: "none",
};
const VERDICT_HISTORY = [
  { kind: "framing" },
  { kind: "question", questionId: "in_indonesia" },
  // Added 2026-08-24 alongside VERDICT_FACTS.holds_stay_permit above — see
  // that constant's comment.
  { kind: "question", questionId: "holds_stay_permit" },
  // D19 (2026-09-16): `overstay_days` dropped from this offshore history —
  // it is never asked.
  { kind: "question", questionId: "nationalities" },
  { kind: "question", questionId: "birth_date" },
  { kind: "question", questionId: "category" },
  { kind: "question", questionId: "trip_scope" },
  { kind: "question", questionId: "stay_days" },
  { kind: "question", questionId: "entry_pattern" },
  { kind: "question", questionId: "review_gate" },
  { kind: "confirmation" },
  { kind: "verdict" },
];
// A minor's resume replay (`restoreInterviewSnapshot` in `_lib/flow.ts`)
// walks this saved history step by step and truncates the moment
// `computeNextNode` disagrees with the next saved entry — so a minor's
// saved history must carry the `guardian_consent` question step itself,
// not just its answer in facts. `VERDICT_HISTORY` above is shared by every
// adult `seedVerdictResume` call site and must stay untouched (inserting
// the step there would make an adult's birth_date→category transition
// mismatch the same way, in reverse).
const VERDICT_HISTORY_MINOR = [
  ...VERDICT_HISTORY.slice(0, 5),
  { kind: "question", questionId: "guardian_consent" },
  ...VERDICT_HISTORY.slice(5),
];

type FixtureState = NonNullable<Parameters<typeof makeVisaOracleResponse>[0]>;

async function seedVerdictResume(
  page: Page,
  facts: Record<string, string> = VERDICT_FACTS,
  history: typeof VERDICT_HISTORY = VERDICT_HISTORY,
): Promise<void> {
  // Match the browser, draft and response clocks only in fixture scenarios.
  const at = await startVisaScenario(page);
  const savedAtIso = at.toISOString();
  const expiresAtIso = new Date(
    at.getTime() + 2 * 60 * 60 * 1_000,
  ).toISOString();
  await page.addInitScript(
    ({ key, savedAt, expiresAt, history, facts }) => {
      window.sessionStorage.setItem(
        key,
        JSON.stringify({
          schemaVersion: 1,
          savedAtIso: savedAt,
          expiresAtIso: expiresAt,
          snapshot: {
            schemaVersion: 1,
            attempt: 0,
            history,
            facts,
            updatedAtIso: savedAt,
          },
        }),
      );
    },
    {
      key: RESUME_KEY,
      savedAt: savedAtIso,
      expiresAt: expiresAtIso,
      history,
      facts,
    },
  );
}

async function fulfillJson(route: Route, body: unknown): Promise<void> {
  await route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

async function expectEngineState(page: Page, state: FixtureState) {
  // Derived the way the shipped UI derives it: a NO_SUPPORTED_PATH whose
  // outcome carries no door headlines the no-door copy (never re-implemented).
  const outcome = buildEngineOutcome(makeVisaOracleResponse(state), {
    facts: VERDICT_FACTS,
  });
  const key = isNoPathWithoutDoors(outcome)
    ? "verdict.headline.NO_SUPPORTED_PATH_NO_DOOR"
    : `verdict.headline.${state}`;
  await expect(
    page.getByRole("heading", {
      name: translate("en", key as I18nKey),
    }),
  ).toBeVisible();
}

// A name may appear both in the visit comparison and in the product card.
// Require the actual heading for positive assertions. Negative assertions
// still search all text in the outcome column, including the comparison.
function candidateCardHeading(page: Page) {
  return page
    .locator(".oracle-main__content")
    .getByRole("heading", { name: "Visit Visa C1", exact: true });
}

function candidateCardText(page: Page) {
  return page.locator(".oracle-main__content").getByText("Visit Visa C1");
}

async function expectNoWcagViolations(page: Page): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  expect(
    results.violations.map(({ id, impact, help, nodes }) => ({
      id,
      impact,
      help,
      nodes: nodes.map(({ target, failureSummary }) => ({
        target,
        failureSummary,
      })),
    })),
  ).toEqual([]);
}

async function tabTo(
  page: Page,
  target: ReturnType<Page["locator"]>,
  maxTabs = 80,
): Promise<void> {
  await expect(target).toBeVisible();
  for (let attempt = 0; attempt < maxTabs; attempt += 1) {
    if (
      await target.evaluate((element) => element === document.activeElement)
    ) {
      return;
    }
    await page.keyboard.press("Tab");
  }
  throw new Error(
    `Keyboard focus did not reach ${await target.evaluate((element) => element.outerHTML)}`,
  );
}

async function keyboardActivate(
  page: Page,
  target: ReturnType<Page["locator"]>,
): Promise<void> {
  await tabTo(page, target);
  await page.keyboard.press("Enter");
}

async function expectFocusedHeading(page: Page, name: string): Promise<void> {
  const heading = page.getByRole("heading", { name });
  await expect(heading).toBeVisible();
  await expect(heading).toBeFocused();
}

test.describe("Visa Oracle v2 integration — page Page", () => {
  for (const state of [
    "SUPPORTED_CANDIDATES",
    "NEEDS_INPUT",
    "HUMAN_REVIEW_REQUIRED",
    "NO_SUPPORTED_PATH",
    "TEMPORARILY_UNAVAILABLE",
  ] as const) {
    test(`ENGINE renders the OpenAPI ${state} state`, async ({
      page,
    }, testInfo) => {
      await seedVerdictResume(page);
      const requests: Array<{ body: string | null; key: string | undefined }> =
        [];
      await page.route("**/api/visa-oracle/evaluate**", async (route) => {
        requests.push({
          body: route.request().postData(),
          key: route.request().headers()["idempotency-key"],
        });
        await fulfillJson(route, makeVisaOracleResponse(state));
      });

      await resumeAndConfirm(page);
      await expectEngineState(page, state);
      expect(requests).toHaveLength(1);
      expect(requests[0].key).toMatch(/^[0-9a-f-]{36}$/);
      const body = JSON.parse(requests[0].body ?? "{}") as {
        assessment_id?: string;
        facts?: Record<string, unknown>;
      };
      expect(body.assessment_id).toMatch(/^[0-9a-f-]{36}$/);
      // The wire carries every backend fact path. Ordered-rollout omissions
      // are represented by the shared set, which E28A Step B empties.
      const sentKeys = Object.keys(body.facts ?? {});
      expect(sentKeys).toHaveLength(ALWAYS_EMITTED_FACT_COUNT);
      for (const rolloutPath of CONDITIONALLY_EMITTED_FACT_PATHS) {
        expect(sentKeys).not.toContain(rolloutPath);
      }

      if (state === "SUPPORTED_CANDIDATES") {
        await expect(candidateCardHeading(page)).toBeVisible();
        await expectNoWcagViolations(page);
        await page.screenshot({
          path: testInfo.outputPath("visa-oracle-engine-desktop.png"),
          fullPage: true,
        });
      } else {
        await expect(candidateCardText(page)).toHaveCount(0);
      }
    });
  }

  test("an edited follow-up waits for explicit confirmation in the new language", async ({
    page,
  }) => {
    await seedVerdictResume(page);
    const missing = makeVisaOracleResponse("NEEDS_INPUT");
    const fact = "process.wants_onshore_conversion";
    missing.decision.missing_facts = [fact];
    const posts: {
      key: string;
      assessment_id: string;
      facts: Record<string, unknown>;
    }[] = [];
    await page.route("**/api/visa-oracle/evaluate**", async (route) => {
      const request = route.request();
      posts.push({
        ...request.postDataJSON(),
        key: request.headers()["idempotency-key"],
      });
      await fulfillJson(
        route,
        posts.length === 1 ? missing : makeVisaOracleResponse(),
      );
    });

    await resumeAndConfirm(page);
    await expectEngineState(page, "NEEDS_INPUT");
    const button = (name: string) =>
      page.getByRole("button", { name, exact: true });
    await button(translate("en", "outcome.answer_missing_input")).click();
    await button(translate("en", "notsure.trigger")).click();
    const assumption = page.locator(".oracle-confirmation__assumption");
    await expect(assumption).toBeVisible();
    expect(posts).toHaveLength(1);
    await assumption.getByRole("button").click();
    await button(translate("en", "q.boolean.yes")).click();
    await button(translate("en", "language.option.id.aria")).click();
    const row = page.locator(".oracle-confirmation__row").filter({
      hasText: translate("id", "q.wants_onshore_conversion.offshore"),
    });
    await expect(row.locator(".oracle-confirmation__value")).toHaveText(
      translate("id", "q.boolean.yes"),
    );
    await expect(assumption).toHaveCount(0);
    expect(posts).toHaveLength(1);
    await button(translate("id", "confirmation.cta")).click();
    await expect(
      page.getByRole("heading", {
        name: translate("id", "verdict.headline.SUPPORTED_CANDIDATES"),
      }),
    ).toBeVisible();
    expect(posts).toHaveLength(2);
    expect(posts[1].key).toMatch(/^[0-9a-f-]{36}$/);
    expect(posts[1].key).not.toBe(posts[0].key);
    expect(posts[1].assessment_id).not.toBe(posts[0].assessment_id);
    expect(posts[1].facts).toEqual({
      ...posts[0].facts,
      [fact]: { status: "KNOWN", value: true },
    });
  });

  // Compare against a live positive control below. A final DOM snapshot
  // alone cannot catch an expired recommendation mounted then cleared.
  async function observeAssessment(page: Page) {
    await page.addInitScript(() => {
      const observer = new MutationObserver((records) => {
        for (const record of records) {
          for (const node of record.addedNodes) {
            if (node.textContent?.includes("Visit Visa C1")) {
              document.documentElement.dataset.assessmentSeen = "yes";
            }
          }
        }
      });
      observer.observe(document, { subtree: true, childList: true });
    });
  }
  const assessmentSeen = (page: Page) =>
    page.evaluate(
      () => document.documentElement.dataset.assessmentSeen === "yes",
    );

  test("a response received at its deadline never paints a positive candidate", async ({
    page,
  }) => {
    await seedVerdictResume(page);
    let requests = 0;
    await observeAssessment(page);
    await page.route("**/api/visa-oracle/evaluate**", async (route) => {
      requests++;
      await page.clock.setFixedTime(
        new Date(scenarioDate().getTime() + 30 * 60_000),
      );
      await fulfillJson(route, makeVisaOracleResponse());
    });
    await resumeAndConfirm(page);
    await expect(
      page.getByText(
        "Your result expired. Check your answers and confirm again.",
      ),
    ).toBeVisible();
    await expect(candidateCardText(page)).toHaveCount(0);
    expect(await assessmentSeen(page)).toBe(false);
    expect(requests).toBe(1);
  });

  for (const transportMs of [0, 137]) {
    test(`a supported result expires on return without automatically submitting again (clock drift ${transportMs} ms)`, async ({
      page,
    }) => {
      await seedVerdictResume(page);
      // Freeze the counter before the request. Keeping only Date fixed until
      // after the response would spend a variable part of the display budget.
      await page.addInitScript(() => {
        Object.defineProperty(performance, "now", {
          configurable: true,
          value: () => 0,
        });
      });
      await observeAssessment(page);
      let requests = 0;
      await page.route("**/api/visa-oracle/evaluate**", async (route) => {
        requests++;
        if (transportMs) {
          await page.evaluate((elapsed) => {
            Object.defineProperty(performance, "now", {
              configurable: true,
              value: () => elapsed,
            });
          }, transportMs);
        }
        await fulfillJson(route, makeVisaOracleResponse());
      });
      await resumeAndConfirm(page);
      await expectEngineState(page, "SUPPORTED_CANDIDATES");
      expect(await assessmentSeen(page)).toBe(true);
      // When wall time stalls, the counter can only shorten the UTC limit.
      const deadline = scenarioDate().getTime() + 30 * 60_000 - transportMs;
      expect(await page.evaluate(() => performance.now())).toBe(transportMs);
      await page.clock.setFixedTime(new Date(deadline - 1));
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
      await expect(candidateCardHeading(page)).toBeVisible();

      await page.clock.setFixedTime(new Date(deadline));
      await page.evaluate(() => window.dispatchEvent(new Event("pageshow")));
      await expect(
        page.getByText(
          "Your result expired. Check your answers and confirm again.",
        ),
      ).toBeVisible();
      await expect(candidateCardText(page)).toHaveCount(0);
      await expect(
        page.getByRole("heading", {
          name: translate("en", "confirmation.title"),
        }),
      ).toBeVisible();
      await expect(
        page.getByRole("button", {
          name: translate("en", "confirmation.cta"),
          exact: true,
        }),
      ).toBeEnabled();
      expect(requests).toBe(1);
    });
  }

  // Slice A2 (PLAN VISA-ORACLE-DW-20260919 §1.6, N5): the `notices` channel
  // was wired to the wire and dark in the UI. Two notices — one code the
  // engine already emits today, one of the ten A1' will add — prove both
  // render as named conditions, not just the first.
  test("renders every notices[] Reason as a named condition, EN and ID", async ({
    page,
  }) => {
    await seedVerdictResume(page);
    const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
    response.decision.notices = [
      {
        code: "OBSOLETE_PRODUCT_CODE",
        rule_ids: [],
        source_refs: [TEST_SOURCE_ID],
      },
      {
        code: "DISCLOSED_HEALTH_CONCERN_CONDITION",
        rule_ids: [],
        source_refs: [],
      },
    ];
    await page.route("**/api/visa-oracle/evaluate**", (route) =>
      fulfillJson(route, response),
    );

    await resumeAndConfirm(page);
    await expectEngineState(page, "SUPPORTED_CANDIDATES");
    await expect(
      page.getByText(NOTICE_CONDITION_COPY.OBSOLETE_PRODUCT_CODE.en),
    ).toBeVisible();
    await expect(
      page.getByText(
        NOTICE_CONDITION_COPY.DISCLOSED_HEALTH_CONCERN_CONDITION.en,
      ),
    ).toBeVisible();

    // S4 (GATE-A2-REPORT-6849 LOW-1): the title claims EN AND ID — the
    // original test only ever asserted `.en`. Switch language client-side
    // (no re-fetch — same mocked response) and read both ID texts too.
    await page
      .getByRole("button", { name: /switch to bahasa indonesia/i })
      .click();
    await expect(
      page.getByText(NOTICE_CONDITION_COPY.OBSOLETE_PRODUCT_CODE.id),
    ).toBeVisible();
    await expect(
      page.getByText(
        NOTICE_CONDITION_COPY.DISCLOSED_HEALTH_CONCERN_CONDITION.id,
      ),
    ).toBeVisible();
  });

  test("renders all four criminal-record review elements with their labels, EN and ID", async ({
    page,
  }) => {
    await seedVerdictResume(page);
    const response = makeVisaOracleResponse("HUMAN_REVIEW_REQUIRED");
    response.decision.review_reasons[0].code =
      "DISCLOSED_CRIMINAL_RECORD_REVIEW";
    await page.route("**/api/visa-oracle/evaluate**", (route) =>
      fulfillJson(route, response),
    );
    await resumeAndConfirm(page);
    await expectEngineState(page, "HUMAN_REVIEW_REQUIRED");
    const enRows = page.locator(".oracle-review-elements__row");
    const reviewElements =
      REVIEW_REASON_ELEMENTS.DISCLOSED_CRIMINAL_RECORD_REVIEW;
    expect(reviewElements).toBeDefined();
    // Copy comes from the adapter's own table, so the spec moves with the
    // sentence instead of pinning a stale copy of it.
    const en = [
      ["Why this is paused", reviewElements!.rule.en],
      ["What the reviewer checks", reviewElements!.checked.en],
      ["What to prepare", reviewElements!.prepare.en],
      ["How this is handled", reviewElements!.handling.en],
    ] as const;
    await expect(enRows).toHaveCount(4);
    for (const [label, text] of en)
      await expect(enRows.filter({ hasText: label })).toContainText(text);
    await page
      .getByRole("button", { name: /switch to bahasa indonesia/i })
      .click();
    const idRows = page.locator(".oracle-review-elements__row");
    const id = [
      ["Mengapa hasil ini ditunda", reviewElements!.rule.id],
      ["Apa yang diperiksa peninjau", reviewElements!.checked.id],
      ["Apa yang perlu disiapkan", reviewElements!.prepare.id],
      ["Bagaimana hal ini ditangani", reviewElements!.handling.id],
    ] as const;
    await expect(idRows).toHaveCount(4);
    for (const [label, text] of id)
      await expect(idRows.filter({ hasText: label })).toContainText(text);
  });

  test("replaces the old human-review footer with the new one on a SUPPORTED_CANDIDATES verdict with a notice", async ({
    page,
  }) => {
    await seedVerdictResume(page);
    const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
    response.decision.notices = [
      {
        code: "OBSOLETE_PRODUCT_CODE",
        rule_ids: [],
        source_refs: [TEST_SOURCE_ID],
      },
    ];
    await page.route("**/api/visa-oracle/evaluate**", (route) =>
      fulfillJson(route, response),
    );
    await resumeAndConfirm(page);
    await expectEngineState(page, "SUPPORTED_CANDIDATES");
    await expect(page.locator(".oracle-disclaimer")).toContainText(
      "If you disclosed a criminal record or gave an answer these rules cannot assess, seek advice before relying on a visa option. Other disclosures appear as conditions to check before you apply. Ditjen Imigrasi makes the final decision.",
    );
    await expect(page.locator(".oracle-disclaimer")).not.toContainText(
      "Complex or flagged cases always go to a human",
    );
  });

  test("CURATED and malformed JSON fail closed with zero candidates", async ({
    page,
  }) => {
    await seedVerdictResume(page);
    const curated = makeVisaOracleResponse();
    curated.mode = "CURATED";
    await page.route("**/api/visa-oracle/evaluate**", (route) =>
      fulfillJson(route, curated),
    );
    await resumeAndConfirm(page);
    // A pure CURATED response is NON_ENGINE_MODE, not a client-guard
    // failure — an evaluation genuinely happened and was sealed, just not
    // rendered as public authority. OracleShell.tsx routes this to the
    // honest SHADOW headline (fix(visa-oracle): stop telling the visitor
    // they submitted nothing when they did), matching the unit test in
    // OracleShell.test.tsx. The malformed-JSON case below is unaffected —
    // it is MALFORMED_RESPONSE, which stays CLIENT_GUARD.
    await expect(
      page.getByRole("heading", {
        name: translate("en", "verdict.provenance_headline.SHADOW"),
      }),
    ).toBeVisible();
    await expect(candidateCardText(page)).toHaveCount(0);

    await page.unroute("**/api/visa-oracle/evaluate**");
    await seedVerdictResume(page);
    await page.route("**/api/visa-oracle/evaluate**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: '{"mode":"ENGINE","mode":"CURATED"}',
      }),
    );
    await resumeAndConfirm(page, "reload");
    await expect(
      page.getByRole("heading", {
        name: translate("en", "verdict.provenance_headline.CLIENT_GUARD"),
      }),
    ).toBeVisible();
    await expect(candidateCardText(page)).toHaveCount(0);
  });

  test("automatic network retry preserves exact body/key; explicit TEMP retry rotates both ids", async ({
    page,
  }) => {
    await seedVerdictResume(page);
    const networkRequests: Array<{
      body: string | null;
      key: string | undefined;
    }> = [];
    await page.route("**/api/visa-oracle/evaluate**", async (route) => {
      networkRequests.push({
        body: route.request().postData(),
        key: route.request().headers()["idempotency-key"],
      });
      if (networkRequests.length === 1) {
        await route.abort("failed");
      } else {
        await fulfillJson(
          route,
          makeVisaOracleResponse("TEMPORARILY_UNAVAILABLE"),
        );
      }
    });
    await resumeAndConfirm(page);
    await expectEngineState(page, "TEMPORARILY_UNAVAILABLE");
    expect(networkRequests).toHaveLength(2);
    expect(networkRequests[1]).toEqual(networkRequests[0]);

    await page
      .getByRole("button", { name: "Retry verified evaluation" })
      .click();
    await expect.poll(() => networkRequests.length).toBe(3);
    expect(networkRequests[2].key).not.toBe(networkRequests[1].key);
    const before = JSON.parse(networkRequests[1].body ?? "{}") as {
      assessment_id?: string;
    };
    const after = JSON.parse(networkRequests[2].body ?? "{}") as {
      assessment_id?: string;
    };
    expect(after.assessment_id).not.toBe(before.assessment_id);
  });

  test("320px, keyboard and reduced-motion path has no overlap or horizontal overflow", async ({
    page,
  }, testInfo) => {
    await page.setViewportSize({ width: 320, height: 720 });
    await page.emulateMedia({ reducedMotion: "reduce", colorScheme: "dark" });
    await seedVerdictResume(page);
    await page.route("**/api/visa-oracle/evaluate**", (route) =>
      fulfillJson(route, makeVisaOracleResponse()),
    );
    await resumeAndConfirm(page);
    await expectEngineState(page, "SUPPORTED_CANDIDATES");

    const dimensions = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }));
    expect(dimensions.scrollWidth).toBeLessThanOrEqual(
      dimensions.clientWidth + 1,
    );
    const clippedElements = await page
      .locator(".oracle-main__content")
      .evaluate((root) => {
        const viewportWidth = window.innerWidth;
        return Array.from(root.querySelectorAll<HTMLElement>("*"))
          .filter((element) => {
            const rect = element.getBoundingClientRect();
            return (
              rect.width > 0 &&
              rect.height > 0 &&
              (rect.left < -1 || rect.right > viewportWidth + 1)
            );
          })
          .slice(0, 20)
          .map((element) => {
            const rect = element.getBoundingClientRect();
            return {
              className: element.className,
              left: Math.round(rect.left),
              right: Math.round(rect.right),
              tagName: element.tagName,
            };
          });
      });
    expect(clippedElements).toEqual([]);
    await page.keyboard.press("Tab");
    await expect(page.locator(":focus-visible")).toHaveCount(1);
    await expectNoWcagViolations(page);
    await page.screenshot({
      path: testInfo.outputPath("visa-oracle-engine-320-reduced-motion.png"),
      fullPage: true,
    });
  });

  test("real EN/ID journey supports Back, branch pruning, confirmation edit and verified evaluation", async ({
    page,
  }) => {
    await startVisaScenario(page);
    await page.route("**/api/visa-oracle/evaluate**", (route) =>
      fulfillJson(route, makeVisaOracleResponse()),
    );
    await page.goto("/visa-oracle");

    await page
      .getByRole("checkbox", {
        name: /save my interview on this device for 2 hours/i,
      })
      .check();
    await page.getByRole("button", { name: /^start$/i }).click();
    await page.getByRole("button", { name: /no, i.m planning ahead/i }).click();

    // Added 2026-08-24 (P0 offshore-reachability fix, PR #4727): offshore
    // now gates on holds_stay_permit before nationalities — see
    // VERDICT_FACTS.holds_stay_permit's comment above for the mechanism.
    // D19 (2026-09-16): `overstay_days` used to be asked here too; it is
    // no longer part of the offshore route at all, so no days question
    // follows this click any more.
    await page.getByRole("button", { name: "No", exact: true }).click();

    await page.getByRole("combobox").selectOption("US");
    await page.getByRole("button", { name: /^add country$/i }).click();
    await page.getByRole("button", { name: /^continue$/i }).click();

    await page.locator('input[type="date"]').fill("1990-01-01");
    await page.getByRole("button", { name: /see my options/i }).click();

    await page
      .getByRole("button", { name: /switch to bahasa indonesia/i })
      .click();
    await expect(
      page.getByRole("heading", { name: /apa tujuan anda ke indonesia/i }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: /kerja & ketenagakerjaan/i })
      .click();
    await page
      .getByRole("button", { name: /ganti ke bahasa inggris/i })
      .click();
    await expect(
      page.getByRole("heading", { name: /only purpose for the trip/i }),
    ).toBeVisible();
    await page.getByRole("button", { name: /yes — one main purpose/i }).click();
    await expect(
      page.getByRole("heading", {
        name: "Who would sponsor your work in Indonesia?",
      }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: /an employer.*company in indonesia/i })
      .click();
    await page
      .getByRole("button", { name: /yes, an indonesian entity pays me/i })
      .click();
    await expect(
      page.getByRole("heading", {
        name: /will any compensation.*indonesian source/i,
      }),
    ).toBeVisible();

    await page.getByRole("button", { name: /^back$/i }).click();
    await page.getByRole("button", { name: /^back$/i }).click();
    await page.getByRole("button", { name: /^back$/i }).click();
    await page.getByRole("button", { name: /^back$/i }).click();
    await expect(
      page.getByRole("heading", { name: /what brings you to indonesia/i }),
    ).toBeVisible();
    await page.getByRole("button", { name: /tourism & short visit/i }).click();
    await page.getByRole("button", { name: /yes — one main purpose/i }).click();
    await page.getByRole("textbox", { name: /./ }).fill("30");
    await page.getByRole("button", { name: /^continue$/i }).click();
    await page.getByRole("button", { name: /^one entry$/i }).click();
    await page
      .getByRole("checkbox", { name: /none of these apply to me/i })
      .check();
    await page.getByRole("button", { name: /see my options/i }).click();

    await expect(
      page.getByRole("heading", { name: /here.s what you told us/i }),
    ).toBeVisible();
    await expect(
      page.getByText(/will an indonesian-registered company/i),
    ).toHaveCount(0);
    const stayRow = page
      .locator(".oracle-confirmation__row")
      .filter({ hasText: /how many days do you plan to stay/i });
    const editStay = stayRow.getByRole("button", {
      name: "Edit your answer to: How many days do you plan to stay?",
      exact: true,
    });
    await expect(editStay).toHaveText("Edit");
    await editStay.press("Enter");
    await page.getByRole("textbox", { name: /./ }).fill("45");
    await page.getByRole("button", { name: /^continue$/i }).click();
    await page.getByRole("button", { name: /^one entry$/i }).click();
    await page
      .getByRole("checkbox", { name: /none of these apply to me/i })
      .check();
    await page.getByRole("button", { name: /see my options/i }).click();
    await expect(
      page
        .locator(".oracle-confirmation__row")
        .filter({ hasText: /how many days do you plan to stay.*45 days/i }),
    ).toBeVisible();
    await page.getByRole("button", { name: /see my options/i }).click();

    await expectEngineState(page, "SUPPORTED_CANDIDATES");
    await expect(candidateCardHeading(page)).toBeVisible();
    await expect
      .poll(() =>
        page.evaluate((key) => sessionStorage.getItem(key), RESUME_KEY),
      )
      .toBeNull();
  });

  for (const language of ["en", "id"] as const) {
    test(`keyboard-only ${language.toUpperCase()} journey reaches a conservative engine outcome`, async ({
      page,
    }) => {
      await page.route("**/api/visa-oracle/evaluate**", (route) =>
        fulfillJson(route, makeVisaOracleResponse("HUMAN_REVIEW_REQUIRED")),
      );
      await page.goto("/visa-oracle");

      if (language === "id") {
        await keyboardActivate(
          page,
          page.getByRole("button", { name: /switch to bahasa indonesia/i }),
        );
      }

      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "framing.cta"),
          exact: true,
        }),
      );
      await expectFocusedHeading(page, translate(language, "q.in_indonesia"));

      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "q.in_indonesia.opt.no"),
          exact: true,
        }),
      );
      // Added 2026-08-24 (P0 offshore-reachability fix, PR #4727) — see
      // VERDICT_FACTS.holds_stay_permit's comment above for the mechanism.
      await expectFocusedHeading(
        page,
        translate(language, "q.holds_stay_permit"),
      );

      // D19 (2026-09-16): `overstay_days` used to be focused here, then
      // skipped via "notsure.trigger" — it is no longer rendered offshore
      // at all, so "No" here focuses `nationalities` directly.
      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "q.boolean.no"),
          exact: true,
        }),
      );
      await expectFocusedHeading(page, translate(language, "q.nationalities"));

      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "notsure.trigger"),
          exact: true,
        }),
      );
      await expectFocusedHeading(page, translate(language, "q.birth_date"));

      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "notsure.trigger"),
          exact: true,
        }),
      );
      await expectFocusedHeading(page, translate(language, "q.category"));

      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "q.category.opt.tourism"),
          exact: true,
        }),
      );
      await expectFocusedHeading(page, translate(language, "q.trip_scope"));

      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "q.trip_scope.opt.single"),
          exact: true,
        }),
      );
      await expectFocusedHeading(page, translate(language, "q.stay_days"));

      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "back.button"),
          exact: true,
        }),
      );
      await expectFocusedHeading(page, translate(language, "q.trip_scope"));
      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "q.trip_scope.opt.single"),
          exact: true,
        }),
      );

      const stayDays = page.getByRole("textbox", { name: /./ });
      await tabTo(page, stayDays);
      await page.keyboard.type("30");
      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "question.continue"),
          exact: true,
        }),
      );
      await expectFocusedHeading(page, translate(language, "q.entry_pattern"));

      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "q.entry_pattern.opt.SINGLE"),
          exact: true,
        }),
      );
      await expectFocusedHeading(page, translate(language, "q.review_gate"));

      const noFlags = page.getByRole("checkbox", {
        name: translate(language, "q.review_gate.item.none"),
        exact: true,
      });
      await tabTo(page, noFlags);
      await page.keyboard.press("Space");
      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "confirmation.cta"),
          exact: true,
        }),
      );
      await expectFocusedHeading(
        page,
        translate(language, "confirmation.title"),
      );

      await keyboardActivate(
        page,
        page.getByRole("button", {
          name: translate(language, "confirmation.cta"),
          exact: true,
        }),
      );
      await expect(
        page.getByRole("heading", {
          name: translate(language, "verdict.headline.HUMAN_REVIEW_REQUIRED"),
        }),
      ).toBeVisible();
      await expectNoWcagViolations(page);
    });
  }

  test("configured WhatsApp handoff creates no link or QR before scoped consent", async ({
    page,
  }) => {
    await seedVerdictResume(page);
    await page.route("**/api/visa-oracle/evaluate**", (route) =>
      fulfillJson(route, makeVisaOracleResponse()),
    );
    await resumeAndConfirm(page);
    await expectEngineState(page, "SUPPORTED_CANDIDATES");
    const contact = page.getByRole("button", {
      name: "Talk to a consultant",
      exact: true,
    });
    await expect(contact).toHaveAttribute("aria-expanded", "true");
    await expect(page.locator("#oracle-consultant-panel")).toBeVisible();

    const consent = page.getByRole("checkbox", {
      name: /i consent to open whatsapp with a minimal visa oracle receipt/i,
    });
    await expect(consent).toBeVisible();
    await expect(
      page.getByRole("link", { name: /open whatsapp/i }),
    ).toHaveCount(0);
    await expect(page.getByRole("img", { name: /qr code/i })).toHaveCount(0);

    await consent.check();
    const link = page.getByRole("link", { name: /open whatsapp/i });
    const qr = page.getByRole("img", { name: /qr code/i });
    await expect(link).toHaveAttribute("href", /^https:\/\/wa\.me\//);
    await expect(qr).toBeVisible();
    expect(await qr.getAttribute("data-qr-value")).toBe(
      await link.getAttribute("href"),
    );
  });

  // PR-O4 / Δ2 (spec §3): a held visitor reads a DEMONSTRATED cause, edits
  // the answer behind it, and never reads a configuration string.
  test("a held walk names the answer that caused it and edits back to that question", async ({
    page,
  }) => {
    await seedVerdictResume(page, { ...VERDICT_FACTS, trip_scope: "unsure" });
    await page.route("**/api/visa-oracle/evaluate**", (route) => {
      const response = makeVisaOracleResponse("HUMAN_REVIEW_REQUIRED");
      return fulfillJson(route, {
        ...response,
        decision: {
          ...response.decision,
          review_reasons: [
            {
              code: "DISCLOSED_UNCERTAINTY_REVIEW",
              rule_ids: [],
              source_refs: [],
            },
            { code: "DECISIVE_SOURCE_STALE", rule_ids: [], source_refs: [] },
          ],
        },
      });
    });
    await resumeAndConfirm(page);
    await expectEngineState(page, "HUMAN_REVIEW_REQUIRED");

    // The two holds are separated: one about this applicant's answers, one
    // about our own sources.
    await expect(
      page.getByRole("heading", {
        name: translate("en", "outcome.review_group_case.title"),
      }),
    ).toBeVisible();
    await expect(
      page.getByRole("heading", {
        name: translate("en", "outcome.review_group_system.title"),
      }),
    ).toBeVisible();

    const cause = page.locator('[data-review-cause="trip_scope"]');
    await expect(cause).toHaveCount(1);
    await expect(cause).toContainText(translate("en", "q.trip_scope"));
    // The source hold attributes nothing to the applicant.
    await expect(page.locator("[data-review-cause]")).toHaveCount(1);

    // A visitor never reads an internal configuration string (A2).
    expect(await page.content()).not.toContain("is not configured");

    await cause.getByRole("button").click();
    await expect(
      page.getByRole("heading", {
        name: translate("en", "q.trip_scope"),
      }),
    ).toBeVisible();
  });

  test("minor handoff requires guardian confirmation before separate WhatsApp consent", async ({
    page,
  }) => {
    await seedVerdictResume(
      page,
      {
        ...VERDICT_FACTS,
        birth_date: "2012-01-01",
        guardian_consent: "yes",
      },
      VERDICT_HISTORY_MINOR,
    );
    await page.route("**/api/visa-oracle/evaluate**", (route) =>
      fulfillJson(route, makeVisaOracleResponse("HUMAN_REVIEW_REQUIRED")),
    );
    await resumeAndConfirm(page);
    await expectEngineState(page, "HUMAN_REVIEW_REQUIRED");
    const contact = page.getByRole("button", {
      name: "Talk to a consultant",
      exact: true,
    });
    await expect(contact).toHaveAttribute("aria-expanded", "true");
    await expect(page.locator("#oracle-consultant-panel")).toBeVisible();

    const guardian = page.getByRole("checkbox", {
      name: /i confirm that i am the parent or legal guardian/i,
    });
    const whatsapp = page.getByRole("checkbox", {
      name: /i consent to open whatsapp with a minimal visa oracle receipt/i,
    });
    await expect(guardian).not.toBeChecked();
    await expect(whatsapp).toBeDisabled();
    await guardian.check();
    await expect(whatsapp).toBeEnabled();
    await expect(
      page.getByRole("link", { name: /open whatsapp/i }),
    ).toHaveCount(0);
    await whatsapp.check();
    await expect(
      page.getByRole("link", { name: /open whatsapp/i }),
    ).toBeVisible();
  });

  test("bilingual Privacy Policy V1 is WCAG-clean at desktop and 320px", async ({
    page,
  }) => {
    mkdirSync(SCREENSHOT_DIR, { recursive: true });
    for (const viewport of [
      { name: "desktop", width: 1280, height: 900 },
      { name: "mobile-320", width: 320, height: 720 },
    ]) {
      await page.setViewportSize({
        width: viewport.width,
        height: viewport.height,
      });
      await page.emulateMedia({ reducedMotion: "reduce", colorScheme: "dark" });
      await page.goto("/visa-oracle/privacy");
      await expect(
        page.getByRole("heading", { name: "Your Visa Oracle data" }),
      ).toBeVisible();
      await expect(page.getByText(/retained for 30 days/)).toBeVisible();
      const dimensions = await page.evaluate(() => ({
        clientWidth: document.documentElement.clientWidth,
        scrollWidth: document.documentElement.scrollWidth,
      }));
      expect(dimensions.scrollWidth).toBeLessThanOrEqual(
        dimensions.clientWidth + 1,
      );
      await expectNoWcagViolations(page);
      // Next.js' development-only status portal is not part of the product and
      // otherwise covers policy text in full-page evidence screenshots.
      await page.evaluate(() => {
        document
          .querySelectorAll("nextjs-portal")
          .forEach((portal) => portal.remove());
      });
      await page.screenshot({
        path: path.join(
          SCREENSHOT_DIR,
          `visa-oracle-privacy-v1-${viewport.name}.png`,
        ),
        fullPage: true,
      });
    }

    await page
      .getByRole("button", { name: /switch to bahasa indonesia/i })
      .click();
    await expect(
      page.getByRole("heading", { name: "Data Visa Oracle Anda" }),
    ).toBeVisible();
    await expectNoWcagViolations(page);
  });

  test("fresh framing offers sensitive local retention without enabling it", async ({
    page,
  }) => {
    await page.goto("/visa-oracle");
    await expect(page.getByText(/save the full interview/i)).toBeVisible();
    await expect(
      page.getByRole("checkbox", {
        name: /save my interview on this device for 2 hours/i,
      }),
    ).not.toBeChecked();
    expect(
      await page.evaluate((key) => sessionStorage.getItem(key), RESUME_KEY),
    ).toBeNull();
    await expect(page.getByRole("button", { name: /^start$/i })).toBeVisible();
    await expect(page.locator(".oracle-constellation")).toHaveCount(0);
  });

  async function waitLanguageToggleHydrated(
    page: import("@playwright/test").Page,
  ) {
    await page.waitForFunction(() => {
      const btn = document.querySelector(
        ".oracle-toggle-group button[aria-pressed]",
      );
      return (
        !!btn && Object.keys(btn).some((k) => k.startsWith("__reactFiber$"))
      );
    });
  }

  test("privacy footer and back links preserve Bahasa via ?lang=id", async ({
    page,
  }) => {
    await page.goto("/visa-oracle");
    await page
      .getByRole("button", { name: /switch to bahasa indonesia/i })
      .click();
    await expect
      .poll(() => page.evaluate(() => document.documentElement.lang))
      .toBe("id");
    await expect.poll(() => page.url()).toMatch(/\/visa-oracle\?lang=id$/);
    await expect(
      page.locator("footer a[href*='visa-oracle/privacy']"),
    ).toHaveAttribute("href", "/visa-oracle/privacy?lang=id");
    await page.locator("footer a[href*='visa-oracle/privacy']").click();
    await expect(page).toHaveURL(/\/visa-oracle\/privacy\?lang=id$/);
    await expect(
      page.getByRole("heading", { name: "Data Visa Oracle Anda" }),
    ).toBeVisible();
    await page.getByRole("link", { name: "Kembali ke Visa Oracle" }).click();
    await expect(page).toHaveURL(/\/visa-oracle\?lang=id$/);
    await expect(
      page.getByRole("button", { name: /ganti ke bahasa inggris/i }),
    ).toBeVisible();
  });

  test("direct /visa-oracle/privacy without ?lang= stays English", async ({
    page,
  }) => {
    await page.goto("/visa-oracle/privacy");
    await expect(
      page.getByRole("heading", { name: "Your Visa Oracle data" }),
    ).toBeVisible();
    await expect(
      page.getByRole("link", { name: "Back to Visa Oracle" }),
    ).toHaveAttribute("href", "/visa-oracle");
  });

  test("native browser Back from privacy keeps Bahasa after ID toggle", async ({
    page,
  }) => {
    await page.goto("/visa-oracle");
    await page
      .getByRole("button", { name: /switch to bahasa indonesia/i })
      .click();
    await expect.poll(() => page.url()).toMatch(/\/visa-oracle\?lang=id$/);
    await page.locator("footer a[href*='visa-oracle/privacy']").click();
    await expect(page).toHaveURL(/\/visa-oracle\/privacy\?lang=id$/);
    await page.goBack();
    await expect(page).toHaveURL(/\/visa-oracle\?lang=id$/);
    await expect(
      page.getByRole("button", { name: /ganti ke bahasa inggris/i }),
    ).toBeVisible();
    await expect(page.locator("footer a[href*='privacy']")).toHaveAttribute(
      "href",
      "/visa-oracle/privacy?lang=id",
    );
  });

  test("switching back to EN on privacy drops ?lang= via replaceState", async ({
    page,
  }) => {
    await page.goto("/visa-oracle/privacy?lang=id");
    await page
      .getByRole("button", { name: /ganti ke bahasa inggris/i })
      .click();
    await expect(page).toHaveURL(/\/visa-oracle\/privacy$/);
    await expect(
      page.getByRole("heading", { name: "Your Visa Oracle data" }),
    ).toBeVisible();
  });

  const staleHistoryPrivacyToggleBack = [
    {
      label: "EN start, toggle ID on privacy",
      startUrl: "/visa-oracle",
      privacyUrl: /\/visa-oracle\/privacy$/,
      toggleButton: /switch to bahasa indonesia/i,
      privacyAfterToggle: /\/visa-oracle\/privacy\?lang=id$/,
      oracleAfterBack: /\/visa-oracle\?lang=id$/,
      oracleUi: /ganti ke bahasa inggris/i,
    },
    {
      label: "ID start, toggle EN on privacy",
      startUrl: "/visa-oracle?lang=id",
      privacyUrl: /\/visa-oracle\/privacy\?lang=id$/,
      toggleButton: /ganti ke bahasa inggris|switch to english/i,
      privacyAfterToggle: /\/visa-oracle\/privacy$/,
      oracleAfterBack: /\/visa-oracle$/,
      oracleUi: /switch to bahasa indonesia/i,
    },
  ] as const;

  for (const walk of staleHistoryPrivacyToggleBack) {
    test(`visit locale survives privacy toggle then native Back — ${walk.label}`, async ({
      page,
    }) => {
      await page.goto(walk.startUrl);
      if (walk.startUrl.includes("lang=id")) {
        await expect(
          page.getByRole("button", { name: /ganti ke bahasa inggris/i }),
        ).toBeVisible();
      }
      await page.locator("footer a[href*='privacy']").click();
      await expect(page).toHaveURL(walk.privacyUrl);
      await waitLanguageToggleHydrated(page);
      await page.getByRole("button", { name: walk.toggleButton }).click();
      await expect.poll(() => page.url()).toMatch(walk.privacyAfterToggle);
      await page.goBack();
      await expect(page).toHaveURL(walk.oracleAfterBack);
      await expect(
        page.getByRole("button", { name: walk.oracleUi }),
      ).toBeVisible();
    });
  }

  const staleHistoryOracleToggleForward = [
    {
      label: "EN start, toggle ID on oracle",
      startUrl: "/visa-oracle",
      oracleAfterToggle: /\/visa-oracle\?lang=id$/,
      privacyAfterForward: /\/visa-oracle\/privacy\?lang=id$/,
      toggleButton: /switch to bahasa indonesia/i,
      privacyHeading: "Data Visa Oracle Anda",
    },
    {
      label: "ID start, toggle EN on oracle",
      startUrl: "/visa-oracle?lang=id",
      oracleAfterToggle: /\/visa-oracle$/,
      privacyAfterForward: /\/visa-oracle\/privacy$/,
      toggleButton: /ganti ke bahasa inggris|switch to english/i,
      privacyHeading: "Your Visa Oracle data",
    },
  ] as const;

  for (const walk of staleHistoryOracleToggleForward) {
    test(`visit locale survives oracle toggle then native Forward — ${walk.label}`, async ({
      page,
    }) => {
      await page.goto(walk.startUrl);
      await page.locator("footer a[href*='privacy']").click();
      await page.goBack();
      await waitLanguageToggleHydrated(page);
      await page.getByRole("button", { name: walk.toggleButton }).click();
      await expect(page).toHaveURL(walk.oracleAfterToggle);
      await page.goForward();
      await expect(page).toHaveURL(walk.privacyAfterForward);
      await expect(
        page.getByRole("heading", { name: walk.privacyHeading }),
      ).toBeVisible();
    });
  }

  test("fresh bare navigation in same tab resets visit locale after ID session", async ({
    page,
  }) => {
    await page.goto("/visa-oracle?lang=id");
    await expect(
      page.getByRole("button", { name: /ganti ke bahasa inggris/i }),
    ).toBeVisible();
    await page.goto("/visa-oracle");
    await expect(
      page.getByRole("button", { name: /switch to bahasa indonesia/i }),
    ).toBeVisible();
    await expect(page).toHaveURL(/\/visa-oracle$/);
  });

  test("fresh ?lang=id navigation after EN session honors URL", async ({
    page,
  }) => {
    await page.goto("/visa-oracle");
    await page.goto("/visa-oracle?lang=id");
    await expect(
      page.getByRole("button", { name: /ganti ke bahasa inggris/i }),
    ).toBeVisible();
    await expect(page).toHaveURL(/lang=id/);
  });
});

test.describe("Visa Oracle robots — served <head>, not just the metadata object", () => {
  // 2027-01-01 (Decision #5): `/visa-oracle` is ratified for public indexing
  // (`index, follow`), while `/visa-oracle/privacy` (legal boilerplate) and
  // `/visa-oracle/unlock` (internal team-only PIN gate) keep explicit
  // `noindex, nofollow` layouts. Assert the SERVED <head> for all three routes
  // so a Next metadata merge change or accidental override fails loud.
  test("/visa-oracle serves an indexable robots meta tag", async ({ page }) => {
    await page.goto("/visa-oracle");
    await expect(page.locator('meta[name="robots"]')).toHaveAttribute(
      "content",
      /\bindex\b.*\bfollow\b/,
    );
    const robotsContent =
      (await page.locator('meta[name="robots"]').getAttribute("content")) ?? "";
    expect(robotsContent).not.toMatch(/noindex/);
  });

  for (const routePath of ["/visa-oracle/privacy", "/visa-oracle/unlock"]) {
    test(`${routePath} serves a noindex robots meta tag`, async ({ page }) => {
      await page.goto(routePath);
      await expect(page.locator('meta[name="robots"]')).toHaveAttribute(
        "content",
        /noindex/,
      );
      // The specific failure mode the source-level analysis ruled out: a
      // stray indexable googlebot tag next to the noindex robots tag —
      // Google obeys whichever tag is more specific to it. If Next ever
      // emits one (it doesn't today), it must not contradict the noindex.
      const googlebot = page.locator('meta[name="googlebot"]');
      if ((await googlebot.count()) > 0) {
        await expect(googlebot.first()).toHaveAttribute("content", /noindex/);
      }
    });
  }
});
