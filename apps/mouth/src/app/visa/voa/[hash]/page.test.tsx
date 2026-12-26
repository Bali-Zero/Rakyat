import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import VoaResultPage from "./page";

// The tracker's own emitFunnelAppEvent posts through the SAME global fetch
// mock the tests below use for the eligibility-check/lead-capture/magic-link
// calls — mocked here (mirroring visa/match's page.test.tsx) so it never
// silently consumes a mockResolvedValueOnce meant for a real endpoint, and
// so tracker calls are assertable.
const trackerMocks = vi.hoisted(() => ({
  resultViewed: vi.fn(),
  ctaClicked: vi.fn(),
  whatsappHandoff: vi.fn(),
  shareClicked: vi.fn(),
  emailSubscribed: vi.fn(),
  formSubmitFailed: vi.fn(),
}));

vi.mock("@balizero/core", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@balizero/core")>();
  return {
    ...actual,
    useFunnelApp: () => ({
      viewed: vi.fn(),
      resultViewed: trackerMocks.resultViewed,
      ctaClicked: trackerMocks.ctaClicked,
      whatsappHandoff: trackerMocks.whatsappHandoff,
      shareClicked: trackerMocks.shareClicked,
      emailSubscribed: trackerMocks.emailSubscribed,
      formSubmitFailed: trackerMocks.formSubmitFailed,
    }),
  };
});

const fetchMock = global.fetch as unknown as ReturnType<typeof vi.fn>;

function renderWithHash(hash = "opaque-test-hash") {
  return render(<VoaResultPage params={Promise.resolve({ hash })} />);
}

describe("VoaResultPage — DECLINE (owner decision 5, constraint 5b)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    window.sessionStorage.clear();
    fetchMock.mockReset();
  });

  it("tracks resultViewed and the DECLINE-path CTAs, never a form value", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({
        verdict: "DECLINE",
        reason_codes: ["PURPOSE_NOT_ELIGIBLE"],
      }),
    });
    window.localStorage.setItem(
      "bz.garuda_voa.wizard",
      JSON.stringify({
        values: {
          case_type: "issuance",
          purpose: "business-meeting",
          trip: { nationality: "USA" },
        },
      }),
    );
    renderWithHash("opaque-decline-hash");

    await waitFor(() =>
      expect(trackerMocks.resultViewed).toHaveBeenCalledWith(
        "opaque-decline-hash",
      ),
    );

    fireEvent.click(screen.getByRole("link", { name: /Try Visa Match/i }));
    expect(trackerMocks.ctaClicked).toHaveBeenCalledWith(
      "try_visa_match",
      "/visa/match",
    );
    // Law 2: the CTA event carries a label + destination only.
    const wire = JSON.stringify(trackerMocks.ctaClicked.mock.calls);
    expect(wire).not.toContain("USA");
    expect(wire).not.toContain("business-meeting");
  });

  it("shows the empty stamp, never AppStampReveal's ink stamp, on DECLINE", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({
        verdict: "DECLINE",
        reason_codes: ["PURPOSE_NOT_ELIGIBLE"],
      }),
    });
    window.localStorage.setItem(
      "bz.garuda_voa.wizard",
      JSON.stringify({
        values: {
          case_type: "issuance",
          purpose: "business-meeting",
          trip: { nationality: "USA" },
        },
      }),
    );

    renderWithHash();

    await waitFor(() =>
      expect(screen.getByTestId("bz-empty-stamp")).toBeInTheDocument(),
    );
    expect(screen.queryByTestId("bz-stamp")).not.toBeInTheDocument();
    // The mirror line reflects the customer's own submitted purpose.
    expect(screen.getByText(/business meeting/i)).toBeInTheDocument();
    // Routes, never decides: no checkout, no visa product name invented here.
    expect(
      screen.getByRole("link", { name: /Try Visa Match/i }),
    ).toHaveAttribute("href", "/visa/match");
    expect(screen.getByRole("link", { name: /WhatsApp/i })).toBeInTheDocument();
  });

  it("offers help and a fresh check ahead of deletion on a group decline", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({ verdict: "DECLINE", reason_codes: ["GROUP_CASE"] }),
    });
    renderWithHash();
    const assistance = await screen.findByRole("link", { name: /WhatsApp/i });
    const remove = screen.getByRole("button", { name: /delete this check/i });
    expect(
      assistance.compareDocumentPosition(remove) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: /start again/i })).toHaveAttribute(
      "href",
      "/visa/voa",
    );
    expect(screen.getByTestId("bz-empty-stamp")).not.toHaveAccessibleName(
      /not approved/i,
    );
  });

  it("never shows a price or checkout action on DECLINE", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({ verdict: "DECLINE", reason_codes: ["GROUP_CASE"] }),
    });
    renderWithHash();

    await waitFor(() =>
      expect(screen.getByTestId("bz-empty-stamp")).toBeInTheDocument(),
    );
    expect(screen.queryByText(/Rp\s?\d/)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /pay|checkout/i }),
    ).not.toBeInTheDocument();
  });

  it("renders real nationality, traveller count and purpose from sessionStorage after wizard clears localStorage", async () => {
    window.sessionStorage.setItem(
      "bz.garuda_voa.check.hash-nga-decline",
      JSON.stringify({
        case_type: "issuance",
        nationality: "NGA",
        purpose: "family",
        travellers: 3,
        self_pay: true,
        extension_already_used: false,
      }),
    );
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        verdict: "DECLINE",
        reason_codes: ["NATIONALITY_NOT_ELIGIBLE"],
      }),
    });

    const { unmount } = renderWithHash("hash-nga-decline");
    await waitFor(() =>
      expect(screen.getByTestId("bz-empty-stamp")).toBeInTheDocument(),
    );
    expect(
      screen.getByText(/You told us you hold a passport from Nigeria\./i),
    ).toBeInTheDocument();
    unmount();

    window.sessionStorage.setItem(
      "bz.garuda_voa.check.hash-group-decline",
      JSON.stringify({
        case_type: "issuance",
        nationality: "KOR",
        purpose: "family",
        travellers: 4,
        self_pay: true,
        extension_already_used: false,
      }),
    );
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        verdict: "DECLINE",
        reason_codes: ["GROUP_CASE"],
      }),
    });

    renderWithHash("hash-group-decline");
    await waitFor(() =>
      expect(screen.getByTestId("bz-empty-stamp")).toBeInTheDocument(),
    );
    expect(
      screen.getByText(
        /You told us you're travelling with 4 people on this application\./i,
      ),
    ).toBeInTheDocument();
  });
});

describe("VoaResultPage — ACCEPT", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.clear();
    fetchMock.mockReset();
  });

  it.each(["issuance", null])(
    "hides the extension countdown for %s, even if another draft is an extension",
    async (caseType) => {
      window.localStorage.setItem(
        "bz.garuda_voa.wizard",
        JSON.stringify({ values: { case_type: "extension" } }),
      );
      if (caseType)
        window.sessionStorage.setItem(
          "bz.garuda_voa.check.opaque-test-hash",
          JSON.stringify({ case_type: caseType }),
        );
      fetchMock.mockResolvedValue({
        ok: true,
        json: async () => ({
          verdict: "ACCEPT",
          reason_codes: [],
          price_idr: 750000,
          published_filing_deadline: "2030-07-06",
        }),
      });
      renderWithHash();
      await screen.findByTestId("bz-stamp");
      expect(screen.queryByLabelText("Filing deadline")).toBeNull();
      expect(document.body.textContent).not.toMatch(
        /2030|days to file|the date above/i,
      );
      expect(
        screen.queryByRole("checkbox", { name: /Ngurah Rai/i }),
      ).toBeNull();
      fireEvent.click(screen.getByText("Documents to prepare"));
      expect(screen.getByText(/separate colour portrait/i)).toBeVisible();
      expect(screen.getByText(/return or onward ticket/i)).toBeVisible();
      expect(Boolean(screen.queryByText(/in-person photo/i))).toBe(
        caseType === null,
      );
      window.localStorage.clear();
    },
  );

  it("shows the ink stamp with the all-inclusive price, never the empty stamp", async () => {
    window.sessionStorage.setItem(
      "bz.garuda_voa.check.opaque-test-hash",
      JSON.stringify({ case_type: "extension" }),
    );
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({
        verdict: "ACCEPT",
        reason_codes: [],
        price_idr: 790000,
        published_filing_deadline: "2026-09-08",
      }),
    });
    renderWithHash();

    await waitFor(() =>
      expect(screen.getByTestId("bz-stamp")).toBeInTheDocument(),
    );
    expect(screen.queryByTestId("bz-empty-stamp")).not.toBeInTheDocument();
    expect(screen.getByTestId("bz-stamp")).toHaveTextContent(/790/);
    expect(screen.queryByLabelText("Filing deadline")).toBeNull();
    expect(screen.getByText(/in-person photo and interview/i)).toBeVisible();
    fireEvent.click(screen.getByText("Documents to prepare"));
    expect(screen.getByText(/current stay permit/i)).toBeVisible();
    expect(screen.queryByText(/separate colour portrait/i)).toBeNull();
    const office = screen.getByRole("checkbox", { name: /Ngurah Rai/i });
    fireEvent.click(office);
    expect(screen.getByLabelText("Filing deadline")).toBeVisible();
    fireEvent.click(office);
    expect(screen.queryByLabelText("Filing deadline")).toBeNull();
    // Magic-link email capture is present on the accepted path.
    expect(screen.getByLabelText(/your email/i)).toBeInTheDocument();
    expect(trackerMocks.resultViewed).toHaveBeenCalledWith("opaque-test-hash");
  });

  it("does not open checkout for a malformed positive verdict", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({ verdict: "ACCEPT", reason_codes: [], price_idr: 0 }),
    });
    renderWithHash();
    await screen.findByRole("link", { name: /start again/i });
    expect(screen.queryByTestId("bz-stamp")).toBeNull();
    expect(screen.queryByLabelText(/your email/i)).toBeNull();
  });

  it("copying the share link fires shareClicked('copy'), never the applicant's data", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({
        verdict: "ACCEPT",
        reason_codes: [],
        price_idr: 790000,
      }),
    });
    renderWithHash();
    await waitFor(() =>
      expect(screen.getByTestId("bz-stamp")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: /copy link/i }));
    await waitFor(() =>
      expect(trackerMocks.shareClicked).toHaveBeenCalledWith("copy"),
    );
  });

  /**
   * `auth/continue/page.tsx` is "the one page of the magic-link flow a human
   * sees": it names whose application the link opens and asks for a Continue,
   * and it is there because a generic Continue behind an unbound landing GET
   * was login CSRF (closed 2026-08-29). The sent-state copy shipped saying the
   * link takes you "straight to the passport upload" — one step shorter than
   * the flow that security fix deliberately built.
   */
  it("the sent state names the confirmation step, never promises a straight line", async () => {
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        verdict: "ACCEPT",
        reason_codes: [],
        price_idr: 790000,
      }),
    });
    fetchMock.mockResolvedValueOnce({ status: 202 });
    renderWithHash();
    await waitFor(() =>
      expect(screen.getByTestId("bz-stamp")).toBeInTheDocument(),
    );

    const user = userEvent.setup();
    await user.type(
      screen.getByLabelText(/your email/i),
      "customer@example.com",
    );
    await user.click(
      screen.getByRole("button", { name: /email me the link/i }),
    );

    const sent = await screen.findByRole("status");
    expect(sent.textContent).toMatch(/confirm which application/i);
    // GUILTY: the exact shape that shipped, and any restatement of it.
    expect(sent.textContent).not.toMatch(
      /straight to|directly to|immediately opens/i,
    );
  });

  it("lets the traveller fix their email without automatically sending another link", async () => {
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        verdict: "ACCEPT",
        reason_codes: [],
        price_idr: 750000,
      }),
    });
    fetchMock.mockResolvedValueOnce({ status: 202 });
    renderWithHash();
    const user = userEvent.setup();
    await user.type(
      await screen.findByLabelText(/your email/i),
      "visitor@example.invalid",
    );
    await user.click(
      screen.getByRole("button", { name: /email me the link/i }),
    );
    const confirmation = await screen.findByRole("status");
    expect(confirmation).toHaveTextContent(/15 minutes/);
    expect(confirmation).not.toHaveTextContent("visitor@example.invalid");
    await user.click(
      screen.getByRole("button", { name: /check or change email/i }),
    );
    expect(screen.getByLabelText(/your email/i)).toHaveFocus();
    expect(
      fetchMock.mock.calls.filter(([path]) =>
        String(path).includes("magic-links"),
      ),
    ).toHaveLength(1);
  });

  it("magic-link request fires emailSubscribed on 202, never the email address", async () => {
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        verdict: "ACCEPT",
        reason_codes: [],
        price_idr: 790000,
      }),
    });
    fetchMock.mockResolvedValueOnce({ status: 202 });
    renderWithHash();
    await waitFor(() =>
      expect(screen.getByTestId("bz-stamp")).toBeInTheDocument(),
    );

    const user = userEvent.setup();
    await user.type(
      screen.getByLabelText(/your email/i),
      "customer@example.com",
    );
    await user.click(
      screen.getByRole("button", { name: /email me the link/i }),
    );

    await waitFor(() =>
      expect(trackerMocks.emailSubscribed).toHaveBeenCalledWith(
        "voa_magic_link_request",
      ),
    );
    // Positive control: prove the detector below is not vacuously true — it
    // WOULD catch the email if it were present (it isn't, by construction).
    expect(JSON.stringify(["customer@example.com"])).toContain(
      "customer@example.com",
    );
    const wire = JSON.stringify(trackerMocks.emailSubscribed.mock.calls);
    expect(wire).not.toContain("customer@example.com");
    expect(wire).not.toContain("@example.com");
  });

  it("magic-link request failure fires formSubmitFailed with endpoint + status, never the email", async () => {
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        verdict: "ACCEPT",
        reason_codes: [],
        price_idr: 790000,
      }),
    });
    fetchMock.mockResolvedValueOnce({ status: 500 });
    renderWithHash();
    await waitFor(() =>
      expect(screen.getByTestId("bz-stamp")).toBeInTheDocument(),
    );

    const user = userEvent.setup();
    await user.type(
      screen.getByLabelText(/your email/i),
      "customer@example.com",
    );
    await user.click(
      screen.getByRole("button", { name: /email me the link/i }),
    );

    await waitFor(() =>
      expect(trackerMocks.formSubmitFailed).toHaveBeenCalledWith(
        "/api/visa/voa/auth/magic-links",
        500,
      ),
    );
    const wire = JSON.stringify(trackerMocks.formSubmitFailed.mock.calls);
    expect(wire).not.toContain("customer@example.com");
  });

  it("never renders a fee/PNBP split — one all-inclusive figure only", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({
        verdict: "ACCEPT",
        reason_codes: [],
        price_idr: 790000,
      }),
    });
    renderWithHash();

    await waitFor(() =>
      expect(screen.getByTestId("bz-stamp")).toBeInTheDocument(),
    );
    expect(screen.queryByText(/PNBP/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/\+\s?fee/i)).not.toBeInTheDocument();
  });
});

describe("VoaResultPage — self-service deletion (design-A §2, DELIBERA lane S6)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.clear();
    fetchMock.mockReset();
  });

  it("ACCEPT: confirming and deleting sends a same-origin DELETE with an Idempotency-Key, then shows the terminal Deleted screen", async () => {
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        verdict: "ACCEPT",
        reason_codes: [],
        price_idr: 790000,
      }),
    });
    renderWithHash("opaque-test-hash");
    await waitFor(() =>
      expect(screen.getByTestId("bz-stamp")).toBeInTheDocument(),
    );

    const user = userEvent.setup();
    await user.click(
      screen.getByRole("button", { name: /delete this check/i }),
    );
    expect(
      screen.getByText(/delete this check\? this can't be undone/i),
    ).toBeInTheDocument();

    fetchMock.mockResolvedValueOnce({ status: 204 });
    window.sessionStorage.setItem(
      "bz.garuda_voa.check.opaque-test-hash",
      JSON.stringify({
        case_type: "issuance",
        nationality: "ITA",
        purpose: "tourism",
        travellers: 1,
        self_pay: true,
        extension_already_used: false,
      }),
    );
    await user.click(screen.getByRole("button", { name: /yes, delete/i }));

    await waitFor(() =>
      expect(
        screen.getByText(/this check has been deleted/i),
      ).toBeInTheDocument(),
    );
    expect(
      window.sessionStorage.getItem("bz.garuda_voa.check.opaque-test-hash"),
    ).toBeNull();

    // The request itself: same-origin DELETE, cookie included, a real
    // Idempotency-Key header (never empty, never a body).
    const deleteCall = fetchMock.mock.calls.find(
      ([, init]) => (init as RequestInit | undefined)?.method === "DELETE",
    );
    expect(deleteCall).toBeDefined();
    const [url, init] = deleteCall as [string, RequestInit];
    expect(url).toBe("/api/visa/voa/eligibility-checks/opaque-test-hash");
    expect(init.credentials).toBe("include");
    const headers = init.headers as Record<string, string>;
    expect(headers["Idempotency-Key"]).toBeTruthy();
    expect(init.body).toBeUndefined();

    // Terminal screen offers exactly one control — the way back in.
    expect(screen.getByRole("link", { name: /start again/i })).toHaveAttribute(
      "href",
      "/visa/voa",
    );
    expect(
      screen.queryByRole("button", { name: /yes, delete/i }),
    ).not.toBeInTheDocument();
  });

  it("Cancel returns to the quiet idle link without calling fetch again", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({
        verdict: "ACCEPT",
        reason_codes: [],
        price_idr: 790000,
      }),
    });
    renderWithHash();
    await waitFor(() =>
      expect(screen.getByTestId("bz-stamp")).toBeInTheDocument(),
    );

    const user = userEvent.setup();
    await user.click(
      screen.getByRole("button", { name: /delete this check/i }),
    );
    const callsBeforeCancel = fetchMock.mock.calls.length;
    await user.click(screen.getByRole("button", { name: /cancel/i }));

    expect(
      screen.getByRole("button", { name: /delete this check/i }),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/delete this check\? this can't be undone/i),
    ).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.length).toBe(callsBeforeCancel);
  });

  it("a non-204 response shows a retryable error, never the DELETE-red colour token", async () => {
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        verdict: "ACCEPT",
        reason_codes: [],
        price_idr: 790000,
      }),
    });
    renderWithHash();
    await waitFor(() =>
      expect(screen.getByTestId("bz-stamp")).toBeInTheDocument(),
    );

    const user = userEvent.setup();
    await user.click(
      screen.getByRole("button", { name: /delete this check/i }),
    );
    fetchMock.mockResolvedValueOnce({ status: 503 });
    await user.click(screen.getByRole("button", { name: /yes, delete/i }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/couldn't delete this check/i);
    // R19 law: no --color-error (red) on this surface's own new copy.
    expect(alert.getAttribute("style") ?? "").not.toContain("color-error");

    fetchMock.mockResolvedValueOnce({ status: 204 });
    await user.click(screen.getByRole("button", { name: /try again/i }));
    await waitFor(() =>
      expect(
        screen.getByText(/this check has been deleted/i),
      ).toBeInTheDocument(),
    );
  });

  it("DECLINE: the link sits under the empty stamp too", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({ verdict: "DECLINE", reason_codes: ["GROUP_CASE"] }),
    });
    renderWithHash();
    await waitFor(() =>
      expect(screen.getByTestId("bz-empty-stamp")).toBeInTheDocument(),
    );
    expect(
      screen.getByRole("button", { name: /delete this check/i }),
    ).toBeInTheDocument();
  });
});

describe("VoaResultPage — result not found", () => {
  it("shows a recovery path, not a raw stack trace, on 404", async () => {
    fetchMock.mockResolvedValue({ ok: false, status: 404 });
    renderWithHash();

    await waitFor(() =>
      expect(screen.getByText(/couldn't find this check/i)).toBeInTheDocument(),
    );
    expect(screen.getByRole("link", { name: /Start again/i })).toHaveAttribute(
      "href",
      "/visa/voa",
    );
  });
});

describe("Sharing an eligibility check", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it.each([
    ["en", "ACCEPT"],
    ["en", "DECLINE"],
    ["id", "ACCEPT"],
    ["id", "DECLINE"],
  ])(
    "shares a new %s form after %s across all channels",
    async (lang, verdict) => {
      window.sessionStorage.setItem("bz.garuda_voa.preview-locale", lang);
      fetchMock.mockReset().mockResolvedValue({
        ok: true,
        json: async () =>
          verdict === "ACCEPT"
            ? { verdict, reason_codes: [], price_idr: 750000 }
            : { verdict, reason_codes: ["GROUP_CASE"] },
      });
      const expected = window.location.origin + "/visa/voa?lang=" + lang;
      const write = vi
        .spyOn(navigator.clipboard, "writeText")
        .mockResolvedValue();
      renderWithHash("private-check-fixture");
      const copy = await screen.findByRole("button", {
        name: lang === "id" ? "Salin tautan" : "Copy link",
      });
      expect(copy.closest(".voa-share")).toBeTruthy();
      fireEvent.click(copy);
      await waitFor(() => expect(write).toHaveBeenCalledWith(expected));
      expect(
        await screen.findByText(lang === "id" ? "Tersalin ✓" : "Copied ✓"),
      ).toBeTruthy();
      for (const [label, key] of [
        ["Twitter / X", "url"],
        ["Email", "body"],
      ]) {
        const href = screen
          .getByRole("link", { name: label })
          .getAttribute("href");
        expect(new URL(href!).searchParams.get(key)).toBe(expected);
        expect(href).not.toContain("private-check-fixture");
      }
      expect(
        screen.getByText(
          lang === "id" ? /tanpa jawaban Anda/i : /without your answers/i,
        ),
      ).toBeTruthy();
    },
  );
});
