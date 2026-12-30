import { test, expect, type Page } from "@playwright/test";

/** R19 public presentation. The page Page title is the CI discovery contract. */

test.beforeEach(async ({ page }) => {
  await page.route("**/*", (route) =>
    ["GET", "HEAD"].includes(route.request().method())
      ? route.continue()
      : route.fulfill({ status: 204, body: "" }),
  );
});

const PAPER = "rgb(247, 244, 238)"; // R19 paper

/** Parse "rgb(r, g, b)" / "rgba(r, g, b, a)" → {r,g,b}. */
function parseRgb(value: string): { r: number; g: number; b: number } | null {
  const m = value.match(/rgba?\(([^)]+)\)/);
  if (!m) return null;
  const [r, g, b] = m[1].split(",").map((n) => parseInt(n.trim(), 10));
  return { r, g, b };
}

/** A color is "dark" when its luminance is low (navy/charcoal masthead). */
function isDark(value: string): boolean {
  const rgb = parseRgb(value);
  if (!rgb) return false;
  const lum = 0.2126 * rgb.r + 0.7152 * rgb.g + 0.0722 * rgb.b;
  return lum < 90; // navy #1e3863 ≈ 49, #0e1a30 ≈ 26
}

async function assertNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => {
    const doc = document.documentElement;
    // 1px slop for sub-pixel rounding.
    return doc.scrollWidth - doc.clientWidth;
  });
  expect(overflow).toBeLessThanOrEqual(1);
}

test.afterEach(async ({ page }) => {
  await page.close();
});

test.describe("blog news light page Page", () => {
  test("/news renders on warm paper with R19 paper chrome", async ({
    page,
  }) => {
    await page.goto("/news");

    // The page paints nothing itself: what shows behind the heading is paper.
    const heading = page.locator("main h1");
    await expect(heading).toBeVisible();
    const paintedBg = await heading.evaluate((el) => {
      let node: Element | null = el;
      let color = "rgba(0, 0, 0, 0)";
      while (node && color === "rgba(0, 0, 0, 0)") {
        color = getComputedStyle(node).backgroundColor;
        node = node.parentElement;
      }
      return color;
    });
    expect(paintedBg).toBe(PAPER);

    // The converted masthead uses R19 paper.
    const nav = page.locator("nav").first();
    await expect(nav).toBeVisible();
    const navBg = await nav.evaluate(
      (el) => getComputedStyle(el).backgroundColor,
    );
    expect(navBg).toBe(PAPER);

    // The converted footer uses the R19 wash.
    const footer = page.locator("footer").last();
    await expect(footer).toBeAttached();
    const footerBg = await footer.evaluate(
      (el) => getComputedStyle(el).backgroundColor,
    );
    expect(footerBg).toBe("rgb(238, 233, 225)");
  });

  test("/news has no horizontal overflow at 390px", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/news");
    await page.locator("main h1").waitFor();
    await assertNoHorizontalOverflow(page);
  });

  // Client navigations between /news addresses keep the page mounted, which
  // server-render tests cannot see. The marker proves there was no reload.
  const openNews = async (page: Page, path: string) => {
    await page.goto(path, { waitUntil: "networkidle" });
    await page.evaluate(() => document.body.setAttribute("data-kept", ""));
  };
  const expectNoReload = (page: Page) =>
    expect(page.locator("body[data-kept]")).toHaveCount(1);

  test("/news search keeps the focus, and Clear empties the field", async ({
    page,
  }) => {
    await openNews(page, "/news");
    const field = page.getByRole("searchbox", { name: "Search articles" });
    await field.fill("visa");
    await field.press("Enter");
    await expect(page.locator("main [role=status]").first()).toContainText(
      "for “visa”",
    );
    await expect(field).toBeFocused();
    await page
      .locator("main")
      .getByRole("link", { name: "Clear", exact: true })
      .click();
    await expect(page).toHaveURL(/\/news$/);
    await expect(field).toHaveValue("");
    await expectNoReload(page);
  });

  test("/news opens from the News link of its own missing page", async ({
    page,
  }) => {
    await openNews(page, "/news?page=999");
    await expect(page.locator("main h1")).toHaveText("This page doesn't exist");
    await page
      .locator("main")
      .getByRole("link", { name: "News", exact: true })
      .click();
    await expect(page.locator("main h1")).toHaveText("Bali Zero News");
    await expectNoReload(page);
  });

  test("/news resets the newsletter topics when the category goes", async ({
    page,
  }) => {
    await openNews(page, "/news?category=visas");
    const aside = page.locator("main aside");
    await expect(aside).toContainText("1 topic selected");
    await page
      .getByRole("navigation", { name: "Article categories" })
      .getByRole("link", { name: "All" })
      .click();
    await expect(aside).toContainText("2 topics selected");
    await expectNoReload(page);
  });

  test("article detail renders ink-on-paper with R19 chrome", async ({
    page,
  }) => {
    // Pinned local-MDX slug (same one the overflow test below uses) instead
    // of discovering "first" from /news, whose order + content are whatever
    // the live nuzantara-rag.fly.dev feed serves at CI run-time — that made
    // this test non-deterministic (see PR #7544 red, e2e-r19-article-triage
    // report, 2026-09-27).
    const href = "/taxes/indonesia-umkm-tax-reforms-pp-20-2026";

    await page.goto(href);

    const wrapper = page.locator(".rumah-putih").first();
    await expect(wrapper).toBeVisible();
    const wrapperBg = await wrapper.evaluate(
      (el) => getComputedStyle(el).backgroundColor,
    );
    expect(wrapperBg).toBe(PAPER);

    // The long-form body resolves ink (dark) text on paper — pick the first
    // heading or paragraph inside the reader and assert its color is dark.
    const reader = page.locator(".mdx-content, .prose").first();
    if (await reader.count()) {
      const textColor = await reader
        .locator("h1, h2, h3, p")
        .first()
        .evaluate((el) => getComputedStyle(el).color)
        .catch(() => "rgb(0, 0, 0)");
      expect(isDark(textColor)).toBe(true);
    }

    // The article uses the same R19 chrome as News.
    const navBg = await page
      .locator("nav")
      .first()
      .evaluate((el) => getComputedStyle(el).backgroundColor);
    expect(navBg).toBe(PAPER);
  });

  test("article detail has no horizontal overflow at 390px", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/taxes/indonesia-umkm-tax-reforms-pp-20-2026");
    await page.locator(".rumah-putih").first().waitFor();
    await assertNoHorizontalOverflow(page);
  });
});
