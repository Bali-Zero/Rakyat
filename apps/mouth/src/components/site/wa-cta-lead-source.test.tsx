/**
 * DAI-270 guard: the site-chrome WhatsApp CTAs are tracked lead handoffs.
 *
 * The masthead CTA and the two home footer links were bare wa.me links that
 * fired only the deprecated `home_whatsapp_cta` event, so a chat started from
 * them carried no lead_source. Each must now POST /api/lead/capture with its
 * own source (`nav_whatsapp` / `footer_whatsapp`, accepted by the backend
 * PublicLeadSource) and keep the home wa.me link as the no-JS fallback.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, fireEvent, waitFor } from "@testing-library/react";

import { buildWhatsAppLink } from "@/lib/whatsapp-utm";
import { NavWhatsAppCTA } from "./NavWhatsAppCTA";
import { Footer } from "./Footer";
import { FooterWhatsAppLink } from "@/components/r19/home/FooterWhatsAppLink";

const trackFunnelEvent = vi.hoisted(() => vi.fn());

vi.mock("@/lib/analytics", () => ({
  trackLeadCreated: vi.fn(),
  trackLeadWhatsAppCTA: vi.fn(),
}));
vi.mock("@balizero/core/analytics", () => ({ trackFunnelEvent }));
vi.mock("@balizero/core/auth", () => ({
  getOrCreateSessionId: () => "sid_test",
}));
vi.mock("@balizero/core/components/BZLogo", () => ({ BZLogo: () => null }));
vi.mock("next/navigation", () => ({ usePathname: () => "/about" }));

const HOME_LINK = buildWhatsAppLink("home");

function lastCaptureBody(): Record<string, unknown> {
  const calls = (global.fetch as unknown as ReturnType<typeof vi.fn>).mock
    .calls;
  expect(calls.length).toBe(1);
  const [url, init] = calls[0] as [string, RequestInit];
  expect(url).toBe("/api/lead/capture");
  return JSON.parse(init.body as string);
}

describe("site-chrome WhatsApp CTAs capture a lead source", () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    vi.clearAllMocks();
    global.fetch = vi.fn(async () => ({
      ok: true,
      json: async () => ({
        lead_intent_id: "li_1",
        whatsapp_url: "https://wa.me/6289000000000?text=tracked",
      }),
    })) as unknown as typeof fetch;
    Object.defineProperty(window, "location", {
      value: { ...window.location, href: "" },
      writable: true,
    });
  });

  afterEach(() => {
    global.fetch = originalFetch;
  });

  it.each([
    ["nav", () => <NavWhatsAppCTA variant="whatsapp" />, "nav_whatsapp"],
    [
      "r19 footer",
      () => <FooterWhatsAppLink>WhatsApp</FooterWhatsAppLink>,
      "footer_whatsapp",
    ],
    ["site footer (home funnel)", () => <Footer />, "footer_whatsapp"],
  ] as const)(
    "%s posts its source and drops home_whatsapp_cta",
    async (_name, ui, source) => {
      const { container } = render(ui());
      const link = container.querySelector<HTMLAnchorElement>(
        `a[data-lead-source="${source}"]`,
      );
      expect(link).not.toBeNull();
      expect(link!.getAttribute("href")).toBe(HOME_LINK);

      fireEvent.click(link!);

      await waitFor(() =>
        expect(window.location.href).toBe(
          "https://wa.me/6289000000000?text=tracked",
        ),
      );
      expect(lastCaptureBody()).toMatchObject({ source });
      expect(trackFunnelEvent).not.toHaveBeenCalledWith(
        "home_whatsapp_cta",
        expect.anything(),
      );
    },
  );
});
