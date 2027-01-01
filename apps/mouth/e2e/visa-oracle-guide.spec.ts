import { expect, test, type Page } from "@playwright/test";
import { translate } from "../src/app/(visa-oracle)/visa-oracle/_lib/i18n";

async function checkGuide(page: Page, language: "en" | "id") {
  const id = language === "id";
  const guide = page.getByRole("region", {
    name: id ? "Cara kerja Visa Oracle" : "How Visa Oracle works",
    exact: true,
  });
  await expect(guide).toHaveAttribute("lang", language);
  await expect(
    guide.getByRole("heading", {
      name: id ? "Pertanyaan umum" : "Frequently asked questions",
    }),
  ).toBeVisible();
  await expect(
    guide.getByRole("link", {
      name: id ? "Layanan pajak Bali Zero" : "Bali Zero tax services",
    }),
  ).toHaveAttribute("href", "/services/tax");
  await expect(guide).not.toContainText(/E25B|E31B|E31E|60,000|183 days|B211A/);
  const title = id ? /Pilihan visa Indonesia/ : /Indonesian visa options/;
  await expect(page).toHaveTitle(title);
  for (const selector of [
    'meta[property="og:title"]',
    'meta[name="twitter:title"]',
  ]) {
    await expect(page.locator(selector)).toHaveAttribute("content", title);
  }
  for (const attr of [
    "name=description",
    "property='og:description'",
    "name='twitter:description'",
  ]) {
    await expect(page.locator(`meta[${attr}]`)).toHaveAttribute(
      "content",
      id ? /tujuan/ : /purpose/,
    );
  }
  await expect(page.locator('meta[property="og:locale"]')).toHaveAttribute(
    "content",
    id ? "id_ID" : "en_US",
  );
  await expect(
    page.locator('meta[property="og:locale:alternate"]'),
  ).toHaveAttribute("content", id ? "en_US" : "id_ID");
  await expect(
    page.locator('meta[property="og:image:width"]'),
  ).toHaveAttribute("content", "1200");
  await expect(
    page.locator('meta[property="og:image:height"]'),
  ).toHaveAttribute("content", "630");
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute(
    "content",
    /\bindex\b.*\bfollow\b/,
  );
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute(
    "href",
    "https://balizero.com/visa-oracle",
  );
}

test("language switch keeps the current question and changes the guide and metadata", async ({
  page,
}) => {
  await page.goto("/visa-oracle");
  await page
    .getByRole("button", { name: translate("en", "framing.cta"), exact: true })
    .click();
  await page
    .getByRole("button", {
      name: translate("en", "q.in_indonesia.opt.no"),
      exact: true,
    })
    .click();
  for (const lang of ["id", "en"] as const) {
    await page
      .getByRole("button", { name: new RegExp("^" + lang + ",", "i") })
      .click();
    await expect(page.locator("html")).toHaveAttribute("lang", lang);
    await expect(
      page.getByRole("heading", {
        name: translate(lang, "q.holds_stay_permit"),
      }),
    ).toBeVisible();
    await checkGuide(page, lang);
  }
});

for (const start of ["en", "id"] as const) {
  test(
    "Back from tax services keeps the visit language switched from " + start,
    async ({ page }) => {
      const lang = start === "en" ? "id" : "en";
      await page.goto(start === "id" ? "/visa-oracle?lang=id" : "/visa-oracle");
      await page
        .getByRole("button", {
          name: translate(start, "framing.cta"),
          exact: true,
        })
        .click();
      await page
        .getByRole("button", {
          name: translate(start, "q.in_indonesia.opt.no"),
          exact: true,
        })
        .click();
      await page
        .getByRole("button", { name: new RegExp("^" + lang + ",", "i") })
        .click();
      await checkGuide(page, lang);
      const visit = page.url();
      expect(new URL(visit).searchParams.get("lang") ?? "en").toBe(lang);
      await page
        .getByRole("link", {
          name:
            lang === "id"
              ? "Layanan pajak Bali Zero"
              : "Bali Zero tax services",
        })
        .click();
      await expect(page).toHaveURL(/\/services\/tax\/?$/, { timeout: 30000 });
      await page.goBack();
      await expect(page).toHaveURL(visit);
      // Wait for hydration so stale server markup cannot pass the test.
      await expect(page.locator(".oracle-loading")).toBeHidden();
      await expect(page.locator("html")).toHaveAttribute("lang", lang);
      await checkGuide(page, lang);
    },
  );
}

test.describe("@offline Visa Oracle opening", () => {
  test.use({ serviceWorkers: "block" });

  test.beforeEach(async ({ page, baseURL }) => {
    const local = new URL(baseURL!);
    expect(["127.0.0.1", "localhost", "[::1]"]).toContain(local.hostname);
    await page.routeWebSocket("**/*", (socket) => socket.close());
    await page.route("**/*", (route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (
        url.origin !== local.origin ||
        request.method() !== "GET" ||
        url.pathname.startsWith("/api/")
      ) {
        return route.abort();
      }
      return route.fallback();
    });
  });

  test("recovery links work when browser scripts fail to load", async ({
    page,
  }) => {
    let offline = true;
    let missed = 0;
    await page.route("**/*", (route) => {
      if (offline && route.request().resourceType() === "script") {
        missed++;
        return route.abort("failed");
      }
      return route.fallback();
    });
    await page.setViewportSize({ width: 320, height: 800 });
    await page.goto("/visa-oracle?other=ignored");
    expect(missed).toBeGreaterThan(0);
    const opening = page.locator(".oracle-loading");
    await expect(opening.getByRole("heading")).toHaveText(
      translate("en", "q.in_indonesia"),
    );
    await expect(
      opening.getByRole("link", { name: "Reload interview" }),
    ).toHaveAttribute("href", "/visa-oracle");
    await opening.getByRole("link", { name: "Bahasa Indonesia" }).click();
    await expect(page).toHaveURL(/\/visa-oracle\?lang=id$/);
    await expect(opening.getByRole("heading")).toHaveText(
      translate("id", "q.in_indonesia"),
    );
    await expect(
      opening.getByRole("link", { name: "English" }),
    ).toHaveAttribute("href", "/visa-oracle");
    await expect(page.getByRole("radio")).toHaveCount(0);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(320);
    offline = false;
    await opening.getByRole("link", { name: "Muat ulang wawancara" }).click();
    await expect(
      page.getByRole("group", { name: translate("id", "q.in_indonesia") }),
    ).toBeVisible();
    await expect(opening).toHaveCount(0);
  });

  async function whileLoading(
    page: Page,
    path: string,
    exercise: () => Promise<void>,
  ) {
    let resume!: () => void;
    const paused = new Promise<void>((done) => {
      resume = done;
    });
    await page.route("**/*", async (route) => {
      if (route.request().resourceType() === "script") await paused;
      await route.fallback();
    });
    try {
      await page.goto(path, { waitUntil: "commit" });
      await exercise();
    } finally {
      resume();
    }
  }

  test("Tab continues at the interview if a recovery link disappears on load", async ({
    page,
  }) => {
    await whileLoading(page, "/visa-oracle", async () => {
      const retry = page.getByRole("link", { name: "Reload interview" });
      await retry.focus();
      await expect(retry).toBeFocused();
    });
    await expect(page.getByRole("main")).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(page.getByRole("radio").first()).toBeFocused();
  });

  test("returning to the first step reveals it when Back does not take focus", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 320, height: 800 });
    await page.goto("/visa-oracle");
    const start = page.getByRole("button", { name: "Start", exact: true });
    await start.click();
    const back = page.locator("main button.oracle-question__back").first();
    await expect(back).toBeVisible();
    const link = page.locator('.oracle-guide a[href="/services/tax"]');
    await link.focus();
    await expect(link).toBeInViewport();
    await expect(link).toBeFocused();
    // Model an activation without the pointer moving focus to Back.
    await back.evaluate((button: HTMLButtonElement) => button.click());
    await expect(start).toBeInViewport();
    await expect(page.getByRole("radio").first()).toBeInViewport();
  });

  for (const language of ["en", "id"] as const) {
    test(`the selected referral survives late browser restoration on reload (${language})`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto(
        language === "en" ? "/visa-oracle" : "/visa-oracle?lang=id",
      );
      await page.locator(".oracle-atlas-save input").check();
      await page
        .getByRole("button", {
          name: translate(language, "framing.cta"),
          exact: true,
        })
        .click();
      const back = page.locator("main button.oracle-question__back").first();
      await expect(back).toBeVisible();
      await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);
      // Hold load beyond hydration. On reload Chrome restores the old scroll
      // position after pageshow, even if a link was focused in the meantime.
      let open!: () => void;
      let finish!: () => void;
      const scripts = new Promise<void>((done) => {
        open = done;
      });
      const image = new Promise<void>((done) => {
        finish = done;
      });
      await page.route("**/*", async (route) => {
        if (route.request().resourceType() === "script") await scripts;
        return route.fallback();
      });
      const link = page.locator('.oracle-guide a[href="/services/tax"]');
      try {
        await page.reload({ waitUntil: "commit" });
        await page.locator(".oracle-opening-actions a").last().focus();
        await page.keyboard.press("Tab");
        await expect(link).toBeFocused();
        await expect(link).toBeInViewport();
        await page.route("**/oracle-load-hold.svg", async (route) => {
          await image;
          await route.fulfill({
            contentType: "image/svg+xml",
            body: '<svg xmlns="http://www.w3.org/2000/svg"/>',
          });
        });
        const started = page.waitForRequest("**/oracle-load-hold.svg");
        await page.evaluate(() => {
          new Image().src = "/oracle-load-hold.svg";
        });
        await started;
        open();
        await expect(back).toBeVisible();
        await expect(link).toBeFocused();
        await expect(link).toBeInViewport();
        expect(await page.evaluate(() => document.readyState)).not.toBe(
          "complete",
        );
        expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
        // Register after hydration, while load is still blocked. Observe the
        // next task after pageshow even in a view with suspended painting.
        const restored = await page.evaluateHandle(() => ({
          settled: new Promise<void>((done) => {
            window.addEventListener(
              "pageshow",
              () => window.setTimeout(done, 0),
              {
                once: true,
              },
            );
          }),
        }));
        finish();
        try {
          await restored.evaluate(({ settled }) => settled);
        } finally {
          await restored.dispose();
        }
      } finally {
        open();
        finish();
      }
      await page.waitForLoadState("load");
      await expect(link).toBeFocused();
      // Check the whole link and leave space for the focus outline.
      const clearance = await link.evaluate((el) => {
        const { top, bottom, left, right } = el.getBoundingClientRect();
        return Math.min(top, innerHeight - bottom, left, innerWidth - right);
      });
      expect(clearance).toBeGreaterThan(4);
    });

    for (const state of ["new", "resumed", "expired"] as const) {
      test(`the guide referral stays focused and visible when the interview loads (${language}, ${state})`, async ({
        page,
      }) => {
        await page.setViewportSize({ width: 320, height: 800 });
        const path =
          language === "en" ? "/visa-oracle" : "/visa-oracle?lang=id";
        const back = page.locator("main button.oracle-question__back").first();
        if (state !== "new") {
          await page.goto(path);
          await page.locator(".oracle-atlas-save input").check();
          await page
            .getByRole("button", {
              name: translate(language, "framing.cta"),
              exact: true,
            })
            .click();
          await expect(back).toBeVisible();
          if (state === "expired") {
            // Age the synthetic saved interview before the next page can read it.
            await page.addInitScript(() => {
              const key = "visa-oracle:v2:resume:v1";
              const saved = JSON.parse(sessionStorage.getItem(key)!);
              if (!saved) return;
              saved.savedAtIso = new Date(Date.now() - 7_260_000).toISOString();
              saved.snapshot.updatedAtIso = saved.savedAtIso;
              saved.expiresAtIso = new Date(Date.now() - 60_000).toISOString();
              sessionStorage.setItem(key, JSON.stringify(saved));
            });
          }
        }
        const referral = page.locator('.oracle-guide a[href="/services/tax"]');
        await whileLoading(page, path, async () => {
          if (state !== "new") {
            expect(
              await page.evaluate(() => {
                const raw = sessionStorage.getItem("visa-oracle:v2:resume:v1");
                return raw
                  ? Date.parse(JSON.parse(raw).expiresAtIso) <= Date.now()
                  : null;
              }),
            ).toBe(state === "expired");
          }
          await page.locator(".oracle-opening-actions a").last().focus();
          await page.keyboard.press("Tab");
          await expect(referral).toBeFocused();
          await expect(referral).toBeInViewport();
        });
        await expect(page.locator(".oracle-loading")).toHaveCount(0);
        if (state === "resumed") await expect(back).toBeVisible();
        else await expect(page.getByRole("radio")).toHaveCount(3);
        await expect(referral).toBeFocused();
        await expect(referral).toBeInViewport({ ratio: 1 });
        // Leave room for the visible focus outline below the text.
        await expect
          .poll(() =>
            referral.evaluate(
              (el) => window.innerHeight - el.getBoundingClientRect().bottom,
            ),
          )
          .toBeGreaterThan(4);
      });
    }
  }
});

test.describe("server guide without JavaScript", () => {
  test.use({ javaScriptEnabled: false });
  for (const lang of ["en", "id"] as const) {
    test(
      "renders useful guidance and a language link in " + lang,
      async ({ page }) => {
        await page.goto(
          "/visa-oracle?lang=" +
            lang +
            "&lang=" +
            (lang === "id" ? "en" : "id"),
        );
        await checkGuide(page, lang);
        await expect(
          page.getByText(
            lang === "en" ? /enable JavaScript/i : /aktifkan JavaScript/i,
          ),
        ).toBeVisible();
        await expect(page.locator(".oracle-loading")).toBeHidden();
        await expect(
          page.locator('body > [role="status"][aria-label="Loading"]'),
        ).toBeHidden();
        const title = page.getByRole("heading", { level: 1 });
        const guide = page.locator(".oracle-guide");
        for (const width of [1280, 320]) {
          await page.emulateMedia({
            colorScheme: width === 320 ? "dark" : "light",
          });
          await page.setViewportSize({ width, height: 800 });
          const heading = await title.boundingBox();
          const section = await guide.boundingBox();
          expect(
            heading && section && heading.y + heading.height <= section.y,
          ).toBe(true);
          expect(
            await page.evaluate(() => document.documentElement.scrollWidth),
          ).toBeLessThanOrEqual(width);
        }
        const other = lang === "id" ? "en" : "id";
        await page
          .getByRole("link", {
            name: lang === "id" ? "English" : "Bahasa Indonesia",
            exact: true,
          })
          .click();
        await checkGuide(page, other);
      },
    );
  }
});
