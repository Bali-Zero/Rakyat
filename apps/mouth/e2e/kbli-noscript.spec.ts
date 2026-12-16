import { expect, test, type BrowserContext } from "@playwright/test";

test.use({ serviceWorkers: "block", hasTouch: true });

async function blockSubmissions(context: BrowserContext, origin: string) {
  await context.route("**/*", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin !== origin) return route.abort();
    if (req.method() !== "GET" || url.pathname.startsWith("/api/"))
      return route.fulfill({ json: { ok: true } });
    return route.continue();
  });
}

test("@offline KBLI renders only the interactive page with scripts enabled", async ({
  page,
  context,
  baseURL,
}) => {
  await blockSubmissions(context, new URL(baseURL!).origin);
  await page.setViewportSize({ width: 320, height: 740 });
  await page.goto("/kbli/01111");
  await page.getByRole("button", { name: "Open menu" }).tap();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  await expect(page.locator("[data-kbli-static]")).toHaveCount(0);
  await expect(page.locator("[data-nav-actions] a")).toContainText("01111");
});

test.describe("@offline KBLI without JavaScript", () => {
  test.use({ javaScriptEnabled: false });

  test("does not invent a reference for an unresolved code", async ({
    context,
    page,
    baseURL,
  }) => {
    await blockSubmissions(context, new URL(baseURL!).origin);
    await page.goto("/kbli/99999");
    await expect(page.locator("[data-kbli-static]")).toHaveCount(0);
    await expect(page.locator('a[href*="wa.me"][href*="99999"]')).toHaveCount(
      0,
    );
  });

  for (const [code, width] of [
    ["01111", 320],
    ["56303", 390],
  ] as const) {
    test(`shows a native contact for ${code} at ${width}px`, async ({
      context,
      page,
      baseURL,
    }) => {
      const origin = new URL(baseURL!).origin;
      const contacts: string[] = [];
      const submissions: string[] = [];
      const referrers: (string | undefined)[] = [];
      await context.route("**/*", async (route) => {
        const req = route.request();
        const url = new URL(req.url());
        if (url.hostname === "wa.me") {
          contacts.push(url.href);
          referrers.push(req.headers().referer);
          return route.fulfill({
            contentType: "text/html",
            body: "Intercepted",
          });
        }
        if (url.origin !== origin) return route.abort();
        if (req.method() !== "GET" || url.pathname.startsWith("/api/")) {
          submissions.push(url.pathname);
          return route.abort();
        }
        return route.continue();
      });

      await page.setViewportSize({ width, height: 740 });
      await page.goto(`/kbli/${code}?utm_source=partner&note=ignoreme`);
      const contact = page.getByRole("link", { name: /WhatsApp/ });
      await expect(contact).toBeInViewport({ ratio: 1, timeout: 4000 });
      await expect(page.getByRole("status", { name: "Loading" })).toBeHidden();
      const sheet = page.getByRole("main");
      await expect(sheet).toHaveCount(1);
      await expect(sheet).toContainText(`KBLI ${code}`);
      await expect(sheet.getByRole("heading", { level: 1 })).toHaveText(/\S/);
      await expect(sheet.locator('[lang="id"]')).toHaveText(/\S/);
      expect((await contact.boundingBox())!.height).toBeGreaterThanOrEqual(44);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
      const destination = new URL((await contact.getAttribute("href"))!);
      expect(destination.searchParams.get("text")).toContain(`KBLI ${code}`);
      expect(destination.searchParams.get("utm_campaign")).toBe("kbli");
      expect(destination.href).not.toMatch(/partner|ignoreme/);
      expect(contacts).toEqual([]);
      await page.keyboard.press("Tab");
      await expect(contact).toBeFocused();
      if (width === 320) await page.keyboard.press("Enter");
      else await contact.tap();
      await expect.poll(() => contacts.length).toBe(1);
      expect(contacts[0] === destination.href).toBe(true);
      expect(referrers).toEqual([undefined]);
      expect(submissions).toEqual([]);
    });
  }
});
