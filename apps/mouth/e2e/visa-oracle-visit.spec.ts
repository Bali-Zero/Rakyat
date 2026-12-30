import { expect, test } from "@playwright/test";
import { translate } from "../src/app/(visa-oracle)/visa-oracle/_lib/i18n";
import { makeVisaOracleResponse } from "../src/app/(visa-oracle)/visa-oracle/_lib/visa-oracle-test-fixture";
import { startVisaScenario } from "./visa-oracle-scenario";

for (const lang of ["en", "id"] as const) {
  test(
    "revise 21 days to 45, confirm the declaration again and undo in " + lang,
    async ({ page, baseURL }) => {
      const at = await startVisaScenario(page);
      const id = lang === "id";
      const initial = {
        in_indonesia: "no",
        holds_stay_permit: "no",
        nationalities: "IT",
        birth_date: "1991-04-04",
        category: "tourism",
        trip_scope: "single",
        stay_days: "21",
        entry_pattern: "SINGLE",
        review_gate: "none",
      };
      await page.addInitScript(
        ({ savedAtIso, facts }) => {
          sessionStorage.setItem(
            "visa-oracle:v2:resume:v1",
            JSON.stringify({
              schemaVersion: 1,
              savedAtIso,
              expiresAtIso: new Date(
                Date.parse(savedAtIso) + 7_200_000,
              ).toISOString(),
              snapshot: {
                schemaVersion: 1,
                attempt: 0,
                updatedAtIso: savedAtIso,
                facts,
                history: [
                  { kind: "framing" },
                  ...Object.keys(facts).map((questionId) => ({
                    kind: "question",
                    questionId,
                  })),
                  { kind: "confirmation" },
                ],
              },
            }),
          );
        },
        { savedAtIso: at.toISOString(), facts: initial },
      );

      const submitted: Record<string, unknown>[] = [];
      // Intercept by origin and path. The endpoint carries a traffic query
      // parameter, so a suffix-only glob could reach a real API through Next.
      const origin = new URL(baseURL!).origin;
      await page.route("**/*", async (route) => {
        const request = route.request();
        const url = new URL(request.url());
        if (url.origin !== origin) return route.abort();
        if (url.pathname !== "/api/visa-oracle/evaluate") {
          return ["GET", "HEAD"].includes(request.method())
            ? route.continue()
            : route.abort();
        }
        if (request.method() !== "POST") return route.abort();
        submitted.push(request.postDataJSON().facts);
        const response = makeVisaOracleResponse();
        const option = response.display.candidates[0];
        option.product_code = response.decision.candidates[0].product_code =
          "B1";
        option.name = { en: "Visit B1", id: "Kunjungan B1" };
        if (!option.stay_policy) throw Error("missing stay fixture");
        Object.assign(option.stay_policy, {
          stay: { kind: "FIXED_DAYS", minimum_days: 30, maximum_days: 30 },
          extension: {
            status: "VERIFIED",
            reason_code: null,
            allowed: true,
            maximum_extensions: 1,
            days_per_extension: 30,
          },
        });
        await route.fulfill({ status: 200, json: response });
      });
      await page.goto("/visa-oracle?lang=" + lang);
      const review = page.getByRole("heading", {
        name: translate(lang, "confirmation.title"),
        exact: true,
      });
      const confirm = page
        .getByRole("button", {
          name: translate(lang, "confirmation.cta"),
          exact: true,
        })
        .first();
      await expect(review).toBeVisible();
      expect(submitted).toHaveLength(0);
      await confirm.click();
      const map = page.getByRole("region", {
        name: id ? "Kunjungan Anda" : "Your visit",
      });
      await expect(map).toBeVisible();
      await map
        .getByRole("button", { name: id ? "Ubah durasi" : "Edit stay" })
        .click();
      const duration = page.getByRole("textbox", {
        name: id ? /Rencana masa tinggal/ : /Planned stay/,
      });
      const error = page
        .locator("form")
        .filter({ has: duration })
        .getByRole("alert");
      await expect(duration).toHaveAttribute("inputmode", "numeric");
      for (const raw of ["1 5", "60.5", "1e2"]) {
        await duration.fill("");
        await duration.pressSequentially(raw);
        await duration.press("Enter");
        await expect(duration).toHaveValue(raw);
        await expect(duration).toBeFocused();
        await expect(duration).toHaveAttribute("aria-invalid", "true");
        await expect(duration).toHaveAccessibleDescription(
          id ? /Masukkan bilangan bulat/ : /Enter a whole number/,
        );
        await expect(error).toBeVisible();
        await expect(error).toHaveText(
          translate(lang, "question.whole_digits"),
        );
        await expect(duration).toHaveAttribute(
          "aria-describedby",
          "stay_days-error",
        );
        await expect(error).toHaveId("stay_days-error");
        expect(submitted).toHaveLength(1);
      }
      await duration.fill("45");
      await expect(duration).toHaveAttribute("aria-invalid", "false");
      await expect(error).toHaveCount(0);
      await expect(duration).not.toHaveAttribute("aria-describedby");
      await page
        .getByRole("button", {
          name: translate(lang, "question.continue"),
          exact: true,
        })
        .first()
        .click();
      const box = page.getByRole("checkbox", {
        name: translate(lang, "q.review_gate.item.none"),
        exact: true,
      });
      await expect(box).toBeVisible();
      await expect(box).not.toBeChecked();
      await box.check();
      await confirm.click();
      await expect(review).toBeVisible();
      expect(submitted).toHaveLength(1);
      await confirm.click();
      const diff = map.getByRole("table");
      await expect(
        diff.getByRole("columnheader", {
          name: id ? /Sebelum.*21/ : /Before.*21/,
        }),
      ).toBeVisible();
      await expect(
        diff.getByRole("columnheader", {
          name: id ? /Sekarang.*45/ : /Now.*45/,
        }),
      ).toBeVisible();
      await expect(diff).toContainText(
        id ? "memerlukan persetujuan" : "requires approval",
      );
      expect(submitted).toHaveLength(2);
      const stay = "intent.stay_days";
      expect(submitted[0][stay]).toMatchObject({ value: 21 });
      expect(submitted[1][stay]).toMatchObject({ value: 45 });
      expect(submitted[1]).toEqual({
        ...submitted[0],
        [stay]: submitted[1][stay],
      });
      await page
        .getByRole("button", {
          name: id ? "Urungkan perubahan durasi" : "Undo stay change",
        })
        .click();
      await expect(review).toBeVisible();
      await expect(page.locator("main")).toContainText(/21\s+(days|hari)/i);
      await expect(map).toHaveCount(0);
      expect(submitted).toHaveLength(2);
    },
  );
}
