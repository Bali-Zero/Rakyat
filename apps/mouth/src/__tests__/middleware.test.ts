import { describe, it, expect, vi, beforeEach } from "vitest";
import { NextRequest } from "next/server";
import { proxy } from "../proxy";

/**
 * Helper to create NextRequest with proper host header
 * NextRequest in test environment doesn't automatically set host header from URL
 */
function createRequest(
  url: string,
  extraHeaders?: Record<string, string>,
): NextRequest {
  const urlObj = new URL(url);
  return new NextRequest(url, {
    headers: {
      host: urlObj.host,
      ...extraHeaders,
    },
  });
}

describe("Middleware - Multi-domain Routing", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  describe("Static Files and API Routes", () => {
    it("should skip middleware for _next static files", () => {
      const request = createRequest(
        "https://balizero.com/_next/static/chunk.js",
      );
      const response = proxy(request);

      expect(response.headers.get("x-pathname")).toBe("/_next/static/chunk.js");
    });

    it("should skip middleware for API routes", () => {
      const request = createRequest("https://balizero.com/api/auth/login");
      const response = proxy(request);

      expect(response.headers.get("x-pathname")).toBe("/api/auth/login");
    });

    it("should skip middleware for files with extensions", () => {
      const request = createRequest("https://balizero.com/favicon.ico");
      const response = proxy(request);

      expect(response.headers.get("x-pathname")).toBe("/favicon.ico");
    });
  });

  describe("Mobile Domain Redirect (mo.balizero.com)", () => {
    it("should redirect mo.balizero.com to balizero.com with 301", () => {
      const request = createRequest(
        "https://mo.balizero.com/immigration/kitas",
      );
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://balizero.com/immigration/kitas",
      );
    });

    it("should redirect www.mo.balizero.com to balizero.com", () => {
      const request = createRequest("https://www.mo.balizero.com/business");
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://balizero.com/business",
      );
    });

    it("should preserve query parameters in mobile redirect", () => {
      const request = createRequest(
        "https://mo.balizero.com/services?category=visa",
      );
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://balizero.com/services?category=visa",
      );
    });
  });

  describe("Development and Fly.dev Environments", () => {
    it("should allow all routes on localhost", () => {
      const request = createRequest("http://localhost:3000/dashboard");
      const response = proxy(request);

      expect(response.status).not.toBe(301);
      expect(response.status).not.toBe(307);
      expect(response.headers.get("x-pathname")).toBe("/dashboard");
    });

    it("should allow all routes on 127.0.0.1", () => {
      const request = createRequest("http://127.0.0.1:3000/login");
      const response = proxy(request);

      expect(response.status).not.toBe(301);
      expect(response.headers.get("x-pathname")).toBe("/login");
    });

    it("can enforce the production portal guard in the isolated QA runtime", () => {
      vi.stubEnv("MY_PORTAL_PRODLIKE_ENFORCE_MIDDLEWARE", "1");
      try {
        const request = createRequest(
          "http://127.0.0.1:3101/portal/process?view=active",
        );
        const response = proxy(request);

        expect(response.status).toBe(307);
        expect(response.headers.get("location")).toBe(
          "http://127.0.0.1:3101/portal/login-upgraded?redirect=%2Fportal%2Fprocess%3Fview%3Dactive",
        );
      } finally {
        vi.unstubAllEnvs();
      }
    });

    it("should allow all routes on fly.dev", () => {
      const request = createRequest("https://app.fly.dev/clients");
      const response = proxy(request);

      expect(response.status).not.toBe(301);
      expect(response.headers.get("x-pathname")).toBe("/clients");
    });
  });

  describe("Portal Domain (my.balizero.com)", () => {
    it("redirects an anonymous protected deep link before the client renders", () => {
      const request = createRequest("https://my.balizero.com/portal/dashboard");
      const response = proxy(request);

      expect(response.status).toBe(307);
      expect(response.headers.get("location")).toBe(
        "https://my.balizero.com/portal/login-upgraded?redirect=%2Fportal%2Fdashboard",
      );
    });

    it("preserves the protected path and query in the login redirect", () => {
      const request = createRequest(
        "https://my.balizero.com/portal/vault?folder=annual",
      );
      const response = proxy(request);

      expect(response.status).toBe(307);
      expect(response.headers.get("location")).toBe(
        "https://my.balizero.com/portal/login-upgraded?redirect=%2Fportal%2Fvault%3Ffolder%3Dannual",
      );
    });

    it("allows protected portal routes when the httpOnly session cookie exists", () => {
      const request = createRequest(
        "https://my.balizero.com/portal/dashboard",
        { cookie: "nz_access_token=synthetic-session-token" },
      );
      const response = proxy(request);

      expect(response.status).not.toBe(301);
      expect(response.status).not.toBe(307);
      expect(response.headers.get("x-pathname")).toBe("/portal/dashboard");
    });

    it.each([
      "/portal/login",
      "/portal/login-upgraded",
      "/portal/forgot-password",
      "/portal/register",
      "/portal/magic-link",
      "/portal/magic?token=synthetic",
    ])("allows public portal route %s without a session", (path) => {
      const request = createRequest(`https://my.balizero.com${path}`);
      const response = proxy(request);

      expect(response.status).not.toBe(301);
      expect(response.status).not.toBe(307);
    });

    it("should redirect root to /portal/login on portal domain", () => {
      const request = createRequest("https://my.balizero.com/");
      const response = proxy(request);

      expect(response.status).toBe(307);
      expect(response.headers.get("location")).toContain("/portal/login");
    });

    it("should redirect non-portal routes to public domain", () => {
      const request = createRequest(
        "https://my.balizero.com/immigration/kitas",
      );
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://balizero.com/immigration/kitas",
      );
    });

    it("should preserve query params when redirecting from portal domain", () => {
      const request = createRequest(
        "https://my.balizero.com/services?type=visa",
      );
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://balizero.com/services?type=visa",
      );
    });

    it("does not classify a lookalike hostname as the portal domain", () => {
      const request = createRequest("https://notmy.balizero.com/private");
      const response = proxy(request);

      expect(response.status).not.toBe(301);
      expect(response.status).not.toBe(307);
    });

    it("normalizes a host port before exact portal classification", () => {
      const request = createRequest(
        "https://my.balizero.com:8443/portal/dashboard",
        { cookie: "nz_access_token=synthetic-session-token" },
      );
      const response = proxy(request);

      expect(response.status).not.toBe(301);
      expect(response.status).not.toBe(307);
      expect(response.headers.get("x-pathname")).toBe("/portal/dashboard");
    });
  });

  describe("Public Domain (balizero.com)", () => {
    it("should redirect /portal routes to portal domain with 301", () => {
      const request = createRequest("https://balizero.com/portal/dashboard");
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://my.balizero.com/portal/dashboard",
      );
    });

    it("should redirect /login to app domain", () => {
      const request = createRequest("https://balizero.com/login");
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://kita.balizero.com/login",
      );
    });

    it("should redirect /dashboard to app domain", () => {
      const request = createRequest("https://balizero.com/dashboard");
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://kita.balizero.com/dashboard",
      );
    });

    it("should redirect /clients to app domain", () => {
      const request = createRequest("https://balizero.com/clients");
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://kita.balizero.com/clients",
      );
    });

    it("should redirect /chat to app domain", () => {
      const request = createRequest("https://balizero.com/chat");
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://kita.balizero.com/chat",
      );
    });

    it("should redirect /admin to app domain", () => {
      const request = createRequest("https://balizero.com/admin");
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://kita.balizero.com/admin",
      );
    });

    it("should redirect /insights/* to root path for backward compatibility", () => {
      const request = createRequest(
        "https://balizero.com/insights/immigration",
      );
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toContain("/immigration");
    });

    it("should allow public category routes", () => {
      // Use a non-redirected category (visas is the canonical name after rename)
      const request = createRequest("https://balizero.com/visas/kitas");
      const response = proxy(request);

      expect(response.status).not.toBe(301);
      expect(response.status).not.toBe(307);
      expect(response.headers.get("x-pathname")).toBe("/visas/kitas");
    });

    it("should allow /services routes", () => {
      const request = createRequest(
        "https://balizero.com/services/visa-assistance",
      );
      const response = proxy(request);

      expect(response.status).not.toBe(301);
      expect(response.headers.get("x-pathname")).toBe(
        "/services/visa-assistance",
      );
    });

    it("should allow /contact route", () => {
      const request = createRequest("https://balizero.com/contact");
      const response = proxy(request);

      expect(response.status).not.toBe(301);
      expect(response.headers.get("x-pathname")).toBe("/contact");
    });

    it("should preserve query params when redirecting internal routes", () => {
      const request = createRequest(
        "https://balizero.com/dashboard?tab=analytics",
      );
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://kita.balizero.com/dashboard?tab=analytics",
      );
    });
  });

  describe("App Domain (kita.balizero.com)", () => {
    it("should redirect /portal routes to portal domain with 301", () => {
      const request = createRequest(
        "https://kita.balizero.com/portal/documents",
      );
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://my.balizero.com/portal/documents",
      );
    });

    it("should redirect root to /login on app domain", () => {
      const request = createRequest("https://kita.balizero.com/");
      const response = proxy(request);

      expect(response.status).toBe(307);
      expect(response.headers.get("location")).toContain("/login");
    });

    it("should redirect public category pages to public domain", () => {
      const request = createRequest(
        "https://kita.balizero.com/immigration/kitas",
      );
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://balizero.com/immigration/kitas",
      );
    });

    it("should redirect /services to public domain", () => {
      const request = createRequest("https://kita.balizero.com/services");
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://balizero.com/services",
      );
    });

    it("should allow /services/api routes on app domain", () => {
      const request = createRequest(
        "https://kita.balizero.com/services/api/endpoint",
      );
      const response = proxy(request);

      expect(response.status).not.toBe(307);
      expect(response.headers.get("x-pathname")).toBe("/services/api/endpoint");
    });

    it("should redirect /contact to public domain", () => {
      const request = createRequest("https://kita.balizero.com/contact");
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://balizero.com/contact",
      );
    });

    it("should redirect /team to public domain", () => {
      const request = createRequest("https://kita.balizero.com/team");
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://balizero.com/team",
      );
    });

    it("should allow /lkpm on the app domain", () => {
      // W-C workspace session gate: a workspace route now needs the session
      // cookie to be served at all — added here rather than dropping the
      // assertion, since the assertion is still true for an authenticated
      // request.
      const request = createRequest("https://kita.balizero.com/lkpm", {
        cookie: "nz_access_token=synthetic-session-token",
      });
      const response = proxy(request);

      expect(response.status).not.toBe(301);
      expect(response.headers.get("x-pathname")).toBe("/lkpm");
    });

    it("should allow internal app routes", () => {
      // W-C workspace session gate: same as /lkpm above.
      const request = createRequest("https://kita.balizero.com/dashboard", {
        cookie: "nz_access_token=synthetic-session-token",
      });
      const response = proxy(request);

      expect(response.status).not.toBe(301);
      expect(response.status).not.toBe(307);
      expect(response.headers.get("x-pathname")).toBe("/dashboard");
    });

    it("should allow /clients route", () => {
      // W-C workspace session gate: same as /lkpm above.
      const request = createRequest("https://kita.balizero.com/clients", {
        cookie: "nz_access_token=synthetic-session-token",
      });
      const response = proxy(request);

      expect(response.status).not.toBe(307);
      expect(response.headers.get("x-pathname")).toBe("/clients");
    });

    it("should preserve query params when redirecting to public domain", () => {
      const request = createRequest(
        "https://kita.balizero.com/immigration?lang=en",
      );
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://balizero.com/immigration?lang=en",
      );
    });
  });

  describe("Pathname Header", () => {
    it("should always set x-pathname header", () => {
      // Use a non-redirected route (visas is canonical after category rename)
      const request = createRequest("https://balizero.com/visas/kitas");
      const response = proxy(request);

      expect(response.headers.get("x-pathname")).toBe("/visas/kitas");
    });

    it("should set x-pathname header even for redirects on public domain", () => {
      const request = createRequest("https://balizero.com/login");
      const response = proxy(request);

      expect(response.headers.get("x-pathname")).toBe("/login");
      expect(response.status).toBe(301);
    });
  });

  describe("Edge Cases", () => {
    it("should handle missing host header gracefully", () => {
      const request = new NextRequest("https://balizero.com/test");
      // Don't set host header - simulates missing header

      expect(() => proxy(request)).not.toThrow();
    });

    it("should handle nested internal routes on public domain", () => {
      const request = createRequest(
        "https://balizero.com/dashboard/analytics/reports",
      );
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://kita.balizero.com/dashboard/analytics/reports",
      );
    });

    it("should handle chat subroutes on public domain", () => {
      const request = createRequest(
        "https://balizero.com/chat/conversation/123",
      );
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://kita.balizero.com/chat/conversation/123",
      );
    });

    it("should allow chat subroutes on localhost", () => {
      const request = createRequest(
        "http://localhost:3000/chat/conversation/123",
      );
      const response = proxy(request);

      expect(response.status).not.toBe(307);
      expect(response.headers.get("x-pathname")).toBe("/chat/conversation/123");
    });

    // The probe path is deliberately NOT a session-gated route: the app block
    // stamps noindex on EVERY path, so a non-gated path isolates host
    // classification from the session gate, which since SAETTA W-C R-A also
    // fires (and stamps noindex) on unclassified hosts.
    it.each([
      ["notkita.balizero.com", "/pricing"],
      ["mail.evil.test", "/inbox"],
    ])("does not classify lookalike app host %s", (host, path) => {
      const response = proxy(createRequest(`https://${host}${path}`));

      expect(response.headers.get("X-Robots-Tag")).not.toBe(
        "noindex, nofollow",
      );
    });

    it("still gates a workspace path on a lookalike app host, on that same host", () => {
      const response = proxy(
        createRequest("https://notkita.balizero.com/dashboard"),
      );

      expect(response.status).toBe(302);
      const location = new URL(response.headers.get("location") ?? "");
      expect(location.host).toBe("notkita.balizero.com");
      expect(location.pathname).toBe("/login");
    });

    it("does not classify a lookalike visa hostname", () => {
      const response = proxy(
        createRequest("https://evilvisa.balizero.com/quiz"),
      );

      expect(response.status).not.toBe(302);
      expect(response.headers.get("location")).toBeNull();
    });
  });

  // =======================================================================
  // SSO subdomain classification: mail/calendar/drive/knowledge.balizero.com
  // are standalone apps (their own Vercel deploys) that mouth never actually
  // serves — but if a request for one of them ever does reach this
  // middleware, it must be classified as app-domain (noindex, no public-nav
  // treatment), never as public marketing content.
  // =======================================================================
  describe("SSO subdomain classification (isAppDomain, not isPublicDomain)", () => {
    const ssoHosts = [
      "mail.balizero.com",
      "calendar.balizero.com",
      "drive.balizero.com",
      "knowledge.balizero.com",
    ];

    for (const host of ssoHosts) {
      it(`sets X-Robots-Tag noindex on ${host} (app-domain treatment, not public)`, () => {
        // Use a non-root path: "/" hits the root->login redirect, which
        // returns before X-Robots-Tag is set on that particular response.
        const request = createRequest(`https://${host}/inbox`);
        const response = proxy(request);

        expect(response.headers.get("X-Robots-Tag")).toBe("noindex, nofollow");
      });
    }

    it("[innocence] a lookalike public path (balizero.com/mail) stays public, uncontaminated", () => {
      const request = createRequest("https://balizero.com/mail");
      const response = proxy(request);

      expect(response.headers.get("X-Robots-Tag")).not.toBe(
        "noindex, nofollow",
      );
    });
  });

  // =======================================================================
  // Ghost internal routes (/email, /knowledge) → their real destination, and
  // retired ones (/calendar, /documents) → the dashboard. These paths have no
  // route on kita and used to fall through to the (blog)/[category] catch-all.
  // =======================================================================
  describe("Ghost internal routes redirect to their real destination", () => {
    const cases: Array<[string, string]> = [
      ["/email", "https://mail.zoho.com/zm/"],
      ["/knowledge", "https://knowledge.balizero.com/"],
    ];

    for (const [from, to] of cases) {
      it(`redirects 302 kita.balizero.com${from} → ${to}`, () => {
        const request = createRequest(`https://kita.balizero.com${from}`);
        const response = proxy(request);

        expect(response.status).toBe(302);
        expect(response.headers.get("location")).toBe(to);
      });
    }

    it("preserves deep path and query when redirecting /knowledge/doc/123", () => {
      const request = createRequest(
        "https://kita.balizero.com/knowledge/doc/123?tab=details",
      );
      const response = proxy(request);

      expect(response.status).toBe(302);
      expect(response.headers.get("location")).toBe(
        "https://knowledge.balizero.com/doc/123?tab=details",
      );
    });

    // The standalone calendar/drive apps were deleted in 7f287c623 and their
    // DNS answers 404 DEPLOYMENT_NOT_FOUND. Sending a logged-in user there is
    // the bug these two pin: the destination must stay on kita.
    for (const retired of ["/calendar", "/documents"]) {
      it(`[guilt] keeps ${retired} on kita instead of a dead subdomain`, () => {
        const request = createRequest(`https://kita.balizero.com${retired}`);
        const response = proxy(request);

        expect(response.status).toBe(302);
        expect(response.headers.get("location")).toBe(
          "https://kita.balizero.com/dashboard",
        );
      });

      // The app-domain block noindexes every response it produces, but a newly
      // created redirect does not inherit the header — the /portal redirect two
      // branches up re-sets it for the same reason. /calendar is not covered by
      // robots.ts either, so without this the retirement is crawlable.
      it(`[guilt] keeps the app-domain noindex header on ${retired}`, () => {
        const request = createRequest(`https://kita.balizero.com${retired}`);
        const response = proxy(request);

        expect(response.headers.get("X-Robots-Tag")).toBe("noindex, nofollow");
      });
    }

    it("[guilt] a deep retired path also lands on the dashboard", () => {
      const request = createRequest(
        "https://kita.balizero.com/calendar/event/123?tab=details",
      );
      const response = proxy(request);

      expect(response.status).toBe(302);
      expect(response.headers.get("location")).toBe(
        "https://kita.balizero.com/dashboard",
      );
    });

    it("does not redirect unrelated app-domain routes (e.g. /dashboard)", () => {
      // W-C workspace session gate: /dashboard is a SESSION_GATED_ROUTE now,
      // so this needs the session cookie to keep testing what it says it
      // tests — that /dashboard itself isn't caught by the ghost/retired
      // route redirects above it, not that it's reachable with no session.
      const request = createRequest("https://kita.balizero.com/dashboard", {
        cookie: "nz_access_token=synthetic-session-token",
      });
      const response = proxy(request);

      expect(response.status).not.toBe(302);
      expect(response.headers.get("x-pathname")).toBe("/dashboard");
    });

    // The /email and /knowledge redirects are cross-origin, so an RSC prefetch
    // of <Link href="/email"> must get 204, not a 302 that trips a console CORS
    // error. The original ghost-route block redirected manually and skipped the
    // RSC guard — this pins that it no longer does.
    it("[guilt] returns 204 for an RSC prefetch of a ghost route (/email)", () => {
      const request = createRequest("https://kita.balizero.com/email", {
        accept: "text/x-component",
      });
      const response = proxy(request);

      expect(response.status).toBe(204);
    });

    it("[innocence] still 302-redirects a real navigation to /email", () => {
      const request = createRequest("https://kita.balizero.com/email", {
        accept: "text/html,application/xhtml+xml",
      });
      const response = proxy(request);

      expect(response.status).toBe(302);
      expect(response.headers.get("location")).toBe(
        "https://mail.zoho.com/zm/",
      );
    });
  });

  // =======================================================================
  // RSC/prefetch detection (CORS console-error fix): the `_rsc` query param
  // and `RSC`/`Next-Router-Prefetch` headers are stripped by Next.js before
  // middleware runs in production, so `Accept: text/x-component` is the only
  // signal that survives — this pair proves the fix is neither too broad nor
  // too narrow.
  // =======================================================================
  describe("RSC/prefetch detection via Accept header", () => {
    it("[guilt] returns 204 (not 301) for a real RSC fetch on a cross-origin redirect", () => {
      const request = createRequest("https://kita.balizero.com/contact", {
        accept: "text/x-component",
      });
      const response = proxy(request);

      expect(response.status).toBe(204);
    });

    it("[innocence] still returns 301 for a real browser navigation (Accept: text/html)", () => {
      const request = createRequest("https://kita.balizero.com/contact", {
        accept: "text/html,application/xhtml+xml",
      });
      const response = proxy(request);

      expect(response.status).toBe(301);
      expect(response.headers.get("location")).toBe(
        "https://balizero.com/contact",
      );
    });
  });

  // =======================================================================
  // visa.balizero.com → balizero.com/visa (spec 2026-04-21-visa-funnel-fusion)
  // 1:1 302 redirects so GSC change-of-address propagates cleanly; after
  // 30d of near-zero traffic, DNS is removed and this block stops firing.
  // =======================================================================
  describe("visa.balizero.com legacy subdomain redirects", () => {
    const cases: Array<[string, string]> = [
      ["/", "/visa"],
      ["/quiz", "/visa/match"],
      ["/result", "/visa/match"],
      ["/chat", "/visa/match"],
      ["/privacy", "/visa/privacy"],
      ["/terms", "/visa/terms"],
      ["/random-unmapped-path", "/visa"],
    ];

    for (const [from, to] of cases) {
      it(`redirects 302 ${from} → balizero.com${to}`, () => {
        const req = createRequest(`https://visa.balizero.com${from}`);
        const res = proxy(req);
        expect(res.status).toBe(302);
        const location = res.headers.get("location")!;
        const url = new URL(location);
        expect(url.hostname).toBe("balizero.com");
        expect(url.pathname).toBe(to);
      });
    }
  });

  // =======================================================================
  // nuzantara.co.id → (nuzantara) route group at /nuzantara/*, same rewrite
  // shape as tax.balizero.com → /tax-calendar/*.
  // =======================================================================
  describe("Nuzantara Domain (nuzantara.co.id)", () => {
    const rewrittenPath = (res: Response) => {
      const target = res.headers.get("x-middleware-rewrite");
      return target ? new URL(target).pathname : null;
    };

    const cases: Array<[string, string, string]> = [
      ["nuzantara.co.id", "/", "/nuzantara"],
      ["www.nuzantara.co.id", "/", "/nuzantara"],
      ["nuzantara.co.id", "/privasi", "/nuzantara/privasi"],
      ["www.nuzantara.co.id", "/privasi", "/nuzantara/privasi"],
      ["nuzantara.co.id", "/nuzantara", "/nuzantara"],
      ["nuzantara.co.id", "/nuzantara/metode", "/nuzantara/metode"],
      ["nuzantara.co.id", "/nuzantarax", "/nuzantara/nuzantarax"],
    ];

    for (const [host, from, to] of cases) {
      it(`rewrites ${host}${from} → ${to} with noindex`, () => {
        const res = proxy(createRequest(`https://${host}${from}`));

        expect(res.status).toBe(200);
        expect(res.headers.get("location")).toBeNull();
        expect(rewrittenPath(res)).toBe(to);
        expect(res.headers.get("x-pathname")).toBe(from);
        expect(res.headers.get("X-Robots-Tag")).toBe("noindex, nofollow");
      });
    }

    it.each(["NUZANTARA.CO.ID:443", "nuzantara.co.id."])(
      "normalizes host %s before matching",
      (host) => {
        const res = proxy(
          new NextRequest("https://nuzantara.co.id/", { headers: { host } }),
        );

        expect(rewrittenPath(res)).toBe("/nuzantara");
      },
    );

    it.each(["evilnuzantara.co.id", "nuzantara.co.id.evil.test"])(
      "does not rewrite lookalike host %s",
      (host) => {
        const res = proxy(createRequest(`https://${host}/`));

        expect(rewrittenPath(res)).toBeNull();
      },
    );
  });
});

describe("Middleware - two-segment status gate (public domain)", () => {
  const rewritten = (url: string) =>
    proxy(createRequest(url)).headers.get("x-middleware-rewrite") ?? "";

  it.each([
    "/foo/bar",
    "/company/about",
    "/visa/nonexistent-xyz",
    "/news/nonexistent-xyz",
  ])("%s is rewritten to the hard 404 route", (p) => {
    expect(rewritten(`https://balizero.com${p}`)).toContain("/gate-not-found");
  });

  it.each([
    "/visas/unknown-slug",
    "/visa/voa",
    "/visa/second-home",
    "/taxes/gap",
    "/news",
    "/visa/voa/abc123",
    "/services/visa",
  ])("%s is left alone", (p) => {
    expect(rewritten(`https://balizero.com${p}`)).toBe("");
  });

  it("leaves redirects that come first and other hosts alone", () => {
    expect(proxy(createRequest("https://balizero.com/portal/x")).status).toBe(
      301,
    );
    expect(rewritten("https://kita.balizero.com/foo/bar")).not.toContain(
      "/gate-not-found",
    );
  });
});

describe("Middleware - Phase B article locale subfolder 301 redirects", () => {
  it.each([
    [
      "https://balizero.com/visas/e33g-remote-worker-visa-guide?lang=it",
      "https://balizero.com/it/visas/e33g-remote-worker-visa-guide",
    ],
    [
      "https://balizero.com/business/is-nib-enough?lang=id&utm_source=x",
      "https://balizero.com/id/business/is-nib-enough?utm_source=x",
    ],
    [
      "https://balizero.com/immigration/kitas-guide?lang=it",
      "https://balizero.com/it/visas/kitas-guide",
    ],
    [
      "https://balizero.com/visas/kitas-guide?lang=en",
      "https://balizero.com/visas/kitas-guide",
    ],
    [
      "https://balizero.com/it/immigration/kitas-guide",
      "https://balizero.com/it/visas/kitas-guide",
    ],
    [
      "https://balizero.com/it/visas/kitas-guide?lang=fr",
      "https://balizero.com/fr/visas/kitas-guide",
    ],
    [
      "https://balizero.com/property/buying-property-bali-foreigners-guide?lang=it",
      "https://balizero.com/it/property/buying-property-bali-foreigners-guide",
    ],
    [
      "https://balizero.com/it/visas/kitas-guide?lang=en",
      "https://balizero.com/visas/kitas-guide",
    ],
  ])("redirects 301 %s -> %s", (from, to) => {
    const res = proxy(createRequest(from));
    expect(res.status).toBe(301);
    expect(res.headers.get("location")).toBe(to);
  });

  it("redirects localized article path on kita.balizero.com to balizero.com", () => {
    const res = proxy(
      createRequest("https://kita.balizero.com/it/visas/e33g-guide"),
    );
    expect(res.status).toBe(301);
    expect(res.headers.get("location")).toBe(
      "https://balizero.com/it/visas/e33g-guide",
    );
  });

  it.each([
    "https://balizero.com/visa/voa?lang=id",
    "https://balizero.com/visa-oracle?lang=it",
    "https://balizero.com/services/visa?lang=it",
    "https://balizero.com/property/eligibility?lang=it",
    "https://balizero.com/taxes/gap?lang=id",
    "https://balizero.com/?lang=it",
    "https://balizero.com/visas/e33g-guide?lang=de",
  ])("leaves non-article or unsupported ?lang= route untouched: %s", (url) => {
    const res = proxy(createRequest(url));
    expect(res.status).toBe(200);
    expect(res.headers.get("location")).toBeNull();
  });
});
