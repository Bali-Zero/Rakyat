import { test, expect } from "@playwright/test";

test.use({ serviceWorkers: "block" });

for (const capture of [true, false]) {
  test(`@offline Visa Clock fits the phone and opens the ${capture ? "tracked" : "fallback"} help link`, async ({
    page,
    context,
    baseURL,
  }) => {
    const origin = new URL(baseURL!).origin;
    const leads: unknown[] = [];
    const outgoing: string[] = [];
    const clicks: unknown[] = [];
    const timeline: unknown[] = [];
    const tracked = "https://wa.me/?text=synthetic";
    // Cover new tabs too. No WhatsApp navigation, analytics beacon, lead or
    // calculator submission is permitted beyond this context.
    await context.route("**/*", async (route) => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.hostname === "wa.me") {
        outgoing.push(url.href);
        return route.fulfill({ contentType: "text/html", body: "Intercepted" });
      }
      if (url.origin !== origin) return route.abort();
      if (
        url.pathname === "/api/analytics/funnel-event" &&
        req.method() === "POST"
      ) {
        const body = req.postDataJSON();
        if (body.event === "lead_whatsapp_cta") clicks.push(body.payload);
      }
      if (url.pathname === "/api/lead/capture") {
        leads.push(req.postDataJSON());
        return route.fulfill({
          status: capture ? 201 : 503,
          json: capture
            ? { lead_intent_id: "li_synthetic", whatsapp_url: tracked }
            : {},
        });
      }
      if (url.pathname === "/api/visa/clock") {
        timeline.push(req.postDataJSON());
        return route.fulfill({ status: 503, json: {} });
      }
      if (url.pathname.startsWith("/api/") || req.method() !== "GET")
        return route.fulfill({ json: { ok: true } });
      return route.continue();
    });

    await page.setViewportSize({ width: 390, height: 844 });
    const first = page.waitForResponse(
      (r) => new URL(r.url()).pathname === "/api/funnel/session/touch",
    );
    await page.goto("/visa/clock?utm_source=partner");
    expect(
      (await first).request().postDataJSON().step_state.first_touch.utm_source,
    ).toBe("partner");
    const visa = page.getByLabel("Visa type");
    const date = page.getByLabel("Entry date");
    const submit = page.getByRole("button", { name: "Show my timeline" });
    const help = page.getByRole("button", { name: /Not sure which visa/i });
    const today = new Date().toISOString().slice(0, 10);
    await date.fill(today);
    await visa.selectOption("E33G");
    await expect(visa.locator("option")).toHaveCount(14);
    await expect(page.locator("form > p").first()).toHaveText(
      "E33G Remote Worker / Digital Nomad KITAS",
    );
    await page.evaluate(() => document.fonts.ready);
    for (const width of [320, 360, 390, 430, 768, 1280]) {
      await page.setViewportSize({ width, height: 844 });
      const size = await page.evaluate(
        () => document.documentElement.scrollWidth,
      );
      expect(size).toBeLessThanOrEqual(width);
      await expect(submit).toBeInViewport({ ratio: 1 });
      for (const control of [date, visa, submit, help]) {
        const rect = (await control.boundingBox())!;
        expect(rect.x).toBeGreaterThanOrEqual(0);
        expect(rect.x + rect.width).toBeLessThanOrEqual(width);
        expect(rect.height).toBeGreaterThanOrEqual(44);
      }
    }
    await page.setViewportSize({ width: 320, height: 740 });
    await submit.click();
    await expect(page.locator("form").getByRole("alert")).toContainText(
      "try again",
    );
    expect(timeline).toEqual([
      { visa_type: "E33G", entry_date: today, in_country_now: true },
    ]);
    await expect(visa).toHaveValue("E33G");
    await expect(date).toHaveValue(today);
    await help.click();
    const link = page.getByRole("link", {
      name: /ask the visa team on WhatsApp/i,
    });
    await expect(link).toBeVisible();
    const fallback = await link.getAttribute("href");
    expect(new URL(fallback!).searchParams.get("utm_campaign")).toBe("visa");
    expect(leads).toEqual([]);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(320);
    await link.click();
    await expect.poll(() => outgoing.length).toBe(1);
    expect(outgoing[0] === (capture ? tracked : fallback)).toBe(true);
    await expect
      .poll(() => clicks)
      .toEqual([
        {
          source: "visa_clock",
          captured: capture,
          ...(capture ? { lead_intent_id: "li_synthetic" } : {}),
        },
      ]);
    expect(leads).toHaveLength(1);
    expect(leads[0]).toMatchObject({
      source: "visa_clock",
      context: { reason: "visa_type_unknown" },
    });
    expect(JSON.stringify(leads)).not.toContain(today);
    expect(JSON.stringify(leads)).not.toContain("E33G");
    expect(timeline).toHaveLength(1);
  });
}
