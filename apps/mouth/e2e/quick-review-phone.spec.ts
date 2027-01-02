import { expect, test, type BrowserContext } from "@playwright/test";

// The quick review on a phone: after a decision the NEXT document is on the screen.
// Invented names and numbers only.

test.use({
  viewport: { width: 390, height: 844 },
  isMobile: true,
  hasTouch: true,
  serviceWorkers: "block",
});

// The same clients on the first two: the next screen looks like the one before.
const CLIENTS = [
  { client_id: 101, full_name: "Ada Example", nationality: "XX" },
  { client_id: 102, full_name: "Ben Example", nationality: "XX" },
];
const DOCS = [
  "Two clients share the phone it came from.",
  "The name matches two cards. No number confirms either.",
  "Sent from a shared line.",
].map((why, i) => ({
  proposal_id: i + 1,
  doc_type: "passport",
  why,
  clients: CLIENTS,
}));

// The full queue under the quick screen, as in Kita. Without it the page is too short to stay
// at the buttons, and it would come back to the top by itself.
const QUEUE = Array.from({ length: 15 }, (_, i) => ({
  ...DOCS[i % DOCS.length],
  proposal_id: i + 1,
  decision: "NO_MATCH",
  source: "drive",
  status: "review_pending",
  received_by: null,
  entity_candidates: [],
  extracted_fields: {},
}));

// A tall page, so that the screen has to scroll. Its width says which one it is.
const picture = (id: number) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${600 + id}" height="2000">` +
  `<rect width="100%" height="100%" fill="#ddd"/>` +
  `<text x="40" y="200" font-size="90">Sample ${id}</text></svg>`;

/** Answers what the screen needs, refuses the rest and keeps every intake write. */
async function stubApi(context: BrowserContext) {
  const writes: Array<[string, unknown]> = [];
  const refused: string[] = [];
  let waiting = DOCS;

  await context.route(
    (url) => url.pathname.startsWith("/api/"),
    async (route) => {
      const request = route.request();
      const { pathname } = new URL(request.url());
      const path = pathname.replace("/api/intake/", "");

      if (request.method() === "GET") {
        if (path === "gate/status")
          return route.fulfill({
            json: {
              blocked: false,
              sections: {
                documents: { count: 0, blocking: false },
                late_note: { count: 0, blocking: false },
                deadlines: { count: 0, blocking: false },
              },
              as_of: new Date().toISOString(),
            },
          });
        if (path === "review/ready")
          return route.fulfill({
            json: { items: waiting, total: waiting.length },
          });
        if (path === "review/queue")
          return route.fulfill({
            json: { items: QUEUE, total: QUEUE.length },
          });
        if (path === "review/parked")
          return route.fulfill({
            json: {
              total: 1,
              days: 30,
              items: [
                {
                  proposal_id: 9,
                  doc_type: "invoice",
                  why: "One of our own invoices.",
                  created_at: "2027-01-02T10:00:00+00:00",
                },
              ],
            },
          });
        if (path === "review/document-categories")
          return route.fulfill({ json: { items: [] } });
        const blob = /^review\/(\d+)\/blob$/.exec(path);
        if (blob)
          return route.fulfill({
            contentType: "image/svg+xml",
            body: picture(Number(blob[1])),
          });
      } else if (pathname.startsWith("/api/intake/")) {
        writes.push([
          `${request.method()} ${pathname}`,
          request.postDataJSON(),
        ]);
        if (path === "review/1/claim")
          return route.fulfill({ json: { claim_token: "claim-1" } });
        if (path === "review/1/approve") {
          waiting = DOCS.slice(1);
          return route.fulfill({
            json: { outcome: "committed", status: "routed", dry_run: false },
          });
        }
      }
      if (pathname.startsWith("/api/intake/")) refused.push(pathname);
      return route.fulfill({ status: 404, json: { detail: "Not mocked" } });
    },
  );
  return { writes, refused };
}

test("@offline quick review on a phone shows the next document after a decision", async ({
  page,
  context,
}, testInfo) => {
  await page.addInitScript(() => {
    localStorage.setItem("auth_token", "e2e-mock-token");
    localStorage.setItem(
      "user_profile",
      JSON.stringify({
        id: "e2e-team",
        email: "team@example.test",
        name: "E2E team",
        role: "team",
        status: "active",
      }),
    );
  });
  const api = await stubApi(context);
  const snap = async (name: string) =>
    testInfo.attach(name, {
      body: await page.screenshot(),
      contentType: "image/png",
    });

  await page.goto("/review");

  const quick = page.getByRole("region", { name: "Quick review" });
  const title = quick.getByRole("heading", { name: /^passport$/i });
  const image = quick.getByRole("img", { name: "passport" });
  const ada = quick.getByRole("button", { name: /Ada Example/ });
  await expect(quick.getByText(DOCS[0].why)).toBeVisible();
  await expect(quick.getByText("3 documents to settle")).toBeVisible();
  await expect(image).toHaveJSProperty("naturalWidth", 601);
  const aside = page.getByRole("button", {
    name: /Set aside by the system: 1 document in the last 30 days/,
  });
  await expect(aside).toHaveAttribute("aria-expanded", "false");
  for (const name of [
    /Ada Example/,
    /Ben Example/,
    "Someone else",
    "Not a client document",
    "Skip for now",
  ])
    await expect(quick.getByRole("button", { name })).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);

  // Down to the buttons: the top of the document is no longer on the screen.
  await ada.evaluate((el) => el.scrollIntoView({ block: "center" }));
  await expect(title).not.toBeInViewport();
  await snap("before-decision");
  await ada.tap();
  await expect(
    quick.getByText("File this passport on Ada Example's card?"),
  ).toBeVisible();
  expect(api.writes).toEqual([]);
  // A tap on a button that is not ready yet is tried again with a scroll each time.
  const yes = quick.getByRole("button", { name: "Yes, file it" });
  await expect(yes).toBeEnabled();
  await yes.tap();

  await expect(quick.getByText(DOCS[1].why)).toBeInViewport();
  const done = quick.getByText("Done: the passport is on Ada Example's card.");
  await expect(done).toBeInViewport();
  await expect(quick.getByText("2 documents to settle")).toBeInViewport();
  await expect(title).toBeInViewport({ ratio: 1 });
  await expect(image).toHaveJSProperty("naturalWidth", 602);
  await expect(image).toBeInViewport({ ratio: 0.9 });
  // Not under the bar that stays at the top.
  const bar = await page.getByRole("banner").boundingBox();
  for (const seen of [done, title])
    expect((await seen.boundingBox())!.y).toBeGreaterThanOrEqual(
      bar!.y + bar!.height,
    );
  await snap("after-decision");

  expect(api.writes).toEqual([
    ["POST /api/intake/review/1/claim", {}],
    [
      "POST /api/intake/review/1/approve",
      { claim_token: "claim-1", client_id: 101, practice_id: null },
    ],
  ]);
  expect(api.refused).toEqual([]);
});
