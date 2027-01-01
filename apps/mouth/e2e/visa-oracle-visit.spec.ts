import { expect, test, type Page } from "@playwright/test";
import { translate } from "../src/app/(visa-oracle)/visa-oracle/_lib/i18n";
import { makeVisaOracleResponse } from "../src/app/(visa-oracle)/visa-oracle/_lib/visa-oracle-public-test-fixture";
import { startPublicVisaScenario as startVisaScenario } from "./visa-oracle-scenario";

const resumeKey = "visa-oracle:v2:resume:v1";

async function saveVisit(page: Page, at: Date) {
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
    ({ savedAtIso, facts, key }) => {
      if (location.pathname !== "/visa-oracle") return;
      sessionStorage.setItem(
        key,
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
    { savedAtIso: at.toISOString(), facts: initial, key: resumeKey },
  );
}

for (const lang of ["en", "id"] as const) {
  test(
    "@offline revise 21 days to 45, confirm the declaration again and undo in " +
      lang,
    async ({ page, baseURL }) => {
      await page.emulateMedia({ colorScheme: "light", forcedColors: "none" });
      const at = await startVisaScenario(page);
      const id = lang === "id";
      await saveVisit(page, at);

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
      // Enter keyboard mode. The shared outline rule wins on buttons and
      // links, while the disclosure uses the card's own focus rule.
      await expect(map).toHaveCSS("background-color", "rgb(54, 58, 62)");
      const edits = map.getByRole("button");
      await expect(edits).toHaveCount(3);
      await edits.nth(1).focus();
      await page.keyboard.press("Shift+Tab");
      const sources = map.locator("summary");
      const source = map.getByRole("link").first();
      for (const control of [
        edits.nth(0),
        edits.nth(1),
        edits.nth(2),
        sources,
        source,
      ]) {
        await expect(control).toBeFocused();
        await expect(control).toHaveCSS("outline-style", "solid");
        const size = control === sources ? "3px" : "2px";
        await expect(control).toHaveCSS("outline-width", size);
        await expect(control).toHaveCSS("outline-offset", size);
        await expect(control).toHaveCSS("outline-color", "rgb(244, 196, 48)");
        if (control === source) break;
        if (control === sources) await page.keyboard.press("Enter");
        await page.keyboard.press("Tab");
      }
      // The result disclosures sit outside the always-dark visit card.
      const root = page.locator(".oracle-root");
      const theme = root.locator("button.oracle-toggle").first();
      await theme.click();
      await expect(root).toHaveAttribute("data-oracle-theme", "dark");
      for (const selector of [
        ".oracle-candidate__why",
        ".oracle-outcome__legal",
        ".oracle-atlas-alternatives",
      ]) {
        const heading = page.locator(selector + " > summary").first();
        await expect(heading).toBeVisible();
        await heading.focus();
        await page.keyboard.press("Shift+Tab");
        await page.keyboard.press("Tab");
        await expect(heading).toBeFocused();
        await expect(heading).toHaveCSS("outline-style", "solid");
        await expect(heading).toHaveCSS("outline-width", "2px");
        await expect(heading).toHaveCSS("outline-offset", "2px");
        await expect(heading).toHaveCSS("outline-color", "rgb(239, 232, 218)");
        const details = heading.locator("..");
        await heading.press("Enter");
        await expect(details).toHaveAttribute("open", "");
        await heading.press("Enter");
        await expect(details).not.toHaveAttribute("open", "");
        // A mouse click just inside either edge should toggle the heading.
        const { width, height } = await heading.evaluate((node) => {
          const box = node.getBoundingClientRect();
          return { width: box.width, height: box.height };
        });
        expect(height).toBeGreaterThanOrEqual(44);
        await heading.click({ position: { x: width / 2, y: height / 2 - 16 } });
        await expect(details).toHaveAttribute("open", "");
        await heading.click({ position: { x: width / 2, y: height / 2 + 16 } });
        await expect(details).not.toHaveAttribute("open", "");
      }
      await theme.click();
      await expect(root).toHaveAttribute("data-oracle-theme", "light");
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

  for (const initial of ["saved", "typed"])
    test(
      "replace a refused " +
        initial +
        " stay without joining digits in " +
        lang,
      async ({ page, baseURL, browserName }) => {
        const origin = new URL(baseURL!).origin;
        let submissions = 0;
        await page.route("**/*", (route) => {
          const req = route.request();
          const url = new URL(req.url());
          if (url.pathname === "/api/visa-oracle/evaluate") {
            submissions++;
            return route.abort();
          }
          return url.origin === origin && ["GET", "HEAD"].includes(req.method())
            ? route.continue()
            : route.abort();
        });
        if (lang === "id")
          await page.setViewportSize({ width: 390, height: 844 });
        await page.emulateMedia({ reducedMotion: "reduce" });
        await saveVisit(page, new Date());
        await page.goto("/visa-oracle?lang=" + lang);
        const visit = page.locator(".oracle-confirmation__row").filter({
          has: page.locator(".oracle-confirmation__value", {
            hasText: /\b21\b/,
          }),
        });
        await visit.locator(".oracle-confirmation__edit").press("Enter");
        const field = page.locator(".oracle-number-input input");
        await expect(field).toHaveValue("21");
        await field.click();
        // A prior typing history can corrupt Redo if the replacement edits the DOM directly.
        if (initial === "typed") {
          await field.selectText();
          await page.keyboard.type("21");
        }
        const cdp =
          browserName === "chromium"
            ? await page.context().newCDPSession(page)
            : null;
        async function drop(text: string) {
          if (!cdp) {
            return field.evaluate((el, raw) => {
              const dataTransfer = new DataTransfer();
              dataTransfer.setData("text/plain", raw);
              el.dispatchEvent(
                new DragEvent("drop", {
                  bubbles: true,
                  cancelable: true,
                  dataTransfer,
                }),
              );
            }, text);
          }
          const box = await field.boundingBox();
          if (!box) throw Error("stay field hidden");
          for (const type of ["dragEnter", "dragOver", "drop"] as const)
            await cdp.send("Input.dispatchDragEvent", {
              type,
              x: box.x + box.width / 2,
              y: box.y + box.height / 2,
              data: {
                items: [{ mimeType: "text/plain", data: text }],
                dragOperationsMask: 1,
              },
            });
        }
        await drop("6\r\n5");
        await field.press("Enter");
        await expect(field).toHaveAttribute("aria-invalid", "true");
        await expect(field).toHaveValue("21");
        await expect(field).toBeFocused();
        expect(
          await field.evaluate((el: HTMLInputElement) => [
            el.selectionStart,
            el.selectionEnd,
          ]),
        ).toEqual([0, 2]);
        if (cdp) {
          await drop("45");
          await expect(field).toHaveValue("45");
          for (const command of ["undo", "redo"]) {
            await cdp.send("Input.dispatchKeyEvent", {
              type: "rawKeyDown",
              key: "z",
              code: "KeyZ",
              windowsVirtualKeyCode: 90,
              commands: [command],
            });
            await cdp.send("Input.dispatchKeyEvent", {
              type: "keyUp",
              key: "z",
              code: "KeyZ",
              windowsVirtualKeyCode: 90,
            });
            const expected = command === "undo" ? "21" : "45";
            await expect(field).toHaveValue(expected);
            // A stale controlled value can survive a native Undo until the next render.
            const toggle = page.locator(
              '.oracle-toggle-group button[aria-pressed="false"]',
            );
            await toggle.click();
            const other = lang === "en" ? "id" : "en";
            await expect(page.locator("html")).toHaveAttribute(
              "lang",
              command === "undo" ? other : lang,
            );
            await expect(field).toHaveValue(expected);
            await field.focus();
          }
        } else {
          // Only Chromium exposes a trusted drag through CDP.
          await page.keyboard.type("45");
        }
        await expect(field).toHaveAttribute("aria-invalid", "false");
        await field.press("Enter");
        await expect(field).toHaveCount(0);
        await expect
          .poll(() =>
            page.evaluate(
              (name) =>
                JSON.parse(sessionStorage.getItem(name) ?? "{}").snapshot?.facts
                  ?.stay_days,
              resumeKey,
            ),
          )
          .toBe("45");
        expect(submissions).toBe(0);
      },
    );
}
