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
