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
  for (const dimension of ["width", "height"]) {
    await expect(
      page.locator(`meta[property="og:image:${dimension}"]`),
    ).toHaveAttribute("content", "1024");
  }
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute(
    "content",
    /noindex.*nofollow/,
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

  async function whileLoading(page: Page, exercise: () => Promise<void>) {
    let resume!: () => void;
    const paused = new Promise<void>((done) => {
      resume = done;
    });
    await page.route("**/*", async (route) => {
      if (route.request().resourceType() === "script") await paused;
      await route.fallback();
    });
    try {
      await page.goto("/visa-oracle", { waitUntil: "commit" });
      await exercise();
    } finally {
      resume();
    }
  }

  test("Tab continues at the interview if a recovery link disappears on load", async ({
    page,
  }) => {
    await whileLoading(page, async () => {
      const retry = page.getByRole("link", { name: "Reload interview" });
      await retry.focus();
      await expect(retry).toBeFocused();
    });
    await expect(page.getByRole("main")).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(page.getByRole("radio").first()).toBeFocused();
  });

  test("the guide referral stays focused and visible when the interview loads", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 320, height: 800 });
    const referral = page.locator('.oracle-guide a[href="/services/tax"]');
    await whileLoading(page, async () => {
      await page.locator(".oracle-opening-actions a").last().focus();
      await page.keyboard.press("Tab");
      await expect(referral).toBeFocused();
      await expect(referral).toBeInViewport();
    });
    await expect(page.locator(".oracle-loading")).toHaveCount(0);
    await expect(page.getByRole("radio")).toHaveCount(3);
    await expect(referral).toBeFocused();
    await expect(referral).toBeInViewport();
  });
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
