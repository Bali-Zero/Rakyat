import { afterEach, describe, expect, it, vi } from "vitest";

// The page is a server component: it must read GARUDA_PAYMENTS_LIVE per request and hand
// the result to CheckoutFlow. Codex review (W-L, 2026-09-15): without this file,
// hard-coding `paymentsLive={true}` left every focused test green and would have sent
// real tourists into a sandbox checkout.
vi.mock("./CheckoutFlow", () => ({
  CheckoutFlow: () => <span>Checkout content</span>,
}));

import { render, screen } from "@testing-library/react";
import CheckoutPage from "./page";
import * as layout from "../../layout";

async function renderedProps(resultId = "result-12345678") {
  const element = (await CheckoutPage({
    params: Promise.resolve({ resultId }),
  })) as { props: { resultId: string; paymentsLive: boolean } };
  return element.props;
}

describe("checkout page — payment switch wiring", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("passes paymentsLive=false when GARUDA_PAYMENTS_LIVE is unset", async () => {
    vi.stubEnv("GARUDA_PAYMENTS_LIVE", "");
    expect(await renderedProps()).toEqual({
      resultId: "result-12345678",
      paymentsLive: false,
    });
  });

  it("passes paymentsLive=false for anything but the literal true", async () => {
    for (const value of ["false", "1", "yes", "tru"]) {
      vi.stubEnv("GARUDA_PAYMENTS_LIVE", value);
      expect((await renderedProps()).paymentsLive).toBe(false);
    }
  });

  it("passes paymentsLive=true only for GARUDA_PAYMENTS_LIVE=true, read at request time", async () => {
    vi.stubEnv("GARUDA_PAYMENTS_LIVE", "");
    expect((await renderedProps()).paymentsLive).toBe(false);
    vi.stubEnv("GARUDA_PAYMENTS_LIVE", "true");
    expect((await renderedProps()).paymentsLive).toBe(true);
  });

  it("shows the visitor their quote before the online form without requesting an order", async () => {
    vi.stubEnv("GARUDA_PAYMENTS_LIVE", "true");
    const getQuote = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ verdict: "ACCEPT", price_idr: 750000 }),
    });
    vi.stubGlobal("fetch", getQuote);
    render(
      await CheckoutPage({
        params: Promise.resolve({ resultId: "fixture-quote" }),
      }),
    );
    expect(await screen.findByText(/750.000/)).toBeVisible();
    expect(getQuote).toHaveBeenCalledTimes(1);
    expect(getQuote.mock.calls[0][0]).toBe(
      "/api/visa/voa/eligibility-checks/fixture-quote",
    );
    expect(screen.getByText("Checkout content")).toBeVisible();
  });

  it("never implies the price was verified on a different device", async () => {
    vi.stubEnv("GARUDA_PAYMENTS_LIVE", "true");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: false, status: 404 }),
    );
    render(
      await CheckoutPage({
        params: Promise.resolve({ resultId: "fixture-missing" }),
      }),
    );
    expect(
      await screen.findByText(/review the total on the payment page/i),
    ).toBeVisible();
    expect(document.body.textContent).not.toMatch(/Rp\s*\d/);
  });

  it("does not add a second quote or extra request to assisted checkout", async () => {
    vi.stubEnv("GARUDA_PAYMENTS_LIVE", "false");
    const request = vi.fn();
    vi.stubGlobal("fetch", request);
    render(
      await CheckoutPage({
        params: Promise.resolve({ resultId: "fixture-assisted" }),
      }),
    );
    expect(screen.getByText("Checkout content")).toBeVisible();
    expect(request).not.toHaveBeenCalled();
  });

  it("the /visa/voa segment stays force-dynamic, so the flag is never baked at build", () => {
    expect(layout.dynamic).toBe("force-dynamic");
  });
});
