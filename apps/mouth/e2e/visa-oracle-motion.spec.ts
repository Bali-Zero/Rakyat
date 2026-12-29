import { expect, test } from "@playwright/test";
import { translate } from "../src/app/(visa-oracle)/visa-oracle/_lib/i18n";
import { atlasCopy } from "../src/app/(visa-oracle)/visa-oracle/_lib/atlas-scenes";

for (const lang of ["en", "id"] as const) {
  for (const reduced of [false, true]) {
    test(
      "explaining a question respects " +
        (reduced ? "reduced motion" : "the pause control") +
        " in " +
        lang,
      async ({ page, baseURL }) => {
        const origin = new URL(baseURL!).origin;
        await page.route("**/*", (route) => {
          const req = route.request();
          return ["GET", "HEAD"].includes(req.method()) &&
            new URL(req.url()).origin === origin
            ? route.continue()
            : route.abort();
        });
        if (lang === "id")
          await page.setViewportSize({ width: 390, height: 844 });
        await page.emulateMedia({
          reducedMotion: reduced ? "reduce" : "no-preference",
        });
        await page.goto("/visa-oracle?lang=" + lang);
        const root = page.locator(".oracle-root");
        const toggle = page.getByTitle(atlasCopy(lang, "tools.pause"));
        if (reduced) await expect(toggle).toHaveCount(0);
        else await toggle.click();
        await expect(root).toHaveAttribute("data-motion", "paused");
        await page
          .getByRole("button", {
            name: translate(lang, "framing.cta"),
            exact: true,
          })
          .click();
        const why = page.locator(".oracle-whyweask__trigger");
        const panel = page.locator(".oracle-whyweask__panel");
        await expect(why).toHaveAttribute("aria-expanded", "false");
        // Catch movement on the first frame too. Waiting for the panel to
        // settle before measuring would let an animated disclosure pass.
        const snapshot = await why.evaluate((button) => {
          if (!(button instanceof HTMLButtonElement)) throw Error("disclosure");
          button.focus();
          button.click();
          return new Promise((resolve) =>
            requestAnimationFrame(() => {
              const panel = document.querySelector<HTMLElement>(
                ".oracle-whyweask__panel",
              )!;
              resolve({
                focus: button === document.activeElement,
                controls: button.getAttribute("aria-controls") === panel.id,
                visible:
                  panel.offsetHeight > 0 &&
                  panel.offsetHeight >= panel.scrollHeight - 1,
                still:
                  panel
                    .closest(".oracle-whyweask")!
                    .getAnimations({ subtree: true }).length === 0,
                opacity: getComputedStyle(panel).opacity,
              });
            }),
          );
        });
        expect(snapshot).toEqual({
          focus: true,
          controls: true,
          visible: true,
          still: true,
          opacity: "1",
        });
        await expect(panel).toBeVisible();
        if (!reduced) {
          await page.getByTitle(atlasCopy(lang, "tools.resume")).click();
          await expect(root).toHaveAttribute("data-motion", "on");
          expect(
            await panel.evaluate(
              (el) =>
                el.closest(".oracle-whyweask")!.getAnimations({ subtree: true })
                  .length,
            ),
          ).toBe(0);
          await toggle.click();
        }
        await why.press("Space");
        await expect(why).toBeFocused();
        await expect(why).toHaveAttribute("aria-expanded", "false");
        await expect(panel).toHaveCount(0);
      },
    );
  }
}
