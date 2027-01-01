import { expect, test } from "@playwright/test";

test("Visa Oracle has one install identity, distinct from the portal", async ({
  page,
  browserName,
}) => {
  await page.route("**/api/**", (route) => route.abort());
  const entry = await page.goto("/visa-oracle?lang=id");
  expect(entry?.headers()["cache-control"]).toContain("no-store");
  const manifestPath = "/static/visa-oracle/manifest.webmanifest";
  const link = page.locator('link[rel="manifest"]');
  await expect(link).toHaveCount(1);
  await expect(link).toHaveAttribute("href", manifestPath);
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute(
    "content",
    /\bindex\b.*\bfollow\b/,
  );
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute(
    "href",
    "https://balizero.com/visa-oracle",
  );

  const manifest = await page.request.get(manifestPath);
  expect(manifest.status()).toBe(200);
  expect(manifest.headers()["content-type"]).toMatch(
    /^application\/(manifest\+json|json)\b/,
  );
  const app = await manifest.json();
  expect(app).toMatchObject({
    id: "/visa-oracle",
    start_url: "/visa-oracle",
    scope: "/visa-oracle",
    name: "Visa Oracle · Bali Zero",
    short_name: "Visa Oracle",
    display: "standalone",
  });
  await expect(page.locator('meta[name="theme-color"]')).toHaveAttribute(
    "content",
    app.theme_color,
  );
  await expect(
    page.locator('meta[name="apple-mobile-web-app-title"]'),
  ).toHaveAttribute("content", app.short_name);
  for (const size of [192, 512]) {
    const icon = app.icons.find(
      (item: { sizes: string }) => item.sizes === `${size}x${size}`,
    );
    expect(icon).toMatchObject({ type: "image/png", purpose: "any" });
    expect(icon.src).toMatch(/^\/(static\/visa-oracle|assets\/logo)\//);
    const dimensions = await page.evaluate(async (src) => {
      const image = new Image();
      image.src = src;
      await image.decode();
      return [image.naturalWidth, image.naturalHeight];
    }, icon.src);
    expect(dimensions).toEqual([size, size]);
  }

  // Both entry points keep the existing network-only worker.
  const activeWorkers = () =>
    page.evaluate(async () =>
      (await navigator.serviceWorker.getRegistrations()).map(
        (registration) => registration.active?.scriptURL,
      ),
    );
  const rootWorker = new URL("/sw.js", page.url()).href;
  if (browserName === "chromium") {
    await expect.poll(activeWorkers).toEqual([rootWorker]);
  }
  await page.goto("/portal/login-upgraded");
  await expect(link).toHaveCount(1);
  await expect(link).toHaveAttribute("href", "/manifest.webmanifest");
  const portal = await (await page.request.get("/manifest.webmanifest")).json();
  expect(portal.start_url).toBe("/portal");
  expect(portal.id ?? portal.start_url).not.toBe(app.id);
  if (browserName === "chromium") {
    await expect.poll(activeWorkers).toEqual([rootWorker]);
  }
});
