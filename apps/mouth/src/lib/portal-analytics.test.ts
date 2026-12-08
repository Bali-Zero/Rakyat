import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import {
  measurePortalAction,
  trackPortalHelp,
  trackPortalPage,
} from "./portal-analytics";

const client = () => ({ role: "client", impersonating: false });
const gtag = vi.fn();
const ga = window as typeof window & { gtag?: typeof gtag };

beforeEach(() => {
  gtag.mockReset();
  ga.gtag = gtag;
  window.history.replaceState(
    {},
    "",
    "/portal/messages?email=private%40example.test",
  );
  document.title = "Private client name";
});
afterEach(() => {
  delete ga.gtag;
});

describe("portal usage privacy and availability", () => {
  it("reports a closed section without IDs, query, page title, or referrer", () => {
    trackPortalPage("/portal/process/12345", client);
    const payload = gtag.mock.calls[0][2];
    expect(payload.portal_section).toBe("process");
    expect(payload.page_location).toBe(
      window.location.origin + "/portal/process",
    );
    expect(payload.page_title).toBe("Client portal");
    expect(JSON.stringify(gtag.mock.calls)).not.toMatch(
      /12345|private|Private/,
    );
  });

  it.each([
    "/portal/register",
    "/portal/login",
    "/portal/partner/dashboard",
    "/clients/12345",
  ])("does not collect auth, partner or staff routes: %s", (path) => {
    trackPortalPage(path, client);
    expect(gtag).not.toHaveBeenCalled();
  });

  it.each([
    { role: "admin", impersonating: false },
    { role: "client", impersonating: true },
    { role: undefined, impersonating: false },
  ])("excludes staff, previews and unknown identities", (context) => {
    trackPortalPage("/portal", () => context);
    expect(gtag).not.toHaveBeenCalled();
  });

  it("emits submission and success without request or response data", async () => {
    const result = {
      content: "private message",
      file_name: "private-passport.pdf",
    };
    expect(
      await measurePortalAction("message_send", client, async () => result),
    ).toBe(result);
    expect(gtag.mock.calls.map((c) => c[1])).toEqual([
      "portal_action_started",
      "portal_action_completed",
    ]);
    expect(JSON.stringify(gtag.mock.calls)).not.toMatch(
      /private|passport|file_name/,
    );
  });

  it("records a status class and rethrows the original error", async () => {
    const error = { statusCode: 503, message: "private error payload" };
    await expect(
      measurePortalAction("document_upload", client, async () => {
        throw error;
      }),
    ).rejects.toBe(error);
    expect(gtag.mock.calls[1][1]).toBe("portal_action_failed");
    expect(gtag.mock.calls[1][2].failure_class).toBe("server");
    expect(JSON.stringify(gtag.mock.calls)).not.toContain("private");
  });

  it("preserves API behavior if storage or GA throws, or GA is unavailable", async () => {
    const operation = vi.fn().mockResolvedValue("ok");
    const brokenContext = () => {
      throw new Error("storage unavailable");
    };
    expect(
      await measurePortalAction("message_send", brokenContext, operation),
    ).toBe("ok");
    gtag.mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(await measurePortalAction("message_send", client, operation)).toBe(
      "ok",
    );
    delete ga.gtag;
    expect(await measurePortalAction("message_send", client, operation)).toBe(
      "ok",
    );
    expect(operation).toHaveBeenCalledTimes(3);
  });
});

describe("portal help events", () => {
  it("sends the three help events with closed labels and the section as page", () => {
    window.history.replaceState({}, "", "/portal/companies/12345?q=private");
    trackPortalHelp({ event: "help_tooltip_open", term: "KITAS" }, client);
    trackPortalHelp({ event: "help_ask_team_click" }, client);
    trackPortalHelp(
      { event: "empty_state_cta_click", action: "upload_passport" },
      client,
    );
    expect(gtag.mock.calls.map((c) => c[1])).toEqual([
      "help_tooltip_open",
      "help_ask_team_click",
      "empty_state_cta_click",
    ]);
    expect(gtag.mock.calls[0][2]).toMatchObject({
      term: "KITAS",
      page: "companies",
      portal_section: "companies",
    });
    expect(gtag.mock.calls[2][2]).toMatchObject({
      action: "upload_passport",
      page: "companies",
    });
    expect(JSON.stringify(gtag.mock.calls)).not.toMatch(
      /12345|private|Private/,
    );
  });

  it("sends nothing for staff previews or outside the client portal", () => {
    window.history.replaceState({}, "", "/portal");
    trackPortalHelp({ event: "help_ask_team_click" }, () => ({
      role: "client",
      impersonating: true,
    }));
    window.history.replaceState({}, "", "/clients/12345");
    trackPortalHelp({ event: "help_ask_team_click" }, client);
    expect(gtag).not.toHaveBeenCalled();
  });
});
