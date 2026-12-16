import { StrictMode, act } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  VISA_ORACLE_CONSENT_KEY,
  VISA_ORACLE_CONSENT_TTL_MS,
} from "../_lib/consent-store";

const emitVisaOracleTelemetry = vi.hoisted(() => vi.fn());
const nonReversibleHash = vi.hoisted(() => vi.fn(async () => "a".repeat(64)));
vi.mock("../_lib/telemetry", async (importOriginal) => {
  const original = await importOriginal<typeof import("../_lib/telemetry")>();
  return { ...original, emitVisaOracleTelemetry, nonReversibleHash };
});

import { ConsentHandoff, type ConsentHandoffProps } from "./ConsentHandoff";

const HANDOFF_CONTEXTS = [
  { state: "HUMAN_REVIEW_REQUIRED" },
  { context: "CONSULTATION" },
] as const;

describe("ConsentHandoff", () => {
  beforeEach(() => {
    emitVisaOracleTelemetry.mockReset();
    nonReversibleHash.mockClear();
    window.sessionStorage.clear();
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("gives the new tab its own deadline and follows the acknowledged link without a referrer", async () => {
    const doc = document.implementation.createHTMLDocument();
    const tab = { document: doc, opener: window, closed: false };
    vi.stubGlobal("open", vi.fn(() => tab));
    const navigations: HTMLAnchorElement[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      navigations.push(this);
    });
    render(<ConsentHandoff language="id" state="HUMAN_REVIEW_REQUIRED"
      whatsappNumber="628400022000" onWhatsAppOpen={() => Promise.resolve(true)} />);
    fireEvent.click(screen.getByRole("checkbox"));
    const link = screen.getByRole<HTMLAnchorElement>("link", { name: "Buka WhatsApp" });
    fireEvent.click(link);
    expect(tab.opener).toBeNull();
    expect(doc.documentElement.lang).toBe("id");
    expect(doc.querySelector('meta[http-equiv="refresh"]')?.getAttribute("content")).toBe("10;url=" + link.href);
    await waitFor(() => expect(navigations).toHaveLength(1));
    expect(navigations[0].ownerDocument).toBe(doc);
    expect(navigations[0].href).toBe(link.href);
    expect(navigations[0].rel).toBe("noreferrer");
  });

  it.each([200, 10_000])("navigates once on acknowledgement or the %i ms deadline when popups are blocked", async (waitMs) => {
    vi.useFakeTimers();
    vi.stubGlobal("open", vi.fn(() => null));
    let confirm!: (received: boolean) => void;
    const delivery = new Promise<boolean>((resolve) => { confirm = resolve; });
    render(<ConsentHandoff language="en" state="HUMAN_REVIEW_REQUIRED"
      whatsappNumber="628400022000" onWhatsAppOpen={() => delivery} />);
    fireEvent.click(screen.getByRole("checkbox"));
    const link = screen.getByRole<HTMLAnchorElement>("link", { name: "Open WhatsApp" });
    const opened: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      opened.push(this.href);
      expect(this.rel).toContain("noreferrer");
    });
    fireEvent.click(link);
    await vi.advanceTimersByTimeAsync(waitMs - 1);
    expect(opened).toEqual([]);
    if (waitMs < 10_000) confirm(true);
    await vi.advanceTimersByTimeAsync(1);
    expect(opened).toEqual([link.href]);
    confirm(true);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(opened).toEqual([link.href]);
  });

  it.each([
    [
      "en",
      "Choose answers to share with my advisor",
      "Copy selected answers",
      "Which nationalities appear on your passports? — Japan (JP)",
      "A past overstay",
    ],
    [
      "id",
      "Pilih jawaban untuk dibagikan kepada konsultan saya",
      "Salin jawaban yang dipilih",
      "Kewarganegaraan apa yang tercantum di paspor Anda? — Jepang (JP)",
      "Riwayat overstay",
    ],
  ] as const)(
    "copies only checked answers in %s and resets them on revocation",
    async (language, choose, copy, expected, excluded) => {
      const writeText = vi.fn().mockResolvedValue(undefined);
      vi.stubGlobal(
        "navigator",
        Object.create(window.navigator, {
          clipboard: { value: { writeText } },
        }),
      );
      render(
        <ConsentHandoff
          language={language}
          state="NEEDS_INPUT"
          whatsappNumber="628400022000"
          facts={{
            nationalities: "JP,FR",
            review_gate: "overstay,health_flag",
            stay_days: "unsure",
            internal_only: "unknown-field",
          }}
        />,
      );
      const consent = screen.getByRole("checkbox");
      expect(screen.queryByText(choose)).toBeNull();
      fireEvent.click(consent);
      fireEvent.click(screen.getByText(choose));
      const receiptUrl = screen.getByRole("link").getAttribute("href");
      const storedReceipt = window.sessionStorage.getItem(
        VISA_ORACLE_CONSENT_KEY,
      );
      expect(screen.queryByRole("textbox")).toBeNull();
      expect(screen.queryByText(/unknown-field|unsure/)).toBeNull();
      const overstay = screen.getByRole("checkbox", {
        name: new RegExp(excluded),
      });
      fireEvent.click(overstay);
      fireEvent.click(screen.getByRole("checkbox", { name: expected }));
      expect(
        (screen.getByRole("textbox") as HTMLTextAreaElement).value,
      ).toContain(excluded);
      fireEvent.click(overstay);
      expect(screen.getByRole("textbox")).toHaveValue(expected);
      fireEvent.click(screen.getByRole("button", { name: copy }));
      await waitFor(() => expect(writeText).toHaveBeenCalledWith(expected));
      expect(screen.getByRole("link")).toHaveAttribute("href", receiptUrl);
      expect(screen.getByRole("img")).toHaveAttribute(
        "data-qr-value",
        receiptUrl,
      );
      expect(decodeURIComponent(receiptUrl!)).not.toMatch(
        /Japan|Jepang|overstay|health_flag/i,
      );
      expect(window.sessionStorage.getItem(VISA_ORACLE_CONSENT_KEY)).toBe(
        storedReceipt,
      );
      expect(
        emitVisaOracleTelemetry.mock.calls.map(([payload]) =>
          Object.keys(payload).sort(),
        ),
      ).toEqual([["correlationHash", "event", "state"]]);
      fireEvent.click(consent);
      expect(screen.queryByText(choose)).toBeNull();
      expect(screen.queryByRole("link")).toBeNull();
      fireEvent.click(consent);
      fireEvent.click(screen.getByText(choose));
      expect(
        screen.getByRole("checkbox", { name: expected }),
      ).not.toBeChecked();
      expect(screen.queryByRole("textbox")).toBeNull();
    },
  );

  it("requires guardian confirmation and keeps the manual preview available when clipboard access fails", async () => {
    const writeText = vi
      .fn()
      .mockRejectedValue(new Error("Clipboard access denied"));
    vi.stubGlobal(
      "navigator",
      Object.create(window.navigator, { clipboard: { value: { writeText } } }),
    );
    render(
      <ConsentHandoff
        language="en"
        state="HUMAN_REVIEW_REQUIRED"
        guardianConsentRequired
        whatsappNumber="628400022000"
        facts={{ nationalities: "JP" }}
      />,
    );
    const guardian = screen.getByRole("checkbox", {
      name: /parent or legal guardian/,
    });
    const consent = screen.getByRole("checkbox", { name: /I consent to open/ });
    expect(consent).toBeDisabled();
    fireEvent.click(guardian);
    expect(
      screen.queryByText("Choose answers to share with my advisor"),
    ).toBeNull();
    fireEvent.click(consent);
    fireEvent.click(
      screen.getByText("Choose answers to share with my advisor"),
    );
    const answer = screen.getByRole("checkbox", { name: /Japan/ });
    fireEvent.click(answer);
    fireEvent.click(
      screen.getByRole("button", { name: "Copy selected answers" }),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Select and copy the text",
    );
    expect(screen.getByRole("textbox")).toHaveValue(
      "Which nationalities appear on your passports? — Japan (JP)",
    );
    fireEvent.click(guardian);
    expect(consent).toBeDisabled();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
    expect(window.sessionStorage.getItem(VISA_ORACLE_CONSENT_KEY)).toBeNull();
  });

  it("renders no WhatsApp link or QR until consent is explicit", () => {
    render(
      <ConsentHandoff
        language="en"
        state="SUPPORTED_CANDIDATES"
        whatsappNumber="628400022000"
      />,
    );

    expect(screen.queryByRole("link", { name: "Open WhatsApp" })).toBeNull();
    expect(screen.queryByRole("img")).toBeNull();

    fireEvent.click(screen.getByRole("checkbox"));

    expect(screen.getByRole("link", { name: "Open WhatsApp" })).toBeVisible();
    expect(screen.getByRole("img")).toBeVisible();
  });

  it("uses Indonesian 'pengalihan' for the guardian consent, never 'handoff'", () => {
    render(
      <ConsentHandoff
        language="id"
        state="HUMAN_REVIEW_REQUIRED"
        whatsappNumber="628400022000"
        guardianConsentRequired
      />,
    );

    const guardianText =
      screen.getAllByRole("checkbox")[0].closest("label")?.textContent ?? "";
    expect(guardianText).toContain(
      "menyetujui pengalihan ke WhatsApp ini untuk anak di bawah umur",
    );
    expect(guardianText).not.toContain("handoff");
    expect(document.body.textContent).not.toMatch(/handoff/i);
  });

  it.each(HANDOFF_CONTEXTS)(
    "requires guardian confirmation for %j",
    (context) => {
      render(
        <ConsentHandoff
          language="en"
          {...context}
          whatsappNumber="628400022000"
          guardianConsentRequired
        />,
      );

      const [guardian, whatsapp] = screen.getAllByRole("checkbox");
      expect(guardian).not.toBeChecked();
      expect(whatsapp).toBeDisabled();
      expect(
        screen.getByText(
          "Confirm parent or guardian authority before WhatsApp consent.",
        ),
      ).toBeInTheDocument();

      fireEvent.click(guardian);
      expect(whatsapp).toBeEnabled();
      expect(screen.queryByRole("link", { name: "Open WhatsApp" })).toBeNull();

      fireEvent.click(whatsapp);
      expect(screen.getByRole("link", { name: "Open WhatsApp" })).toBeVisible();

      fireEvent.click(guardian);
      expect(whatsapp).toBeDisabled();
      expect(screen.queryByRole("link", { name: "Open WhatsApp" })).toBeNull();
    },
  );

  it.each(HANDOFF_CONTEXTS)(
    "revokes %j at its wall-clock expiry without a remount",
    (context) => {
      vi.useFakeTimers();
      const grantedAt = new Date("2026-08-03T12:00:00.000Z");
      vi.setSystemTime(grantedAt);
      const values = new Map<string, string>();
      const storage = {
        getItem: (key: string) => values.get(key) ?? null,
        setItem: (key: string, value: string) => values.set(key, value),
        removeItem: (key: string) => values.delete(key),
      };
      render(
        <StrictMode>
          <ConsentHandoff
            language="en"
            {...context}
            whatsappNumber="628400022000"
            storage={storage}
            createReceiptId={() => "receipt-expiring"}
          />
        </StrictMode>,
      );

      const checkbox = screen.getByRole("checkbox");
      fireEvent.click(checkbox);
      expect(checkbox).toBeChecked();
      expect(screen.getByRole("link", { name: "Open WhatsApp" })).toBeVisible();
      expect(screen.getByRole("img")).toBeVisible();
      expect(values.has(VISA_ORACLE_CONSENT_KEY)).toBe(true);

      act(() => {
        vi.advanceTimersByTime(VISA_ORACLE_CONSENT_TTL_MS - 1);
      });
      expect(checkbox).toBeChecked();
      expect(values.has(VISA_ORACLE_CONSENT_KEY)).toBe(true);

      act(() => {
        vi.advanceTimersByTime(1);
      });

      expect(checkbox).not.toBeChecked();
      expect(screen.queryByRole("link", { name: "Open WhatsApp" })).toBeNull();
      expect(screen.queryByRole("img")).toBeNull();
      expect(values.has(VISA_ORACLE_CONSENT_KEY)).toBe(false);
    },
  );

  it.each([
    [
      "en",
      "Open WhatsApp",
      "Hello Bali Zero. I would like to speak with a consultant about Visa Oracle.\nNo interview answers are included in this message.",
    ],
    [
      "id",
      "Buka WhatsApp",
      "Halo Bali Zero. Saya ingin berbicara dengan konsultan tentang Visa Oracle.\nPesan ini tidak menyertakan jawaban wawancara.",
    ],
  ] as const)(
    "opens a generic %s consultation without a result or interview data",
    async (language, linkName, expectedMessage) => {
      // Even an untyped caller cannot smuggle assessment data into this context.
      const input = {
        language,
        context: "CONSULTATION",
        state: "HUMAN_REVIEW_REQUIRED",
        assessmentReference: "abcdef8400001000",
        answers: { fixture: "SYNTHETIC_ONLY" },
        whatsappNumber: "628400022000",
        createReceiptId: () => "receipt-consultation",
      } as unknown as ConsentHandoffProps;
      render(<ConsentHandoff {...input} />);

      expect(screen.queryByRole("link")).toBeNull();
      expect(screen.queryByRole("img")).toBeNull();
      fireEvent.click(screen.getByRole("checkbox"));
      const link = screen.getByRole("link", { name: linkName });
      const href = link.getAttribute("href")!;
      expect(new URL(href).searchParams.get("text")).toBe(expectedMessage);
      expect(screen.getByRole("img")).toHaveAttribute("data-qr-value", href);
      const receipt = JSON.parse(
        window.sessionStorage.getItem(VISA_ORACLE_CONSENT_KEY)!,
      );
      expect(receipt.scope).toEqual({ context: "CONSULTATION" });
      expect(JSON.stringify(receipt)).not.toMatch(
        /SYNTHETIC_ONLY|abcdef8400001000|HUMAN_REVIEW_REQUIRED/,
      );

      fireEvent.click(link);
      await act(async () => Promise.resolve());
      expect(emitVisaOracleTelemetry.mock.calls).toEqual([
        [
          {
            event: "visa_oracle_v2_consent_granted",
            correlationHash: "a".repeat(64),
          },
        ],
        [
          {
            event: "visa_oracle_v2_handoff_opened",
            correlationHash: "a".repeat(64),
          },
        ],
      ]);
      fireEvent.click(screen.getByRole("checkbox"));
      expect(screen.queryByRole("link")).toBeNull();
      expect(window.sessionStorage.getItem(VISA_ORACLE_CONSENT_KEY)).toBeNull();
    },
  );

  it("requires fresh consent in both directions between result and generic consultation", () => {
    const shared = { language: "en" as const, whatsappNumber: "628400022000" };
    const view = render(
      <ConsentHandoff
        {...shared}
        state="NEEDS_INPUT"
        assessmentReference="abcdef8400001000"
      />,
    );
    fireEvent.click(screen.getByRole("checkbox"));

    view.rerender(<ConsentHandoff {...shared} context="CONSULTATION" />);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    fireEvent.click(screen.getByRole("checkbox"));

    view.rerender(
      <ConsentHandoff
        {...shared}
        state="NEEDS_INPUT"
        assessmentReference="abcdef8400001000"
      />,
    );
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByRole("checkbox")).not.toBeChecked();
  });

  it.each([
    [
      "en",
      "WhatsApp is not available from this page right now. You can finish the interview and print or save your result at the end.",
    ],
    [
      "id",
      "WhatsApp belum tersedia dari halaman ini saat ini. Anda dapat menyelesaikan wawancara lalu mencetak atau menyimpan hasil Anda di akhir.",
    ],
  ] as const)(
    "does not promise a nonexistent result when %s consultation is unavailable",
    (language, message) => {
      render(
        <ConsentHandoff
          language={language}
          context="CONSULTATION"
          whatsappNumber=""
        />,
      );
      expect(screen.getByRole("status")).toHaveTextContent(message);
      expect(screen.queryByRole("checkbox")).toBeNull();
    },
  );

  it("uses a minimal receipt and never serializes interview facts into WhatsApp", () => {
    const values = new Map<string, string>();
    const storage = {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => values.set(key, value),
      removeItem: (key: string) => values.delete(key),
    };
    render(
      <ConsentHandoff
        language="en"
        state="NEEDS_INPUT"
        assessmentReference="abcdef8400001000"
        whatsappNumber="+628400022000"
        storage={storage}
        now={() => new Date("2026-08-03T12:00:00.000Z")}
        createReceiptId={() => "receipt-1"}
      />,
    );

    fireEvent.click(screen.getByRole("checkbox"));
    const href = screen
      .getByRole("link", { name: "Open WhatsApp" })
      .getAttribute("href");
    expect(href).toContain("https://wa.me/628400022000?text=");
    const message = decodeURIComponent(href?.split("?text=")[1] ?? "");
    expect(message).toContain("Result state: NEEDS_INPUT");
    expect(message).toContain("Assessment reference: abcdef8400001000");
    expect(message).not.toMatch(/nationality|passport|family|answers?:\s*\{/i);

    const receipt = JSON.parse(Array.from(values.values())[0]);
    expect(receipt).toEqual({
      schemaVersion: 3,
      receiptId: "receipt-1",
      policyVersion: "visa-oracle-whatsapp-v3",
      purpose: "WHATSAPP_HANDOFF",
      channel: "WHATSAPP",
      scope: {
        context: "ASSESSMENT",
        state: "NEEDS_INPUT",
        assessmentReference: "abcdef8400001000",
      },
      grantedAtIso: "2026-08-03T12:00:00.000Z",
      expiresAtIso: "2026-08-03T14:00:00.000Z",
    });
    expect(JSON.stringify(receipt)).not.toMatch(
      /nationality|passport|family|candidate|facts/i,
    );
  });

  it("requires fresh consent when the decision scope changes and restores only the same scope", async () => {
    const values = new Map<string, string>();
    const storage = {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => values.set(key, value),
      removeItem: (key: string) => values.delete(key),
    };
    const props = {
      language: "en" as const,
      state: "SUPPORTED_CANDIDATES" as const,
      assessmentReference: "aaaaaaaaaaaaaaaa",
      whatsappNumber: "628400022000",
      storage,
      now: () => new Date("2026-08-03T12:00:00.000Z"),
      createReceiptId: () => "receipt-scoped",
    };
    const first = render(<ConsentHandoff {...props} />);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(screen.getByRole("link", { name: "Open WhatsApp" })).toBeVisible();

    first.unmount();
    const reload = render(<ConsentHandoff {...props} />);
    await waitFor(() =>
      expect(screen.getByRole("link", { name: "Open WhatsApp" })).toBeVisible(),
    );

    reload.rerender(
      <ConsentHandoff {...props} assessmentReference="bbbbbbbbbbbbbbbb" />,
    );
    await waitFor(() =>
      expect(screen.queryByRole("link", { name: "Open WhatsApp" })).toBeNull(),
    );
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    expect(values.size).toBe(0);
  });

  it("omits an unvalidated assessment reference and clears consent on revocation", () => {
    const values = new Map<string, string>();
    const storage = {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => values.set(key, value),
      removeItem: (key: string) => values.delete(key),
    };
    render(
      <ConsentHandoff
        language="en"
        state="SUPPORTED_CANDIDATES"
        assessmentReference="assessment-opaque-123"
        whatsappNumber="628400022000"
        storage={storage}
        now={() => new Date("2026-08-03T12:00:00.000Z")}
        createReceiptId={() => "receipt-revocable"}
      />,
    );

    const checkbox = screen.getByRole("checkbox");
    fireEvent.click(checkbox);
    const href = screen
      .getByRole("link", { name: "Open WhatsApp" })
      .getAttribute("href");
    expect(decodeURIComponent(href ?? "")).not.toContain(
      "Assessment reference",
    );
    expect(values.size).toBe(1);

    fireEvent.click(checkbox);
    expect(screen.queryByRole("link", { name: "Open WhatsApp" })).toBeNull();
    expect(values.size).toBe(0);
  });

  it("records only hashed consent/open telemetry", async () => {
    const onWhatsAppOpen = vi.fn();
    render(
      <ConsentHandoff
        language="id"
        state="HUMAN_REVIEW_REQUIRED"
        whatsappNumber="628400022000"
        createReceiptId={() => "receipt-sensitive"}
        onWhatsAppOpen={onWhatsAppOpen}
      />,
    );

    fireEvent.click(screen.getByRole("checkbox"));
    await act(async () => Promise.resolve());
    fireEvent.click(screen.getByRole("img"));
    expect(onWhatsAppOpen).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("link", { name: "Buka WhatsApp" }));
    await act(async () => Promise.resolve());

    expect(onWhatsAppOpen).toHaveBeenCalledTimes(1);

    expect(nonReversibleHash).toHaveBeenCalledWith("receipt-sensitive");
    expect(emitVisaOracleTelemetry).toHaveBeenNthCalledWith(1, {
      event: "visa_oracle_v2_consent_granted",
      state: "HUMAN_REVIEW_REQUIRED",
      correlationHash: "a".repeat(64),
    });
    expect(emitVisaOracleTelemetry).toHaveBeenNthCalledWith(2, {
      event: "visa_oracle_v2_handoff_opened",
      state: "HUMAN_REVIEW_REQUIRED",
      correlationHash: "a".repeat(64),
    });
  });

  it("fails closed when the configured WhatsApp number is missing or invalid", () => {
    const { rerender } = render(
      <ConsentHandoff
        language="en"
        state="TEMPORARILY_UNAVAILABLE"
        whatsappNumber="not-a-phone"
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent(
      "WhatsApp is not available from this page right now. You can print or save this result and bring it to a Bali Zero consultant.",
    );
    expect(screen.queryByRole("checkbox")).toBeNull();

    rerender(
      <ConsentHandoff
        language="id"
        state="TEMPORARILY_UNAVAILABLE"
        whatsappNumber=""
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent(
      "WhatsApp belum tersedia dari halaman ini saat ini. Anda dapat mencetak atau menyimpan hasil ini dan membawanya ke konsultan Bali Zero.",
    );
  });

  // PR-O4 / Δ2: the visitor no longer reads the configuration string, so the
  // misconfiguration must still reach US. A hidden defect with no witness is
  // the worse of the two failures.
  it.each([["not-a-phone"], [""], ["+62"]])(
    "reports the unconfigured handoff internally while the visitor reads no configuration string (%j)",
    (whatsappNumber) => {
      const { container } = render(
        <ConsentHandoff
          language="en"
          state="HUMAN_REVIEW_REQUIRED"
          whatsappNumber={whatsappNumber}
        />,
      );

      expect(container.textContent).not.toContain("is not configured");
      expect(emitVisaOracleTelemetry).toHaveBeenCalledWith({
        event: "visa_oracle_v2_handoff_unconfigured",
        state: "HUMAN_REVIEW_REQUIRED",
      });
    },
  );

  it("reports nothing internally once a valid number is configured", () => {
    render(
      <ConsentHandoff
        language="en"
        state="HUMAN_REVIEW_REQUIRED"
        whatsappNumber="628400022000"
      />,
    );
    expect(emitVisaOracleTelemetry).not.toHaveBeenCalledWith(
      expect.objectContaining({
        event: "visa_oracle_v2_handoff_unconfigured",
      }),
    );
  });
});
