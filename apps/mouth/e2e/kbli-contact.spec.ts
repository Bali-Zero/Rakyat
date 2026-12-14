import { expect, test } from "@playwright/test";

test.use({ serviceWorkers: "block", hasTouch: true });

for (const [via, capture] of [
  ["header", true],
  ["drawer", false],
] as const) {
  test(`@offline KBLI ${via} carries the viewed code to WhatsApp`, async ({
    page,
    context,
    baseURL,
  }) => {
    const origin = new URL(baseURL!).origin;
    const tracked = "https://wa.me/?text=synthetic";
    const leads: unknown[] = [];
    const visits: string[] = [];
    const clicks: unknown[] = [];
    const drawer: unknown[] = [];

    // Intercept the whole browser context, including analytics and new tabs.
    await context.route("**/*", async (route) => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.hostname === "wa.me") {
        visits.push(url.href);
        return route.fulfill({ contentType: "text/html", body: "Intercepted" });
      }
      if (url.origin !== origin) return route.abort();
      if (url.pathname === "/api/lead/capture") {
        leads.push(req.postDataJSON());
        return route.fulfill({
          status: capture ? 201 : 503,
          json: capture
            ? { lead_intent_id: "li_synthetic", whatsapp_url: tracked }
            : {},
        });
      }
      if (
        url.pathname === "/api/analytics/funnel-event" &&
        req.method() === "POST"
      ) {
        const body = req.postDataJSON();
        if (body.event === "lead_whatsapp_cta") clicks.push(body);
        if (body.event === "kbli_whatsapp_cta") drawer.push(body.payload);
      }
      if (url.pathname.startsWith("/api/") || req.method() !== "GET")
        return route.fulfill({ json: { ok: true } });
      return route.continue();
    });

    await page.setViewportSize({ width: 390, height: 844 });
    const first = page.waitForResponse(
      (r) => new URL(r.url()).pathname === "/api/funnel/session/touch",
    );
    await page.goto("/kbli/56303?utm_source=partner&note=ignoreme");
    const entry = (await first).request().postDataJSON();
    expect(entry.step_state.first_touch.utm_source).toBe("partner");
    await page.evaluate(() => document.fonts.ready);
    const header = page.locator("[data-nav-actions] a");
    if (via === "header") {
      for (const width of [320, 390, 767, 768, 1280]) {
        await page.setViewportSize({ width, height: 844 });
        await expect(header).toBeInViewport({ ratio: 1, timeout: 3000 });
        expect((await header.boundingBox())!.height).toBeGreaterThanOrEqual(44);
        await header.tap({ trial: true });
      }
      await page.setViewportSize({ width: 320, height: 740 });
    } else {
      await page.getByRole("button", { name: "Open menu" }).tap();
      await expect(page.getByRole("link", { name: "Login" })).toBeVisible();
    }
    const contact =
      via === "header"
        ? header
        : page.getByRole("dialog").getByRole("link", { name: /WhatsApp/i });
    await expect(contact).toContainText("56303", { timeout: 3000 });
    const fallback = new URL((await contact.getAttribute("href"))!);
    expect(fallback.searchParams.get("text")).toContain("KBLI 56303");
    expect(fallback.searchParams.get("utm_campaign")).toBe("kbli");
    expect(fallback.href).not.toMatch(/partner|ignoreme/);
    expect(leads).toEqual([]);
    expect(drawer).toEqual([]);
    await contact.tap();
    await expect.poll(() => visits.length).toBe(1);
    expect(visits[0] === (capture ? tracked : fallback.href)).toBe(true);
    expect(leads).toEqual([
      {
        source: "kbli_navigator",
        context: { code: "56303" },
        result_hash: "56303",
        whatsapp_context: [{ label: "KBLI", value: "56303" }],
        utm: { page: "/kbli/56303" },
      },
    ]);
    expect(drawer).toEqual(via === "drawer" ? [{ trigger: "drawer" }] : []);
    await expect
      .poll(() => clicks)
      .toEqual([
        expect.objectContaining({
          session_id: entry.session_id,
          payload: expect.objectContaining({
            source: "kbli_navigator",
            captured: capture,
            result_ref: "56303",
          }),
        }),
      ]);
  });
}
