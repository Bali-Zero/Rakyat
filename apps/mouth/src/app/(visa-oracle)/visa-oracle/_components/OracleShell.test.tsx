import { StrictMode } from "react";
import { markAttempt } from "../_lib/public-display";
import { renderToString } from "react-dom/server";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const emitVisaOracleTelemetry = vi.hoisted(() => vi.fn());
const sendReferralMetric = vi.hoisted(() => vi.fn());
const nonReversibleHash = vi.hoisted(() =>
  vi.fn(async (value: string) =>
    value.startsWith("{") ? "e".repeat(64) : "i".repeat(64),
  ),
);
vi.mock("../_lib/telemetry", async (importOriginal) => {
  const original = await importOriginal<typeof import("../_lib/telemetry")>();
  return { ...original, emitVisaOracleTelemetry, nonReversibleHash };
});
vi.mock("../_lib/referral-metrics", () => ({ sendReferralMetric }));

import {
  createInterviewSnapshot,
  flowReducer,
  initialFlowState,
  type FlowState,
} from "../_lib/flow";
import { VISA_ORACLE_IDENTITY_KEY } from "../_lib/evaluation-identity-store";
import {
  VISA_ORACLE_RESUME_KEY,
  VISA_ORACLE_RESUME_TTL_MS,
  saveInterviewResume,
} from "../_lib/resume-store";
import {
  makeVisaOracleResponse,
  TEST_NOW,
} from "../_lib/visa-oracle-public-test-fixture";
import { translate, type I18nKey } from "../_lib/i18n";
import { OracleShell } from "./OracleShell";
import * as outcomeSheet from "./OutcomeSheet";

const ANSWERS = [
  ["in_indonesia", "no"],
  // Offshore now asks a single permit-status gate question, converging
  // immediately on "no" (fixed 2026-08-24, D12 offshore-reachability P0,
  // then re-fixed same day after a funnel-cost review) — answered "no"
  // to preserve this fixture's original downstream intent. D19
  // (2026-09-16): that convergence lands on `nationalities` directly —
  // `overstay_days` is no longer asked offshore at all, so it is not
  // answered here either.
  ["holds_stay_permit", "no"],
  ["nationalities", "US"],
  ["birth_date", "1990-01-01"],
  ["category", "tourism"],
  ["trip_scope", "single"],
  ["stay_days", "30"],
  ["entry_pattern", "SINGLE"],
  ["review_gate", "none"],
] as const;
type FixtureState = NonNullable<Parameters<typeof makeVisaOracleResponse>[0]>;

function verdictSnapshot(
  answers: readonly (readonly [string, string])[] = ANSWERS,
): ReturnType<typeof createInterviewSnapshot> {
  let state: FlowState = flowReducer(initialFlowState(), { type: "ADVANCE" });
  for (const [questionId, value] of answers) {
    state = flowReducer(state, { type: "ANSWER", questionId, value });
  }
  state = flowReducer(state, { type: "ADVANCE" });
  expect(state.history[state.history.length - 1]).toEqual({ kind: "verdict" });
  return createInterviewSnapshot(state, new Date());
}

function installVerdictResume(
  answers: readonly (readonly [string, string])[] = ANSWERS,
): void {
  expect(
    saveInterviewResume(verdictSnapshot(answers), { now: new Date() }),
  ).toBe(true);
}

async function confirmReview(requests = 0, language: "en" | "id" = "en") {
  await screen.findByRole("heading", {
    name: translate(language, "confirmation.title"),
  });
  const confirm = screen.getByRole("button", {
    name: translate(language, "confirmation.cta"),
  });
  expect(global.fetch).toHaveBeenCalledTimes(requests);
  expect(document.querySelector(".oracle-verdict-card")).toBeNull();
  fireEvent.click(confirm);
}

function engineFetch(
  state: FixtureState = "SUPPORTED_CANDIDATES",
  mode: "ENGINE" | "CURATED" = "ENGINE",
) {
  const response = makeVisaOracleResponse(state);
  response.mode = mode;
  return vi.fn<typeof fetch>(
    async () =>
      new Response(JSON.stringify(response), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
  );
}

function capturedRequests(request: ReturnType<typeof engineFetch>) {
  return request.mock.calls.map(([, init]) => ({
    key: new Headers(init?.headers).get("Idempotency-Key"),
    body: JSON.parse(String(init?.body)),
  }));
}

function engineErrorResponse(status: number): Response {
  return new Response(JSON.stringify({ error: `HTTP ${status}` }), {
    status,
    headers: { "content-type": "application/json" },
  });
}

async function expectStateHeading(state: FixtureState) {
  // The engine fixture's NO_SUPPORTED_PATH names no alternative, so it carries
  // the no-door headline rather than the "here’s what instead" one.
  const key =
    state === "NO_SUPPORTED_PATH"
      ? "verdict.headline.NO_SUPPORTED_PATH_NO_DOOR"
      : `verdict.headline.${state}`;
  expect(
    await screen.findByRole("heading", {
      name: translate("en", key as I18nKey),
    }),
  ).toBeInTheDocument();
}

async function completeFreshInterview(): Promise<void> {
  fireEvent.click(await screen.findByRole("button", { name: /^start$/i }));
  fireEvent.click(
    await screen.findByRole("button", { name: /planning ahead/i }),
  );

  // Offshore now asks a single permit-status gate question before
  // converging (fixed 2026-08-24, D12 offshore-reachability P0, then
  // re-fixed same day after a funnel-cost review — see flow.ts's
  // `in_indonesia`/`holds_stay_permit` cases). "no" here converges
  // straight to nationalities with no further permit questions — the
  // current-status fact resolves from this answer alone via
  // fact-mapper.ts's synthesized NO_STAY_PERMIT (see fact-mapper.test.ts
  // for that proof). D19 (2026-09-16): `overstay_days` is no longer part
  // of that convergence either — you cannot overstay while outside
  // Indonesia, so no days question is rendered here any more.
  await screen.findByRole("heading", {
    name: /do you currently hold a limited or permanent stay permit/i,
  });
  fireEvent.click(await screen.findByRole("button", { name: /^no$/i }));

  fireEvent.change(await screen.findByRole("combobox"), {
    target: { value: "US" },
  });
  fireEvent.click(screen.getByRole("button", { name: /^add country$/i }));
  fireEvent.click(screen.getByRole("button", { name: /^continue$/i }));

  const birthDate =
    document.querySelector<HTMLInputElement>('input[type="date"]');
  expect(birthDate).not.toBeNull();
  fireEvent.change(birthDate!, { target: { value: "1990-01-01" } });
  fireEvent.click(screen.getByRole("button", { name: /see my options/i }));

  fireEvent.click(
    await screen.findByRole("button", { name: /tourism.*short visit/i }),
  );
  fireEvent.click(
    await screen.findByRole("button", { name: /one main purpose/i }),
  );
  fireEvent.change(await screen.findByRole("textbox", { name: /./ }), {
    target: { value: "30" },
  });
  fireEvent.click(screen.getByRole("button", { name: /^continue$/i }));
  fireEvent.click(await screen.findByRole("button", { name: /^one entry$/i }));
  fireEvent.click(
    await screen.findByRole("checkbox", { name: /none of these apply/i }),
  );
  fireEvent.click(screen.getByRole("button", { name: /see my options/i }));

  await screen.findByRole("heading", { name: /here.s what you told us/i });
  fireEvent.click(
    screen.getByRole("button", {
      name: translate("en", "confirmation.cta"),
    }),
  );
}

describe("OracleShell authoritative evaluate integration", () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    // Successful fixtures were evaluated at TEST_NOW. Keep actual timers.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(TEST_NOW));
    window.sessionStorage.clear();
    window.localStorage.clear();
    emitVisaOracleTelemetry.mockReset();
    nonReversibleHash.mockClear();
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_MODE", "ENGINE");
    installVerdictResume();
  });

  it.each([
    ["en", "Saved until", "Clear saved interview"],
    ["id", "Tersimpan hingga", "Hapus wawancara tersimpan"],
  ] as const)(
    "shows the exact shorter local expiry and removes it on clear (%s)",
    async (language, label, clear) => {
      const now = new Date();
      const ttlMs = 57_000;
      const end = new Date(now.getTime() + ttlMs);
      expect(saveInterviewResume(verdictSnapshot(), { now, ttlMs })).toBe(true);
      global.fetch = vi.fn<typeof fetch>();
      render(
        <StrictMode>
          <OracleShell initialLanguage={language} />
        </StrictMode>,
      );
      const time = await screen.findByText(
        label + " " + end.toTimeString().slice(0, 8),
      );
      expect(time).toHaveAttribute("datetime", end.toISOString());
      fireEvent.click(screen.getByRole("button", { name: clear }));
      expect(time).not.toBeInTheDocument();
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
      expect(global.fetch).not.toHaveBeenCalled();
    },
  );

  it("keeps the minimum observed lifetime when focus returns before a delayed timer", async () => {
    const start = Date.now();
    const original = sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!;
    const shorter = new Date(start + 60_000).toISOString();
    global.fetch = vi.fn<typeof fetch>();
    render(<OracleShell />);
    const time = await screen.findByText(/^Saved until /);
    sessionStorage.setItem(
      VISA_ORACLE_RESUME_KEY,
      JSON.stringify({
        ...JSON.parse(original),
        expiresAtIso: shorter,
      }),
    );
    fireEvent.focus(window);
    expect(time).toHaveAttribute("datetime", shorter);
    sessionStorage.setItem(VISA_ORACLE_RESUME_KEY, original);
    vi.setSystemTime(start + 59_999);
    fireEvent(window, new Event("pageshow"));
    expect(time).toHaveAttribute("datetime", shorter);
    vi.setSystemTime(start + 60_000);
    fireEvent(document, new Event("visibilitychange"));
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
    expect(time).not.toBeInTheDocument();
    expect(
      screen.getByRole("heading", {
        name: translate("en", "confirmation.title"),
      }),
    ).toBeVisible();
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it("shortens the displayed deadline when hashing detects a shorter stored lifetime", async () => {
    let finish!: (digest: string) => void;
    nonReversibleHash.mockImplementationOnce(
      () =>
        new Promise<string>((resolve) => {
          finish = resolve;
        }),
    );
    global.fetch = vi.fn<typeof fetch>(() => new Promise<Response>(() => {}));
    render(<OracleShell />);
    await confirmReview();
    await waitFor(() => expect(nonReversibleHash).toHaveBeenCalledOnce());
    const time = await screen.findByText(/^Saved until /);
    const shorter = new Date(Date.now() + 50_000).toISOString();
    const value = JSON.parse(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!);
    sessionStorage.setItem(
      VISA_ORACLE_RESUME_KEY,
      JSON.stringify({ ...value, expiresAtIso: shorter }),
    );
    await act(async () => finish("b".repeat(64)));
    await waitFor(() => expect(global.fetch).toHaveBeenCalledOnce());
    expect(
      JSON.parse(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)!)
        .expiresAtIso,
    ).toBe(shorter);
    expect(time).toHaveAttribute("datetime", shorter);
    expect(
      JSON.parse(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!).expiresAtIso,
    ).toBe(shorter);
  });

  it.each(["en", "id"] as const)(
    "explains a failed first save without interrupting the interview (%s)",
    async (language) => {
      sessionStorage.clear();
      const request = vi.fn<typeof fetch>();
      global.fetch = request;
      const write = Storage.prototype.setItem;
      const writes = vi
        .spyOn(Storage.prototype, "setItem")
        .mockImplementation(function (
          this: Storage,
          key: string,
          value: string,
        ) {
          if (key === VISA_ORACLE_RESUME_KEY) {
            throw new DOMException("Test capacity", "QuotaExceededError");
          }
          write.call(this, key, value);
        });
      const { container } = render(<OracleShell initialLanguage={language} />);
      const en = language === "en";
      const save = () =>
        screen.getByRole("checkbox", {
          name: en ? /save my interview/i : /simpan wawancara saya/i,
        });
      const start = () =>
        screen.getByRole("button", { name: en ? "Start" : "Mulai" });
      await screen.findByRole("button", { name: en ? "Start" : "Mulai" });
      fireEvent.click(save());
      fireEvent.click(start());
      const message = () => screen.getByRole("alert");
      const warning = /saving stopped/i;
      const peringatan = /penyimpanan berhenti/i;
      expect(message()).toHaveTextContent(en ? warning : peringatan);
      expect(message()).toHaveTextContent(
        en ? /without reloading/i : /tanpa memuat ulang/i,
      );
      expect(container.querySelector(".oracle-clear-save")).toBeNull();
      writes.mockRestore();
      fireEvent.click(
        screen.getByRole("button", {
          name: translate(language, "q.in_indonesia.opt.no"),
        }),
      );
      const toggle = container.querySelectorAll(
        ".oracle-topbar .oracle-toggle-group button",
      );
      fireEvent.click(toggle[en ? 1 : 0]);
      expect(message()).toHaveTextContent(en ? peringatan : warning);
      expect(screen.getByRole("heading", { name: /KITAS/ })).toBeVisible();
      fireEvent.click(toggle[en ? 0 : 1]);
      const back = () =>
        fireEvent.click(
          screen.getByRole("button", {
            name: translate(language, "back.button"),
          }),
        );
      back();
      back();
      expect(save()).not.toBeChecked();
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
      // A new start without saving ends the preceding draft's notice.
      fireEvent.click(start());
      expect(container.querySelector(".oracle-save-notice")).toBeNull();
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
      back();
      fireEvent.click(save());
      fireEvent.click(start());
      expect(container.querySelector(".oracle-clear-save")).toBeVisible();
      expect(screen.queryByRole("alert")).toBeNull();
      expect(request).not.toHaveBeenCalled();
    },
  );

  it.each(["en", "id"] as const)(
    "replaces the saved-until row on eviction without moving focus (%s)",
    async (language) => {
      sessionStorage.clear();
      const en = language === "en";
      render(<OracleShell initialLanguage={language} />);
      fireEvent.click(
        await screen.findByRole("checkbox", {
          name: en ? /save my interview/i : /simpan wawancara saya/i,
        }),
      );
      fireEvent.click(
        screen.getByRole("button", { name: en ? "Start" : "Mulai" }),
      );
      const choice = screen.getByRole("button", {
        name: en ? /planning ahead/i : /sedang merencanakan/i,
      });
      const bar = document.querySelector(".oracle-atlas-header");
      expect(bar?.querySelector("time")).toBeVisible();
      choice.focus();
      sessionStorage.removeItem(VISA_ORACLE_RESUME_KEY);
      fireEvent(window, new Event("pageshow"));
      const notice = screen.getByRole("alert");
      expect(bar).toContainElement(notice);
      expect(bar?.querySelector("time")).toBeNull();
      expect(notice).toHaveTextContent(
        en ? /saving stopped/i : /penyimpanan berhenti/i,
      );
      expect(choice).toHaveFocus();
      fireEvent.click(choice);
      expect(screen.getByRole("heading", { name: /KITAS/ })).toBeVisible();
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
    },
  );

  it.each(["en", "id"] as const)(
    "reports a shorter deadline already reached at the first recheck (%s)",
    async (language) => {
      sessionStorage.clear();
      const en = language === "en";
      const { container } = render(<OracleShell initialLanguage={language} />);
      const start = () =>
        screen.getByRole("button", { name: en ? "Start" : "Mulai" });
      fireEvent.click(await screen.findByRole("checkbox"));
      fireEvent.click(start());
      const saved = JSON.parse(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!);
      const end = Date.now() + 1000;
      sessionStorage.setItem(
        VISA_ORACLE_RESUME_KEY,
        JSON.stringify({ ...saved, expiresAtIso: new Date(end).toISOString() }),
      );
      vi.setSystemTime(end + (en ? 0 : 1));
      fireEvent(window, new Event("pageshow"));
      fireEvent.focus(window);
      expect(screen.queryByRole("alert")).toBeNull();
      expect(screen.getByRole("status")).toHaveTextContent(
        en ? /saved interview expired/i : /sudah kedaluwarsa/i,
      );
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
      fireEvent.click(
        screen.getByRole("button", {
          name: translate(language, "back.button"),
        }),
      );
      fireEvent.click(start());
      expect(container.querySelector(".oracle-save-notice")).toBeNull();
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
    },
  );

  it("keeps the Indonesian expiry notice when cleanup runs twice at a shorter deadline", async () => {
    sessionStorage.clear();
    render(<OracleShell initialLanguage="id" />);
    fireEvent.click(
      await screen.findByRole("checkbox", { name: /simpan wawancara saya/i }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Mulai" }));
    const saved = JSON.parse(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!);
    const end = Date.now() + 1000;
    sessionStorage.setItem(
      VISA_ORACLE_RESUME_KEY,
      JSON.stringify({ ...saved, expiresAtIso: new Date(end).toISOString() }),
    );
    // The first read begins in time. Its immediate verification reaches the boundary.
    const get = Storage.prototype.getItem;
    let read = false;
    const spy = vi
      .spyOn(Storage.prototype, "getItem")
      .mockImplementation(function (this: Storage, key: string) {
        const raw = get.call(this, key);
        if (key === VISA_ORACLE_RESUME_KEY && !read) {
          read = true;
          vi.setSystemTime(end);
        }
        return raw;
      });
    fireEvent.focus(window);
    spy.mockRestore();
    expect(read).toBe(true);
    expect(screen.getByRole("status")).toHaveTextContent(/sudah kedaluwarsa/i);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
    expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
  });

  it("does not claim to save when storage silently retains an earlier answer", async () => {
    sessionStorage.clear();
    render(<OracleShell />);
    fireEvent.click(
      await screen.findByRole("checkbox", { name: /save my interview/i }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(await screen.findByText(/^Saved until /)).toBeVisible();
    const write = Storage.prototype.setItem;
    const spy = vi
      .spyOn(Storage.prototype, "setItem")
      .mockImplementation(function (this: Storage, key: string, value: string) {
        if (key !== VISA_ORACLE_RESUME_KEY) write.call(this, key, value);
      });
    fireEvent.click(screen.getByRole("button", { name: /planning ahead/i }));
    spy.mockRestore();
    expect(screen.getByRole("alert")).toHaveTextContent(/saving stopped/i);
    expect(screen.queryByText(/^Saved until /)).toBeNull();
    expect(screen.getByRole("heading", { name: /KITAS/ })).toBeVisible();
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
  });

  it("reports an interrupted update, keeps the question and does not retry the save", async () => {
    sessionStorage.clear();
    render(<OracleShell />);
    fireEvent.click(
      await screen.findByRole("checkbox", { name: /save my interview/i }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(await screen.findByText(/^Saved until /)).toBeVisible();
    const write = Storage.prototype.setItem;
    const spy = vi
      .spyOn(Storage.prototype, "setItem")
      .mockImplementation(function (this: Storage, key: string, value: string) {
        if (key === VISA_ORACLE_RESUME_KEY) throw new Error("Write failed");
        write.call(this, key, value);
      });
    fireEvent.click(screen.getByRole("button", { name: /planning ahead/i }));
    spy.mockRestore();
    expect(screen.getByRole("alert")).toHaveTextContent(/saving stopped/i);
    expect(screen.queryByText(/^Saved until /)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "No" }));
    expect(screen.getByRole("combobox")).toBeVisible();
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
  });

  it("distinguishes an expired save from a storage error or a deliberate clear", async () => {
    sessionStorage.clear();
    render(<OracleShell />);
    fireEvent.click(
      await screen.findByRole("checkbox", { name: /save my interview/i }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    await screen.findByText(/^Saved until /);
    vi.setSystemTime(Date.now() + VISA_ORACLE_RESUME_TTL_MS);
    fireEvent.focus(window);
    expect(screen.getByRole("status")).toHaveTextContent(
      /saved interview expired/i,
    );
    expect(screen.queryByRole("alert")).toBeNull();
    expect(
      screen.getByRole("button", { name: /planning ahead/i }),
    ).toBeVisible();
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
  });

  it("keeps the notice hidden when saving is declined before starting", async () => {
    sessionStorage.clear();
    render(<OracleShell />);
    const save = await screen.findByRole("checkbox", {
      name: /save my interview/i,
    });
    fireEvent.click(save);
    fireEvent.click(save);
    expect(save).not.toBeChecked();
    expect(document.querySelector(".oracle-save-notice")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    fireEvent.focus(window);
    expect(document.querySelector(".oracle-save-notice")).toBeNull();
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
  });

  it("only starts another two-hour lifetime with new consent after clear", async () => {
    sessionStorage.clear();
    render(<OracleShell />);
    const grant = async () => {
      const consent = await screen.findByRole("checkbox", {
        name: /save my interview/i,
      });
      expect(consent).not.toBeChecked();
      fireEvent.click(consent);
      fireEvent.click(await screen.findByRole("button", { name: /^start$/i }));
      const time = await screen.findByText(/^Saved until /);
      const end = new Date(Date.now() + 7_200_000).toISOString();
      expect(time).toHaveAttribute("datetime", end);
      expect(
        JSON.parse(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!)
          .expiresAtIso,
      ).toBe(end);
    };
    await grant();
    fireEvent.click(
      screen.getByRole("button", { name: "Clear saved interview" }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: translate("en", "back.button") }),
    );
    vi.setSystemTime(Date.now() + 10_000);
    fireEvent.focus(window);
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText(/saved interview expired/i)).toBeNull();
    await grant();
  });

  it.each(["en", "id"] as const)(
    "keeps the saved deadline after automatic expiry (%s)",
    async (language) => {
      let finish!: (response: Response) => void;
      global.fetch = vi.fn<typeof fetch>(
        () =>
          new Promise<Response>((resolve) => {
            finish = resolve;
          }),
      );
      render(<OracleShell initialLanguage={language} />);
      await confirmReview(0, language);
      await waitFor(() => expect(global.fetch).toHaveBeenCalledOnce());
      const expires = () =>
        JSON.parse(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!)
          .expiresAtIso;
      const before = expires();
      vi.setSystemTime(Date.parse(TEST_NOW) + 1_800_000);
      await act(async () => finish(Response.json(makeVisaOracleResponse())));
      expect(
        await screen.findByRole("heading", {
          name: translate(language, "confirmation.title"),
        }),
      ).toBeVisible();
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
      expect(expires()).toBe(before);
    },
  );

  it.each(["{Enter}", " "])(
    "returns focus to the interview after clear via %s",
    async (key) => {
      const user = userEvent.setup();
      const { container } = render(<OracleShell />);
      const clear = await screen.findByRole("button", {
        name: "Clear saved interview",
      });
      clear.focus();
      await user.keyboard(key);
      expect(clear).not.toBeInTheDocument();
      expect(container.querySelector(".oracle-main")).toHaveFocus();
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
    },
  );

  it("keeps the first opt-in deadline across a new answer and a language switch", async () => {
    sessionStorage.clear();
    const { container } = render(<OracleShell />);
    fireEvent.click(
      await screen.findByRole("checkbox", { name: /save my interview/i }),
    );
    fireEvent.click(await screen.findByRole("button", { name: /^start$/i }));
    const saved = await screen.findByText(/^Saved until /);
    const end = saved.getAttribute("datetime");
    expect(end).toBe(new Date(Date.now() + 7200000).toISOString());
    vi.setSystemTime(Date.parse(TEST_NOW) + 44000);
    fireEvent.click(
      await screen.findByRole("button", { name: /planning ahead/i }),
    );
    expect(
      JSON.parse(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!).snapshot.facts
        .in_indonesia,
    ).toBe("no");
    fireEvent.click(
      container.querySelectorAll(
        ".oracle-topbar .oracle-toggle-group button",
      )[1],
    );
    expect(await screen.findByText(/^Tersimpan hingga /)).toHaveAttribute(
      "datetime",
      end,
    );
    expect(
      JSON.parse(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!).expiresAtIso,
    ).toBe(end);
  });

  it("caps a previous attempt on resume without granting a longer interview", async () => {
    global.fetch = vi.fn<typeof fetch>(() => new Promise<Response>(() => {}));
    const first = render(<OracleShell />);
    await confirmReview();
    await waitFor(() => expect(global.fetch).toHaveBeenCalledOnce());
    const storage = sessionStorage;
    const read = () => JSON.parse(storage.getItem(VISA_ORACLE_IDENTITY_KEY)!);
    const previous = read();
    expect(previous.entries).toBeTruthy();
    first.unmount();
    const short = new Date(Date.now() + 80000).toISOString();
    const trim = (iso: string) =>
      storage.setItem(
        VISA_ORACLE_RESUME_KEY,
        JSON.stringify({
          ...JSON.parse(storage.getItem(VISA_ORACLE_RESUME_KEY)!),
          expiresAtIso: iso,
        }),
      );
    trim(short);
    render(<OracleShell />);
    expect(await screen.findByText(/^Saved until /)).toHaveAttribute(
      "datetime",
      short,
    );
    expect(read()).toEqual({ ...previous, expiresAtIso: short });
    const shorter = new Date(Date.now() + 61000).toISOString();
    trim(shorter);
    fireEvent.focus(window);
    expect(read()).toEqual({ ...previous, expiresAtIso: shorter });
    expect(global.fetch).toHaveBeenCalledOnce();
  });

  it.each([0, 1])(
    "expires at the shorter timer limit even when the wall clock lags by %d ms",
    async (lag) => {
      global.fetch = vi.fn<typeof fetch>(() => new Promise<Response>(() => {}));
      const first = render(<OracleShell />);
      await confirmReview();
      await waitFor(() => expect(global.fetch).toHaveBeenCalledOnce());
      first.unmount();
      vi.useRealTimers();
      vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"] });
      vi.setSystemTime(new Date(TEST_NOW));
      const original = sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!;
      render(<OracleShell />);
      const consent = screen.getByText(/^Saved until /);
      const shorter = new Date(Date.now() + 12_000).toISOString();
      sessionStorage.setItem(
        VISA_ORACLE_RESUME_KEY,
        JSON.stringify({
          ...JSON.parse(original),
          expiresAtIso: shorter,
        }),
      );
      fireEvent.focus(window);
      expect(consent).toHaveAttribute("datetime", shorter);
      // A longer value reappearing later must not extend consent.
      sessionStorage.setItem(VISA_ORACLE_RESUME_KEY, original);
      act(() => {
        vi.advanceTimersByTime(11_999);
      });
      expect(consent).toBeVisible();
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).not.toBeNull();
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).not.toBeNull();
      vi.setSystemTime(Date.now() - lag);
      act(() => {
        vi.advanceTimersByTime(1);
      });
      expect(consent).not.toBeInTheDocument();
      expect(screen.getByRole("status")).toHaveTextContent(
        /saved interview expired/i,
      );
      expect(screen.queryByRole("alert")).toBeNull();
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
      expect(global.fetch).toHaveBeenCalledOnce();
    },
  );

  it("does not grant a new deadline on an explicit confirmation", async () => {
    const current = () =>
      JSON.parse(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!).expiresAtIso;
    const initial = current();
    vi.setSystemTime(Date.parse(TEST_NOW) + 20_000);
    global.fetch = vi.fn<typeof fetch>(() => new Promise<Response>(() => {}));
    render(<OracleShell />);
    await confirmReview();
    await waitFor(() => expect(global.fetch).toHaveBeenCalledOnce());
    expect(
      JSON.parse(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)!)
        .expiresAtIso,
    ).toBe(initial);
    expect(current()).toBe(initial);
  });

  it("does not change storage when hydration effects repeat", async () => {
    const initial = sessionStorage.getItem(VISA_ORACLE_RESUME_KEY);
    expect(initial).not.toBeNull();
    vi.setSystemTime(Date.parse(TEST_NOW) + 10_000);
    global.fetch = vi.fn<typeof fetch>();
    render(
      <StrictMode>
        <OracleShell />
      </StrictMode>,
    );
    expect(
      await screen.findByRole("heading", {
        name: translate("en", "confirmation.title"),
      }),
    ).toBeVisible();
    expect(global.fetch).not.toHaveBeenCalled();
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBe(initial);
  });

  afterEach(() => {
    vi.useRealTimers();
    global.fetch = originalFetch;
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
    sendReferralMetric.mockReset();
  });

  describe("public result lifetime", () => {
    const baseTime = Date.parse("2026-12-29T22:28:22.000Z");
    const at = (utc: number) => vi.setSystemTime(new Date(utc));
    const reply = (state: FixtureState, when = baseTime, pack = 40) =>
      makeVisaOracleResponse(state, new Date(when).toISOString(), pack);
    const denial = "NO_SUPPORTED_PATH" as const;
    const support = "SUPPORTED_CANDIDATES" as const;
    let elapsed = 0;
    beforeEach(() => {
      elapsed = 0;
      vi.spyOn(performance, "now").mockImplementation(() => elapsed);
      at(baseTime);
      installVerdictResume();
    });

    async function start(
      response: ReturnType<typeof reply>,
      language: "en" | "id" = "en",
      beforeReceipt?: () => void,
    ) {
      global.fetch = vi.fn<typeof fetch>(async () => {
        beforeReceipt?.();
        return Response.json(response);
      });
      render(<OracleShell initialLanguage={language} />);
      await confirmReview(0, language);
      await waitFor(() => expect(global.fetch).toHaveBeenCalledOnce());
      await waitFor(() =>
        expect(
          document.querySelector(".oracle-outcome, .oracle-question"),
        ).not.toBeNull(),
      );
    }
    async function closed(language: "en" | "id" = "en", count = 1) {
      await act(async () => {});
      expect(document.querySelector(".oracle-outcome")).toBeNull();
      expect(
        screen.queryByRole("region", { name: /Your visit|Kunjungan Anda/ }),
      ).toBeNull();
      expect(
        screen.getByRole("heading", {
          name: translate(language, "confirmation.title"),
        }),
      ).toBeVisible();
      expect(global.fetch).toHaveBeenCalledTimes(count);
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
    }

    it.each(["en", "id"] as const)(
      "does not renew the saved interview when a delayed reply expires (%s)",
      async (language) => {
        let finish!: (response: Response) => void;
        global.fetch = vi.fn<typeof fetch>(
          () =>
            new Promise<Response>((resolve) => {
              finish = resolve;
            }),
        );
        const expires = () =>
          JSON.parse(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!)
            .expiresAtIso;
        const view = render(<OracleShell initialLanguage={language} />);
        await confirmReview(0, language);
        await waitFor(() => expect(global.fetch).toHaveBeenCalledOnce());
        const initialExpiry = expires();
        at(baseTime + 1_800_000);
        await act(async () => finish(Response.json(reply(support))));
        await closed(language);
        expect(expires()).toBe(initialExpiry);
        view.unmount();
        render(<OracleShell initialLanguage={language} />);
        expect(
          await screen.findByRole("heading", {
            name: translate(language, "confirmation.title"),
          }),
        ).toBeVisible();
        expect(expires()).toBe(initialExpiry);
        await confirmReview(1, language);
        await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(2));
        expect(expires()).toBe(initialExpiry);
      },
    );

    it("does not refresh the original expiry when hydration effects repeat", async () => {
      const initial = sessionStorage.getItem(VISA_ORACLE_RESUME_KEY);
      expect(initial).not.toBeNull();
      at(baseTime + 10_000);
      global.fetch = vi.fn<typeof fetch>();
      render(
        <StrictMode>
          <OracleShell />
        </StrictMode>,
      );
      expect(
        await screen.findByRole("heading", {
          name: translate("en", "confirmation.title"),
        }),
      ).toBeVisible();
      expect(global.fetch).not.toHaveBeenCalled();
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBe(initial);
    });

    it.each(["clear", "before-send", "timer", "receipt"] as const)(
      "does not revive a cleared identity or overrun the original clock (%s)",
      async (path) => {
        let finish!: (digest: string) => void;
        nonReversibleHash.mockImplementationOnce(
          () =>
            new Promise<string>((resolve) => {
              finish = resolve;
            }),
        );
        let respond!: (r: Response) => void;
        global.fetch = vi.fn<typeof fetch>(
          () =>
            new Promise<Response>((resolve) => {
              respond = resolve;
            }),
        );
        render(<OracleShell />);
        await confirmReview();
        await waitFor(() => expect(nonReversibleHash).toHaveBeenCalledOnce());
        if (path === "clear") {
          const clear = document.querySelector(".oracle-clear-save");
          if (!clear) throw Error("missing deletion control");
          fireEvent.click(clear);
          expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
        } else if (path === "receipt") {
          elapsed = 100;
          at(baseTime + 9_900);
        } else {
          elapsed = 1_800_000;
          if (path === "timer") fireEvent(window, new Event("beforeprint"));
        }
        await act(async () => finish("e".repeat(64)));
        if (path === "timer" || path === "before-send") {
          await closed("en", 0);
          return;
        }
        await waitFor(() => expect(global.fetch).toHaveBeenCalledOnce());
        if (path === "clear") {
          expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
          expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
        }
        const response = reply(support);
        response.sources[0].legal_period_to = new Date(
          baseTime + 10_000,
        ).toISOString();
        if (path === "receipt") elapsed = 199;
        await act(async () => respond(Response.json(response)));
        await expectStateHeading(support);
        if (path === "receipt") {
          elapsed = 200;
          fireEvent(window, new Event("beforeprint"));
          await closed();
        }
      },
    );
    it("withdraws just the live pack notice after reconfirming Undo", async () => {
      await start(reply(support, baseTime, 39));
      fireEvent.click(await screen.findByRole("button", { name: "Edit stay" }));
      fireEvent.change(await screen.findByRole("textbox", { name: /./ }), {
        target: { value: "45" },
      });
      fireEvent.click(screen.getByRole("button", { name: /^continue$/i }));
      fireEvent.click(
        await screen.findByRole("checkbox", { name: /none of these apply/i }),
      );
      fireEvent.click(screen.getByRole("button", { name: /see my options/i }));
      const calls = vi.mocked(global.fetch);
      const next = reply(support, baseTime, 39);
      next.sources[0].legal_period_to = new Date(baseTime + 1000).toISOString();
      calls.mockImplementationOnce(async () => Response.json(next));
      await confirmReview(1);
      await expectStateHeading(support);
      fireEvent.click(screen.getByRole("button", { name: "Undo stay change" }));
      calls.mockImplementationOnce(async () => Response.json(reply(support)));
      await confirmReview(2);
      await expectStateHeading(support);
      const [before, revised, restored] = capturedRequests(calls);
      expect(restored.body.facts).toEqual(before.body.facts);
      expect(restored.body.facts).not.toEqual(revised.body.facts);
      expect(new Set([before.key, revised.key, restored.key]).size).toBe(3);
      elapsed = 999;
      fireEvent(window, new Event("beforeprint"));
      expect(screen.getByText(/different rule packs/i)).toBeVisible();
      expect(screen.queryByText(/rules changed/i)).toBeNull();
      elapsed = 1000;
      fireEvent(window, new Event("beforeprint"));
      expect(screen.queryByText(/different rule packs/i)).toBeNull();
      await expectStateHeading(support);
      expect(calls).toHaveBeenCalledTimes(3);
    });

    it.each([support, denial])(
      "counts a delayed evaluation only once in the 30-minute limit for %s",
      async (kind) => {
        const delay = 6366;
        await start(reply(kind, baseTime + delay), "en", () => {
          at(baseTime + delay);
          elapsed = delay;
        });
        await expectStateHeading(kind);
        for (const ms of [1_800_000 - delay, 1_799_999]) {
          at(baseTime + ms);
          elapsed = ms;
          fireEvent(window, new Event("beforeprint"));
          await expectStateHeading(kind);
        }
        at(baseTime + 1_800_000);
        elapsed = 1_800_000;
        fireEvent(window, new Event("beforeprint"));
        await closed();
      },
    );

    it.each([support, denial])(
      "keeps the transport allowance on an absolute source limit for %s",
      async (kind) => {
        const delay = 6366;
        const through = Date.parse("2027-01-30T01:17:51.000Z");
        const sent = through - 20_000;
        at(sent);
        installVerdictResume();
        await start(reply(kind, sent + delay), "en", () => {
          at(sent + delay);
          elapsed = delay;
        });
        await expectStateHeading(kind);
        at(through - delay - 1);
        elapsed = 20_000 - delay - 1;
        fireEvent(window, new Event("beforeprint"));
        await expectStateHeading(kind);
        at(through - delay);
        elapsed = 20_000 - delay;
        fireEvent(window, new Event("beforeprint"));
        await closed();
      },
    );
    it.each([
      [support, 120],
      [denial, 120],
      [support, 20_000],
      [denial, 20_000],
    ] as const)(
      "withdraws on the first frame after a blocked timer for %s at %i ms",
      async (kind, lifetime) => {
        const queue = new Map<number, FrameRequestCallback>();
        let token = 0;
        vi.spyOn(window, "requestAnimationFrame").mockImplementation((fn) => {
          queue.set(++token, fn);
          return token;
        });
        vi.spyOn(window, "cancelAnimationFrame").mockImplementation((id) => {
          queue.delete(id);
        });
        function frame(time: number) {
          at(baseTime + time);
          elapsed = time;
          act(() => {
            const ready = [...queue.values()];
            queue.clear();
            for (const fn of ready) fn(time);
          });
        }
        const response = reply(kind);
        response.sources[0].legal_period_to = new Date(
          baseTime + lifetime,
        ).toISOString();
        await start(response);
        await expectStateHeading(kind);
        frame(lifetime - 1);
        expect(document.querySelector(".oracle-outcome")).toBeVisible();
        frame(lifetime + 53);
        expect(document.querySelector(".oracle-outcome")).toBeNull();
        await closed();
      },
    );
    it.each(["freeze", "pageshow", "pagehide"] as const)(
      "discards a suspended in-flight result at %s",
      async (event) => {
        let release!: (v: Response) => void;
        global.fetch = vi.fn<typeof fetch>(
          () =>
            new Promise<Response>((resolve) => {
              release = resolve;
            }),
        );
        render(<OracleShell />);
        await confirmReview();
        await waitFor(() => expect(global.fetch).toHaveBeenCalledOnce());
        if (event === "freeze") fireEvent(document, new Event(event));
        else
          fireEvent(
            window,
            new PageTransitionEvent(event, { persisted: true }),
          );
        await act(async () => release(Response.json(reply(support))));
        await closed();
      },
    );
    it("rechecks the original Bali day even if evaluation starts after midnight", async () => {
      const midnight = Date.parse("2026-12-30T16:00:00.000Z");
      at(midnight - 30);
      installVerdictResume();
      await start(reply(denial, midnight + 10), "en", () => {
        elapsed = 40;
        at(midnight + 10);
      });
      await closed();
    });
    it.each(["en", "id"] as const)(
      "keeps the active guide link in place when a public result expires (%s)",
      async (language) => {
        await start(reply(support), language);
        expect(document.querySelector(".oracle-outcome")).toBeVisible();
        const link = document.querySelector<HTMLAnchorElement>(
          '.oracle-guide a[href="/services/tax"]',
        )!;
        const root = document.documentElement;
        const previous = root.scrollTop;
        const blurred = vi.fn();
        try {
          link.focus();
          expect(link).toHaveFocus();
          link.addEventListener("blur", blurred);
          root.scrollTop = 800;
          elapsed = 1_800_000;
          at(baseTime + elapsed);
          fireEvent(document, new Event("visibilitychange"));
          await closed(language);
          expect(link).toHaveFocus();
          expect(blurred).not.toHaveBeenCalled();
          expect(root.scrollTop).toBe(800);
        } finally {
          link.removeEventListener("blur", blurred);
          root.scrollTop = previous;
        }
      },
    );

    it("blocks consent activation at an expired assessment boundary", async () => {
      vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_WHATSAPP_NUMBER", "6284000030000");
      await start(reply(denial));
      const consent = screen.getByRole("checkbox", {
        name: /minimal Visa Oracle receipt/,
      });
      elapsed = 1_800_000;
      fireEvent.click(consent);
      await closed();
      expect(screen.queryByRole("link", { name: /Open WhatsApp/ })).toBeNull();
      expect(emitVisaOracleTelemetry).not.toHaveBeenCalledWith(
        expect.objectContaining({ event: "visa_oracle_v2_consent_granted" }),
      );
    });
    it("keeps a second lease intact if an obsolete timer runs", async () => {
      const timers = vi.spyOn(window, "setTimeout");
      await start(reply(support));
      const timer = timers.mock.calls.find(([, d]) => d === 1_800_000)?.[0];
      if (typeof timer !== "function") throw Error("missing lifetime timer");
      fireEvent.click(
        screen.getByRole("button", {
          name: translate("en", "verdict.edit_answers"),
        }),
      );
      at(baseTime + 15_000);
      elapsed = 15_000;
      vi.mocked(global.fetch).mockImplementationOnce(async () =>
        Response.json(reply(denial, baseTime + 15_000)),
      );
      await confirmReview(1);
      await expectStateHeading(denial);
      elapsed = 1_800_000;
      await act(async () => timer());
      await expectStateHeading(denial);
      expect(global.fetch).toHaveBeenCalledTimes(2);
    });
    it.each(["earlier", "current", "unknown"] as const)(
      "retires only the unsafe assessment, preserving answer undo (%s)",
      async (which) => {
        const first = reply(support);
        const next = reply(support);
        if (which === "unknown") next.decision.rule_pack!.sequence = 41;
        else
          (which === "earlier" ? first : next).sources[0].legal_period_to =
            new Date(baseTime + 1000).toISOString();
        await start(first);
        fireEvent.click(
          await screen.findByRole("button", { name: "Edit stay" }),
        );
        fireEvent.change(await screen.findByRole("textbox", { name: /./ }), {
          target: { value: "45" },
        });
        fireEvent.click(screen.getByRole("button", { name: /^continue$/i }));
        fireEvent.click(
          await screen.findByRole("checkbox", { name: /none of these apply/i }),
        );
        fireEvent.click(
          screen.getByRole("button", { name: /see my options/i }),
        );
        const calls = vi.mocked(global.fetch);
        calls.mockImplementationOnce(async () => Response.json(next));
        await confirmReview(1);
        if (which !== "unknown") await expectStateHeading(support);
        else {
          await act(async () => {});
          expect(screen.getByText(/verify how long/)).toBeVisible();
        }
        elapsed = 1_000;
        if (which === "earlier") {
          const region = screen.getByRole("region", { name: "Your visit" });
          expect(fireEvent.copy(region)).toBe(false);
          expect(region).toBeVisible();
          expect(fireEvent.copy(region)).toBe(true);
        } else {
          fireEvent(window, new Event("beforeprint"));
          await closed("en", 2);
        }
        fireEvent.click(
          screen.getByRole("button", { name: "Undo stay change" }),
        );
        expect(document.querySelector(".oracle-outcome")).toBeNull();
        await confirmReview(2);
        await expectStateHeading(support);
        const [before, revised, restored] = capturedRequests(calls);
        expect(restored.body.facts).toEqual(before.body.facts);
        expect(restored.body.facts).not.toEqual(revised.body.facts);
        expect(new Set([before.key, revised.key, restored.key]).size).toBe(3);
      },
    );

    it.each(["2026-08-02T15:59:59.999Z", "2026-08-02T16:00:00.000Z"])(
      "withholds the historical split-clock fixture (%s)",
      async (instant) => {
        at(Date.parse("2026-08-03T04:00:00Z"));
        installVerdictResume(
          ANSWERS.map(
            ([key, value]) =>
              [key, key === "birth_date" ? "2008-08-03" : value] as const,
          ),
        );
        const { makeVisaOracleResponse: historical } =
          await import("../_lib/visa-oracle-test-fixture");
        const response = historical();
        response.decision.effective_at = instant;
        for (const source of response.sources) {
          source.legal_period_from = "2026-08-01T00:00:00Z";
          source.applicability.effective_at = instant;
        }
        await start(response);
        await closed();
        expect(
          screen.queryByRole("checkbox", {
            name: /minimal Visa Oracle receipt/,
          }),
        ).toBeNull();
      },
    );
    for (const first of ["wall", "tick"]) {
      it.each([support, denial])(
        "withdraws after a second clock switch starting with " +
          first +
          " (%s)",
        async (state) => {
          await start(reply(state));
          function observe(a: number, b: number) {
            const [wall, tick] = first === "wall" ? [a, b] : [b, a];
            at(baseTime + wall);
            elapsed = tick;
            fireEvent(window, new Event("focus"));
          }
          observe(900_000, 0);
          observe(900_000, 899_000);
          expect(document.querySelector(".oracle-outcome")).toBeVisible();
          observe(900_999, 899_000);
          expect(document.querySelector(".oracle-outcome")).toBeVisible();
          observe(901_000, 899_000);
          await closed();
          expect(global.fetch).toHaveBeenCalledOnce();
        },
      );
      it(
        "charges two clock switches before a retry starting with " + first,
        () => {
          const attempt = markAttempt(new Date(baseTime));
          function left(a: number, b: number) {
            const [wall, tick] = first === "wall" ? [a, b] : [b, a];
            at(baseTime + wall);
            elapsed = tick;
            return attempt.left();
          }
          expect(left(900_000, 0)).toBe(900_000);
          expect(left(900_000, 899_000)).toBe(1000);
          expect(left(900_999, 899_000)).toBe(1);
          expect(left(901_000, 899_000)).toBe(0);
          expect(left(900_000, 899_000)).toBe(0);
        },
      );
    }
    it.each([support, denial])(
      "keeps a short remaining lifetime when the two clocks stop in turn (%s)",
      async (state) => {
        await start(reply(state));
        at(baseTime + 1_799_500);
        fireEvent(window, new Event("focus"));
        expect(document.querySelector(".oracle-outcome")).toBeVisible();
        elapsed = 499;
        fireEvent(document, new Event("visibilitychange"));
        expect(document.querySelector(".oracle-outcome")).toBeVisible();
        elapsed = 500;
        fireEvent(window, new Event("beforeprint"));
        await closed();
      },
    );
    it.each([support, denial])(
      "keeps the monotonic high-water mark if the wall clock resumes (%s)",
      async (state) => {
        await start(reply(state));
        elapsed = 1_799_500;
        fireEvent(window, new Event("focus"));
        expect(document.querySelector(".oracle-outcome")).toBeVisible();
        at(baseTime + 499);
        fireEvent(document, new Event("visibilitychange"));
        expect(document.querySelector(".oracle-outcome")).toBeVisible();
        at(baseTime + 500);
        fireEvent(window, new Event("beforeprint"));
        await closed();
      },
    );

    for (const language of ["en", "id"] as const) {
      it.each([denial, support])(
        "consumes the original attempt time even when the clock is slow, %s in " +
          language,
        async (state) => {
          const until = Date.parse("2027-01-30T01:17:51Z");
          at(until - 43);
          installVerdictResume();
          await start(reply(state, until - 18), language, () => {
            elapsed = 18;
            at(until - 25);
          });
          await closed(language);
          expect(sendReferralMetric).not.toHaveBeenCalled();
        },
      );
      it(
        "withholds an unfamiliar public pack and renews only on confirmation in " +
          language,
        async () => {
          const response = reply(denial);
          response.decision.rule_pack!.sequence = 41;
          await start(response, language);
          await closed(language);
          expect(
            screen.getByText(/verify how long|dapat dipastikan/),
          ).toBeVisible();
          expect(
            screen.queryByText(/connection failed|kesalahan jaringan/i),
          ).toBeNull();
          const calls = vi.mocked(global.fetch);
          calls.mockImplementationOnce(async () =>
            Response.json(reply(support)),
          );
          await confirmReview(1, language);
          await screen.findByText(
            language === "en" ? "Visit Visa C1" : "Visa Kunjungan C1",
          );
          const [first, second] = capturedRequests(calls);
          expect(first.body.facts).toEqual(second.body.facts);
          expect(second.key).not.toBe(first.key);
        },
      );
      it(
        "removes a denial at its exclusive deadline even before printing in " +
          language,
        async () => {
          await start(reply(denial), language);
          expect(document.querySelector(".oracle-outcome")).not.toBeNull();
          at(baseTime + 1_800_000);
          act(() => {
            window.dispatchEvent(new Event("beforeprint"));
            expect(document.querySelector(".oracle-outcome")).toBeNull();
          });
          await closed(language);
        },
      );
    }

    it.each(["pageshow", "focus", "visibilitychange"])(
      "rejects wall clock rollback on %s",
      async (event) => {
        await start(reply(support));
        await expectStateHeading(support);
        at(baseTime + 53);
        fireEvent(window, new Event("focus"));
        at(baseTime + 52);
        fireEvent(
          event === "visibilitychange" ? document : window,
          new Event(event),
        );
        await closed();
        at(baseTime + 54);
        fireEvent(window, new Event("focus"));
        await closed();
      },
    );
    it("never revives a result after the high-water mark of either clock", async () => {
      await start(reply(denial));
      elapsed = 18;
      fireEvent(window, new Event("focus"));
      expect(document.querySelector(".oracle-outcome")).not.toBeNull();
      elapsed = 17;
      fireEvent(window, new Event("focus"));
      await closed();
    });
    it("checks freshness during locale changes without resubmitting", async () => {
      await start(reply(denial));
      const button = screen.getByRole("button", {
        name: translate("en", "language.option.id.aria"),
      });
      elapsed = 1_800_001;
      fireEvent.click(button);
      await closed("id");
    });
    it.each(["copy", "contextmenu", "dragstart", "click"])(
      "withdraws the expired result during %s capture",
      async (kind) => {
        await start(reply(support));
        await expectStateHeading(support);
        const region = screen.getByRole("region", { name: "Your visit" });
        const event = () =>
          new Event(kind, { bubbles: true, cancelable: true });
        elapsed = 1_799_999;
        act(() => {
          expect(region.dispatchEvent(event())).toBe(true);
          expect(region.isConnected).toBe(true);
        });
        elapsed++;
        act(() => {
          expect(region.dispatchEvent(event())).toBe(false);
          expect(document.querySelector(".oracle-outcome")).toBeNull();
        });
        await closed();
      },
    );
    it.each(["print", "share", "copy"] as const)(
      "blocks a stale %s action before its handler",
      async (which) => {
        const print = vi
          .spyOn(window, "print")
          .mockImplementation(() => undefined);
        const share = vi.fn(async () => undefined);
        const writeText = vi.fn(async () => undefined);
        const old = navigator;
        vi.stubGlobal(
          "navigator",
          Object.create(old, {
            share: { value: share },
            clipboard: { value: { writeText } },
          }),
        );
        try {
          await start(reply(support));
          const button = screen.getByRole("button", {
            name: translate("en", ("outcome." + which + "_cta") as I18nKey),
          });
          elapsed = 1_800_000;
          await act(async () => {
            fireEvent.click(button);
          });
          expect(print).not.toHaveBeenCalled();
          expect(share).not.toHaveBeenCalled();
          expect(writeText).not.toHaveBeenCalled();
          await closed();
        } finally {
          vi.unstubAllGlobals();
        }
      },
    );
    it("does not suppress a valid print", async () => {
      const print = vi
        .spyOn(window, "print")
        .mockImplementation(() => undefined);
      await start(reply(support));
      fireEvent.click(
        screen.getByRole("button", {
          name: translate("en", "outcome.print_cta"),
        }),
      );
      expect(print).toHaveBeenCalledOnce();
      expect(global.fetch).toHaveBeenCalledOnce();
    });
    it("consumes transport retries inside one evaluation lease", async () => {
      const response = reply(support);
      let attempt = 0;
      global.fetch = vi.fn<typeof fetch>(async () => {
        if (++attempt === 1) {
          elapsed = 1_799_999;
          throw new TypeError("disconnected");
        }
        elapsed = 1_800_000;
        return Response.json(response);
      });
      render(<OracleShell />);
      await confirmReview();
      await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(2));
      await waitFor(() =>
        expect(
          document.querySelector(".oracle-outcome, .oracle-question"),
        ).not.toBeNull(),
      );
      await closed("en", 2);
      const [x, y] = capturedRequests(vi.mocked(global.fetch));
      expect(x).toEqual(y);
    });
    it("closes instead of replaying at the exact transport boundary", async () => {
      global.fetch = vi.fn<typeof fetch>(async () => {
        elapsed = 1_800_000;
        throw new TypeError("disconnected at the boundary");
      });
      render(<OracleShell />);
      await confirmReview();
      await waitFor(() => expect(global.fetch).toHaveBeenCalledOnce());
      await screen.findByRole("heading", {
        name: translate("en", "confirmation.title"),
      });
      await closed();
    });
    it("accepts a source-free disclosed boundary only while fresh", async () => {
      const response = reply(denial);
      response.decision.no_path_reasons = [
        {
          code: "DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH",
          rule_ids: [],
          source_refs: [],
        },
      ];
      await start(response);
      expect(document.querySelector(".oracle-outcome")).not.toBeNull();
      at(baseTime + 1_800_000);
      fireEvent(window, new Event("pageshow"));
      await closed();
    });
    it("withdraws a denied path at a short evidence term", async () => {
      const response = reply(denial);
      response.sources[0].legal_period_to = new Date(
        baseTime + 400,
      ).toISOString();
      await start(response);
      at(baseTime + 399);
      fireEvent(window, new Event("focus"));
      expect(document.querySelector(".oracle-outcome")).not.toBeNull();
      at(baseTime + 400);
      fireEvent(window, new Event("focus"));
      await closed();
    });
    it("withholds an uncertain time after a persisted page return", async () => {
      await start(reply(support));
      fireEvent(
        window,
        new PageTransitionEvent("pageshow", { persisted: true }),
      );
      await closed();
    });
    it("checks an expiry between delivery and commit", async () => {
      const original = outcomeSheet.OutcomeSheet;
      vi.spyOn(outcomeSheet, "OutcomeSheet").mockImplementation((props) => {
        elapsed = 1_800_000;
        return <OriginalOutcome {...props} />;
      });
      const OriginalOutcome = original;
      await start(reply(denial));
      await closed();
      expect(sendReferralMetric).not.toHaveBeenCalled();
    });
  });

  describe("visit limit correction", () => {
    const business = [
      ["category", "business"],
      ["trip_scope", "single"],
      ["business_activity", "meetings"],
      ["work_indonesia_compensation", "no"],
    ] as const;
    const purpose = "OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_PURPOSES";

    function limit(
      stay: string,
      codes = [purpose],
      route: readonly (readonly [string, string])[] = business,
      entry = "SINGLE",
    ) {
      installVerdictResume([
        ["in_indonesia", "no"],
        ["holds_stay_permit", "no"],
        ["nationalities", "IT"],
        ["birth_date", "2000-11-11"],
        ...route,
        ["stay_days", stay],
        ["entry_pattern", entry],
        ["review_gate", "none"],
      ]);
      const reply = makeVisaOracleResponse("NO_SUPPORTED_PATH");
      reply.decision.no_path_reasons = codes.map((code) => ({
        ...reply.decision.no_path_reasons[0],
        code,
        rule_ids: code === purpose ? [] : ["no-path"],
      }));
      const request = vi.fn<typeof fetch>(
        async () =>
          new Response(JSON.stringify(reply), {
            headers: { "content-type": "application/json" },
          }),
      );
      global.fetch = request;
      return request;
    }

    async function correct(
      request: ReturnType<typeof limit>,
      language: "en" | "id",
    ) {
      const button =
        language === "en" ? "Check length of stay" : "Periksa lama tinggal";
      await confirmReview(0, language);
      await screen.findByText(/181 (days|hari)\./);
      fireEvent.click(screen.getByRole("button", { name: button }));
      fireEvent.change(await screen.findByDisplayValue("181"), {
        target: { value: "180" },
      });
      fireEvent.click(
        screen.getByRole("button", {
          name: translate(language, "question.continue"),
        }),
      );
      const declare = await screen.findByRole("checkbox", {
        name: translate(language, "q.review_gate.item.none"),
      });
      expect(declare).not.toBeChecked();
      expect(request).toHaveBeenCalledTimes(1);
      fireEvent.click(declare);
      fireEvent.click(
        screen.getByRole("button", {
          name: translate(language, "confirmation.cta"),
        }),
      );
      await confirmReview(1, language);
      await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
      const [first, second] = capturedRequests(request);
      expect(first.key).not.toEqual(second.key);
      const key = "intent.stay_days";
      expect(first.body.facts[key].value).toBe(181);
      expect(second.body.facts).toEqual({
        ...first.body.facts,
        [key]: { ...first.body.facts[key], value: 180 },
      });

      return button;
    }

    it.each(["en", "id"] as const)(
      "checks a long stay directly and keeps the entry answer for review in %s",
      async (language) => {
        const request = limit("181");
        render(<OracleShell initialLanguage={language} />);
        const button = await correct(request, language);
        await screen.findByText(/covers the purpose|mencakup tujuan/);
        expect(screen.queryByRole("button", { name: button })).toBeNull();
      },
    );

    it("keeps a medical activity boundary separate from the duration", async () => {
      const request = limit(
        "181",
        ["BRIDGING_ONSHORE_ONLY", "DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH"],
        [
          ["category", "other"],
          ["trip_scope", "single"],
          ["other_purpose", "medical"],
          ["other_paid_activity", "no"],
          ["family_sponsor_confirmed", "yes"],
        ],
      );
      render(<OracleShell />);
      await confirmReview();
      await screen.findByText(/181 days\./);
      expect(
        screen.queryByRole("button", { name: "Check length of stay" }),
      ).toBeNull();
      expect(request).toHaveBeenCalledTimes(1);
    });

    it.each([
      "ACTIVE_OVERSTAY_SETTLE_FIRST",
      "OVERSTAY_EXCEEDS_60_DAYS",
      "APPLICANT_IS_INDONESIAN_CITIZEN",
      "CALLING_VISA_NATIONALITY_NOT_ASSESSED",
      "NEW_COVERAGE_RESTRICTION",
    ])("does not suggest checking days alongside %s", async (code) => {
      const request = limit("181", [code]);
      render(<OracleShell />);
      await confirmReview();
      await screen.findByText(/181 days\./);
      expect(
        screen.queryByRole("button", { name: "Check length of stay" }),
      ).toBeNull();
      expect(request).toHaveBeenCalledTimes(1);
    });

    it("does not divert a paid business visit from the work check", async () => {
      const request = limit(
        "181",
        [purpose],
        [
          ["category", "business"],
          ["trip_scope", "single"],
          ["business_activity", "meetings"],
          ["work_indonesia_compensation", "yes"],
        ],
      );
      render(<OracleShell />);
      await confirmReview();
      await screen.findByText(/181 days\./);
      expect(
        screen.queryByRole("button", { name: "Check length of stay" }),
      ).toBeNull();
      expect(request).toHaveBeenCalledTimes(1);
    });

    it("does not offer a duration shortcut for a separate payer conflict", async () => {
      const request = limit(
        "181",
        [purpose],
        [
          ["category", "other"],
          ["trip_scope", "single"],
          ["other_purpose", "transit"],
          ["other_paid_activity", "yes"],
          ["sponsor_category", "NONE"],
          ["sponsor_government_collaboration", "yes"],
          ["work_payer", "no"],
          ["work_sponsor_confirmed", "yes"],
        ],
      );
      render(<OracleShell />);
      await confirmReview();
      await screen.findByText(/181 days\./);
      expect(
        screen.queryByRole("button", { name: "Check length of stay" }),
      ).toBeNull();
      expect(request).toHaveBeenCalledTimes(1);
    });

    it.each(["yes", "unsure"])(
      "keeps the general review for paid activities with payer %s",
      async (payer) => {
        const request = limit(
          "181",
          [purpose],
          [
            ["category", "other"],
            ["trip_scope", "single"],
            ["other_purpose", "transit"],
            ["other_paid_activity", "yes"],
            ["sponsor_category", "GOVERNMENT"],
            ["sponsor_government_invitation", "no"],
            ["sponsor_trade_office", "no"],
            ["work_payer", payer],
            ["work_sponsor_confirmed", "no"],
          ],
        );
        render(<OracleShell />);
        await confirmReview();
        await screen.findByText(/181 days\./);
        expect(
          screen.queryByRole("button", { name: "Check length of stay" }),
        ).toBeNull();
        expect(request).toHaveBeenCalledTimes(1);
      },
    );

    it("keeps transit on the general review even without paid activity", async () => {
      const request = limit(
        "181",
        ["BVK_NATIONALITY_ONLY"],
        [
          ["category", "other"],
          ["trip_scope", "single"],
          ["other_purpose", "transit"],
          ["other_paid_activity", "no"],
          ["family_sponsor_confirmed", "no"],
        ],
      );
      render(<OracleShell />);
      await confirmReview();
      await screen.findByText(/181 days\./);
      expect(
        screen.queryByRole("button", { name: "Check length of stay" }),
      ).toBeNull();
      expect(request).toHaveBeenCalledTimes(1);
    });

    it("keeps the shortcut off multiple-entry results", async () => {
      const request = limit(
        "181",
        ["BVK_NATIONALITY_ONLY"],
        [
          ["category", "tourism"],
          ["trip_scope", "single"],
        ],
        "MULTIPLE",
      );
      render(<OracleShell />);
      await confirmReview();
      await screen.findByText(/181 days\./);
      expect(
        screen.queryByRole("button", { name: "Check length of stay" }),
      ).toBeNull();
      expect(request).toHaveBeenCalledTimes(1);
    });

    it("shows a first visit map without comparing a denial and undoes back to review", async () => {
      const request = limit(
        "181",
        ["BVK_NATIONALITY_ONLY"],
        [
          ["category", "tourism"],
          ["trip_scope", "single"],
        ],
      );
      render(<OracleShell />);
      const original = request.getMockImplementation()!;
      request
        .mockImplementationOnce(original)
        .mockImplementationOnce(
          async () =>
            new Response(
              JSON.stringify(makeVisaOracleResponse("SUPPORTED_CANDIDATES")),
              { headers: { "content-type": "application/json" } },
            ),
        );
      await correct(request, "en");
      const map = await screen.findByRole("region", { name: "Your visit" });
      expect(map.querySelector("table")).toBeNull();
      expect(map).not.toHaveTextContent("181 days");
      fireEvent.click(screen.getByRole("button", { name: "Undo stay change" }));
      expect(
        await screen.findByRole("heading", {
          name: translate("en", "confirmation.title"),
        }),
      ).toBeVisible();
      expect(
        screen.getByText(/^181 days$/i, {
          selector: ".oracle-confirmation__value",
        }),
      ).toBeVisible();
      expect(screen.queryByRole("region", { name: "Your visit" })).toBeNull();
      expect(request).toHaveBeenCalledTimes(2);
    });

    it("undoes to the original review without a second check or a stale result", async () => {
      const request = limit("181");
      render(<OracleShell />);
      await confirmReview();
      await screen.findByText(/181 days\./);
      fireEvent.click(
        screen.getByRole("button", { name: "Check length of stay" }),
      );
      fireEvent.click(
        await screen.findByRole("button", { name: "Undo stay change" }),
      );
      expect(
        await screen.findByRole("heading", {
          name: translate("en", "confirmation.title"),
        }),
      ).toBeVisible();
      expect(
        screen.getByText(/^181 days$/i, {
          selector: ".oracle-confirmation__value",
        }),
      ).toBeVisible();
      expect(screen.queryByText(/covers visit visa stays/)).toBeNull();
      expect(request).toHaveBeenCalledTimes(1);
    });
  });

  it("attributes a committed bridge correction, later support and WhatsApp activation to the first referral", async () => {
    installVerdictResume([
      ["in_indonesia", "yes"],
      ["permit_expiry", "2099-12-31"],
      ["holds_stay_permit", "yes"],
      ["stay_permit_code", "E23"],
      ["overstay_days", "0"],
      ["wants_onshore_conversion", "yes"],
      ["application_channel", "ONSHORE_CONVERSION"],
      ["nationalities", "IT"],
      ["birth_date", "1990-01-01"],
      ["category", "other"],
      ["trip_scope", "single"],
      ["other_purpose", "permit_transition"],
      ["bridge_destination", "E23"],
      ["bridge_filing_receipt", "yes"],
      ["stay_days", "121"],
      ["review_gate", "none"],
    ]);
    const requests: string[] = [];
    global.fetch = vi.fn<typeof fetch>(async (_url, init) => {
      requests.push(new Headers(init?.headers).get("Idempotency-Key")!);
      const response = makeVisaOracleResponse(
        requests.length === 1 ? "NO_SUPPORTED_PATH" : "SUPPORTED_CANDIDATES",
      );
      if (requests.length === 1) {
        response.decision.no_path_reasons[0].code =
          "DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH";
      }
      return Response.json(response);
    });
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_WHATSAPP_NUMBER", "6284000030000");
    render(<OracleShell />);
    await confirmReview();
    await expectStateHeading("NO_SUPPORTED_PATH");
    const origin = { reason: "filing_channel", referralKey: requests[0] };
    expect(requests[0]).toBeTruthy();
    await waitFor(() =>
      expect(sendReferralMetric.mock.calls).toEqual([
        [{ event: "displayed", ...origin }],
      ]),
    );
    fireEvent.click(
      screen.getByRole("button", { name: /review.*application channel/i }),
    );
    expect(sendReferralMetric).toHaveBeenCalledTimes(1);
    fireEvent.click(
      await screen.findByRole("button", {
        name: translate("en", "q.application_channel.opt.STATUS_BRIDGING"),
      }),
    );
    expect(sendReferralMetric).toHaveBeenLastCalledWith({
      event: "channel_corrected",
      ...origin,
    });

    fireEvent.change(await screen.findByRole("combobox"), {
      target: { value: "IT" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^add country$/i }));
    fireEvent.click(screen.getByRole("button", { name: /^continue$/i }));
    fireEvent.change(
      document.querySelector<HTMLInputElement>('input[type="date"]')!,
      { target: { value: "1990-01-01" } },
    );
    fireEvent.click(screen.getByRole("button", { name: /see my options/i }));
    for (const name of [
      /volunteering or another activity/i,
      /one main purpose/i,
      /stay in Indonesia while a new stay permit/i,
      /^E23 — Working Visa$/i,
      /^yes$/i,
    ])
      fireEvent.click(await screen.findByRole("button", { name }));
    fireEvent.change(await screen.findByRole("textbox", { name: /./ }), {
      target: { value: "60" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^continue$/i }));
    fireEvent.click(
      await screen.findByRole("checkbox", { name: /none of these apply/i }),
    );
    fireEvent.click(screen.getByRole("button", { name: /see my options/i }));
    fireEvent.click(
      await screen.findByRole("button", {
        name: translate("en", "confirmation.cta"),
      }),
    );
    await expectStateHeading("SUPPORTED_CANDIDATES");
    expect(requests[1]).toBeTruthy();
    expect(requests[1]).not.toBe(requests[0]);
    await waitFor(() =>
      expect(sendReferralMetric).toHaveBeenLastCalledWith({
        event: "supported",
        ...origin,
        outcomeKey: requests[1],
      }),
    );
    fireEvent.click(
      screen.getByRole("checkbox", { name: /minimal Visa Oracle receipt/i }),
    );
    fireEvent.click(
      screen.getByRole("img", { name: /QR code for the consented WhatsApp/i }),
    );
    expect(sendReferralMetric).toHaveBeenCalledTimes(3);
    fireEvent.click(screen.getByRole("link", { name: "Open WhatsApp" }));
    expect(sendReferralMetric).toHaveBeenCalledTimes(4);
    expect(sendReferralMetric).toHaveBeenLastCalledWith({
      event: "whatsapp_opened",
      ...origin,
    });

    // A 204 can also mean that an old supported verdict was rejected.
    // A subsequent distinct result still has to reach the server for validation.
    fireEvent.click(screen.getByRole("button", { name: "Edit answers" }));
    fireEvent.click(
      await screen.findByRole("button", {
        name: translate("en", "confirmation.cta"),
      }),
    );
    await expectStateHeading("SUPPORTED_CANDIDATES");
    expect(requests).toHaveLength(3);
    expect(requests[2]).not.toBe(requests[1]);
    await waitFor(() =>
      expect(sendReferralMetric).toHaveBeenLastCalledWith({
        event: "supported",
        ...origin,
        outcomeKey: requests[2],
      }),
    );
  });

  it("keeps a previous referral out of WhatsApp after an edit resets the interview", async () => {
    const sheet = vi.spyOn(outcomeSheet, "OutcomeSheet");
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_WHATSAPP_NUMBER", "6284000030000");
    global.fetch = engineFetch("HUMAN_REVIEW_REQUIRED");
    render(<OracleShell />);
    await confirmReview();
    await expectStateHeading("HUMAN_REVIEW_REQUIRED");
    await waitFor(() => expect(sendReferralMetric).toHaveBeenCalledTimes(1));
    expect(sendReferralMetric.mock.calls[0][0].event).toBe("displayed");

    // A stale edit target resets the reducer without invoking the Restart button.
    const edit = sheet.mock.lastCall?.[0].onEditMissingInput;
    expect(edit).toBeDefined();
    act(() => edit!("wants_onshore_conversion"));
    global.fetch = engineFetch("SUPPORTED_CANDIDATES");
    await completeFreshInterview();
    await expectStateHeading("SUPPORTED_CANDIDATES");
    fireEvent.click(
      screen.getByRole("checkbox", { name: /minimal Visa Oracle receipt/i }),
    );
    fireEvent.click(screen.getByRole("link", { name: "Open WhatsApp" }));
    await waitFor(() =>
      expect(emitVisaOracleTelemetry).toHaveBeenCalledWith(
        expect.objectContaining({ event: "visa_oracle_v2_handoff_opened" }),
      ),
    );
    expect(sendReferralMetric).toHaveBeenCalledTimes(1);
  });

  it.each([
    "SUPPORTED_CANDIDATES",
    "NEEDS_INPUT",
    "HUMAN_REVIEW_REQUIRED",
    "NO_SUPPORTED_PATH",
    "TEMPORARILY_UNAVAILABLE",
  ] as const)("renders the real ENGINE state %s", async (state) => {
    global.fetch = engineFetch(state);
    render(<OracleShell />);
    await confirmReview();

    await expectStateHeading(state);
    expect(global.fetch).toHaveBeenCalledOnce();
    expect(document.querySelector(".oracle-save-notice")).toBeNull();
    if (state === "SUPPORTED_CANDIDATES") {
      expect(screen.getByText("Visit Visa C1")).toBeInTheDocument();
    } else {
      expect(screen.queryByText("Visit Visa C1")).toBeNull();
    }
    if (state !== "TEMPORARILY_UNAVAILABLE") {
      await waitFor(() =>
        expect(
          window.sessionStorage.getItem(VISA_ORACLE_RESUME_KEY),
        ).toBeNull(),
      );
    }
  });

  it("never renders candidates from CURATED/SHADOW and still submits once", async () => {
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_MODE", "SHADOW");
    global.fetch = engineFetch("SUPPORTED_CANDIDATES", "CURATED");
    render(<OracleShell />);
    await confirmReview();

    expect(
      await screen.findByRole("heading", {
        name: translate("en", "verdict.provenance_headline.SHADOW"),
      }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Visit Visa C1")).toBeNull();
    expect(global.fetch).toHaveBeenCalledOnce();
  });

  it.each([
    {
      category: "remote",
      questionId: "remote_compensation",
      factPath: "work.indonesia_source_compensation",
      internalMode: false,
      details: [
        ["sponsor_category", "NONE"],
        ["remote_clients", "foreign"],
        ["remote_compensation", "no"],
        ["work_payer", "no"],
        ["remote_employer_country", "US"],
        ["remote_foreign_employment_agreement_confirmed", "yes"],
        // Seq-28 step B: the remote path now asks the yearly income.
        ["remote_annual_income_usd", "85000"],
        ["remote_pt_pma", "no"],
      ],
    },
    {
      category: "invest",
      questionId: "investment_pt_pma",
      factPath: "investment.pt_pma_committed",
      internalMode: true,
      details: [
        ["sponsor_category", "NONE"],
        ["investment_vehicle", "pt_pma"],
        ["investment_pt_pma", "yes"],
        ["investment_capital_idr", "10000000000"],
        ["investment_paid_up_capital_idr", "10000000000"],
        ["investment_own_shareholding_idr", "10000000000"],
        ["investment_sponsoring_company_confirmed", "no"],
        ["investment_role", "SHAREHOLDER_DIRECTOR"],
        // W-VO-Q: the seq-21 route questions every INVESTMENT-purpose walk
        // now answers before the sponsor fallback.
        ["investment_establishes_company", "yes"],
        ["investment_foreign_branch", "no"],
        ["investment_ikn_subsidiary", "no"],
        ["investment_meets_threshold", "yes"],
        ["family_sponsor_confirmed", "no"],
        ["wants_onshore_conversion", "no"],
      ],
    },
  ] as const)(
    "missing-input Edit reopens the $category interview question",
    async ({ category, questionId, factPath, internalMode, details }) => {
      installVerdictResume([
        // D19 (2026-09-16): one fewer entry in ANSWERS ahead of "category"
        // (`overstay_days` is gone), so the slice boundary moves 5 -> 4.
        ...ANSWERS.slice(0, 4),
        ["category", category],
        ["trip_scope", "single"],
        ...details,
        ["stay_days", "30"],
        ["review_gate", "none"],
      ]);
      const response = makeVisaOracleResponse("NEEDS_INPUT");
      response.mode = internalMode ? "CURATED" : "ENGINE";
      response.decision.missing_facts = [factPath];
      global.fetch = vi.fn<typeof fetch>(
        async () =>
          new Response(JSON.stringify(response), {
            status: 200,
            headers: { "content-type": "application/json" },
          }),
      );
      render(<OracleShell internalMode={internalMode} />);
      await confirmReview();

      await expectStateHeading("NEEDS_INPUT");
      fireEvent.click(screen.getByRole("button", { name: /^edit$/i }));
      expect(
        await screen.findByRole("heading", {
          name: translate("en", `q.${questionId}`),
        }),
      ).toBeInTheDocument();
      expect(global.fetch).toHaveBeenCalledOnce();
    },
  );

  it.each(["en", "id"] as const)(
    "reopens only the first requested unknown after resuming in %s",
    async (language) => {
      installVerdictResume([
        ...ANSWERS.slice(0, 2),
        ["nationalities", "unsure"],
        ["birth_date", "unsure"],
        ...ANSWERS.slice(4),
      ]);
      const reply = makeVisaOracleResponse("NEEDS_INPUT");
      reply.decision.missing_facts = [
        "person.birth_date",
        "person.nationalities",
      ];
      global.fetch = vi.fn<typeof fetch>(async () => Response.json(reply));
      render(<OracleShell initialLanguage={language} />);
      await confirmReview(0, language);

      const edit = await screen.findByRole("button", {
        name: translate(language, "confirmation.edit"),
      });
      const row = edit.closest("li");
      expect(row).toHaveTextContent(translate(language, "q.nationalities"));
      expect(row).toHaveTextContent(translate(language, "why.nationalities"));
      expect(row).not.toHaveTextContent(translate(language, "q.birth_date"));
      fireEvent.click(edit);
      expect(
        await screen.findByRole("heading", {
          name: translate(language, "q.nationalities"),
        }),
      ).toBeInTheDocument();
      expect(global.fetch).toHaveBeenCalledOnce();
    },
  );

  // 2026-09-06 decisiveness wave (PR-3): the follow-up loop. Before it, a
  // NEEDS_INPUT naming a fact whose question exists but was never asked on
  // this walk rendered a row with no affordance at all — the funnel's
  // dead end. The interview now ASKS it.
  it("guilt: a NEEDS_INPUT on a modelled-but-unasked fact ADVANCES the interview instead of dead-ending", async () => {
    // Offshore tourism never reaches `wants_onshore_conversion` (the spine
    // asks it only when `in_indonesia === "yes"`), yet it is a registered
    // question mapping exactly one FactPath.
    installVerdictResume();
    const response = makeVisaOracleResponse("NEEDS_INPUT");
    response.decision.missing_facts = ["process.wants_onshore_conversion"];
    global.fetch = vi.fn<typeof fetch>(
      async () =>
        new Response(JSON.stringify(response), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
    );
    render(<OracleShell />);
    await confirmReview();

    await expectStateHeading("NEEDS_INPUT");
    // The affordance is "Answer this", NOT "Edit" — an edit would truncate
    // history back to a node that is not there and reset the interview.
    expect(screen.queryByRole("button", { name: /^edit$/i })).toBeNull();
    fireEvent.click(
      screen.getByRole("button", {
        name: translate("en", "outcome.answer_missing_input"),
      }),
    );
    // The OFFSHORE prompt: this fixture never entered Indonesia, and
    // adversarial review 2026-09-06 finding 9 forbids the present-tense
    // wording for that audience.
    expect(
      await screen.findByRole("heading", {
        name: translate("en", "q.wants_onshore_conversion.offshore"),
      }),
    ).toBeInTheDocument();
    // Innocence: the interview was appended to, not restarted — the
    // framing screen's Start button is nowhere on the page.
    expect(screen.queryByRole("button", { name: /^start$/i })).toBeNull();
  });

  // Adversarial review 2026-09-06, finding 1 (accepted, narrowed): the
  // follow-up must not bypass the tree's prerequisite ordering.
  it("guilt: a NEEDS_INPUT on a prerequisite-bearing fact keeps the handoff row instead of pushing the question", async () => {
    // A CHILD-relation family walk. `family_marriage_registered` is
    // registered, collects exactly one FactPath, and was never asked —
    // but the family branch asks it only for SPOUSE or PARENT, so
    // appending it would contradict an answer already given.
    installVerdictResume([
      ["in_indonesia", "no"],
      ["holds_stay_permit", "no"],
      // D19 (2026-09-16): offshore no longer asks `overstay_days`.
      ["nationalities", "US"],
      ["birth_date", "1990-01-01"],
      ["category", "family"],
      ["trip_scope", "single"],
      ["sponsor_category", "INDIVIDUAL"],
      ["family_relation", "CHILD"],
      ["marital_status", "SINGLE"],
      ["family_sponsor_nationalities", "ID"],
      ["family_sponsor_confirmed", "yes"],
      ["stay_days", "180"],
      ["review_gate", "none"],
    ]);
    const response = makeVisaOracleResponse("NEEDS_INPUT");
    response.decision.missing_facts = ["family.marriage_registered"];
    global.fetch = vi.fn<typeof fetch>(
      async () =>
        new Response(JSON.stringify(response), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
    );
    render(<OracleShell />);
    await confirmReview();

    await expectStateHeading("NEEDS_INPUT");
    expect(
      screen.queryByRole("button", {
        name: translate("en", "outcome.answer_missing_input"),
      }),
    ).toBeNull();
    expect(screen.queryByRole("button", { name: /^edit$/i })).toBeNull();
    expect(screen.getByText(/Bali Zero can help clarify/)).toBeInTheDocument();
  });

  it("keeps an unavailable missing question actionable through the existing handoff, without a dead Edit", async () => {
    const response = makeVisaOracleResponse("NEEDS_INPUT");
    response.decision.missing_facts = ["work.indonesia_source_compensation"];
    global.fetch = vi.fn<typeof fetch>(
      async () =>
        new Response(JSON.stringify(response), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
    );
    render(<OracleShell />);
    await confirmReview();

    await expectStateHeading("NEEDS_INPUT");
    expect(screen.queryByRole("button", { name: /^edit$/i })).toBeNull();
    expect(screen.getByText(/Bali Zero can help clarify/)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Talk to a consultant" }),
    ).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByRole("heading", { name: "Continue with Bali Zero" }),
    ).toBeVisible();
    expect(
      screen.queryByText(/work\.indonesia_source_compensation/),
    ).toBeNull();
    expect(global.fetch).toHaveBeenCalledOnce();
  });

  it("fails closed for a CURATED response in ENGINE mode, and says so honestly", async () => {
    global.fetch = engineFetch("SUPPORTED_CANDIDATES", "CURATED");
    render(<OracleShell />);
    await confirmReview();

    // The load-bearing assertion, unchanged: a CURATED decision never
    // becomes visible authority. This is what "fails closed" means and it
    // is what the internal-preview test below cites as its innocence case.
    expect(screen.queryByText("Visit Visa C1")).toBeNull();

    // What DID change: this visitor used to be told "No evaluation was
    // submitted", which is false -- the server evaluated, sealed and
    // persisted a real decision, and only declined to render it as
    // authority because public enforcement is off. That is the identical
    // situation the SHADOW-mode test directly above covers, so it now
    // shows the identical, true headline.
    expect(
      await screen.findByRole("heading", {
        name: translate("en", "verdict.provenance_headline.SHADOW"),
      }),
    ).toBeInTheDocument();

    // Guard against regressing to the accusatory copy. Asserted on the
    // literal sentence rather than on the provenance label, so a future
    // refactor that reroutes this back into the client-guard bucket fails
    // here even if it renames the label.
    expect(screen.queryByText(/No evaluation was submitted/i)).toBeNull();
    expect(
      screen.queryByRole("heading", {
        name: translate("en", "verdict.provenance_headline.CLIENT_GUARD"),
      }),
    ).toBeNull();
  });

  // The PIN-gated internal preview. Its innocence case is the test directly
  // above: without `internalMode`, the very same CURATED response must still
  // fail closed and show no candidates.
  it("internal preview renders the real decision from a CURATED response", async () => {
    global.fetch = engineFetch("SUPPORTED_CANDIDATES", "CURATED");
    render(<OracleShell internalMode />);
    await confirmReview();

    expect(await screen.findByText("Visit Visa C1")).toBeInTheDocument();
    // Never show an engine decision without saying what it is.
    expect(screen.getByText(/INTERNAL PREVIEW/)).toBeInTheDocument();
  });

  it("internal preview is decided before the frontend SHADOW branch", async () => {
    // Ordering is deliberate: a SHADOW-configured frontend would otherwise
    // swallow the decision the tester unlocked specifically to see.
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_MODE", "SHADOW");
    global.fetch = engineFetch("SUPPORTED_CANDIDATES", "CURATED");
    render(<OracleShell internalMode />);
    await confirmReview();

    expect(await screen.findByText("Visit Visa C1")).toBeInTheDocument();
  });

  it("public traffic never sees the internal preview notice", async () => {
    global.fetch = engineFetch("SUPPORTED_CANDIDATES");
    render(<OracleShell />);
    await confirmReview();

    await expectStateHeading("SUPPORTED_CANDIDATES");
    expect(screen.queryByText(/INTERNAL PREVIEW/)).toBeNull();
  });

  it("never claims no evaluation was submitted when the engine adapter rejects one review-hold citation", async () => {
    const response = makeVisaOracleResponse("HUMAN_REVIEW_REQUIRED");
    response.sources[0].canonical_url = "https://imigrasi.go.id.evil.test/x";
    response.decision.review_reasons[0].source_refs = [
      response.sources[0].source_record_id,
    ];
    global.fetch = vi.fn<typeof fetch>(
      async () =>
        new Response(JSON.stringify(response), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
    );
    render(<OracleShell />);
    await confirmReview();

    await expectStateHeading("HUMAN_REVIEW_REQUIRED");
    expect(
      screen.getByText(translate("en", "outcome.human_review_body")),
    ).toBeInTheDocument();
    expect(screen.queryByText(/no evaluation was submitted/i)).toBeNull();
    expect(screen.queryByText("Client safety hold")).toBeNull();
  });

  it("never claims no evaluation was submitted when strict parsing rejects an unrelated field", async () => {
    const response = makeVisaOracleResponse("HUMAN_REVIEW_REQUIRED");
    const raw = JSON.parse(JSON.stringify(response)) as Record<string, unknown>;
    (raw.sources as Array<Record<string, unknown>>)[0].is_primary_authority =
      null;
    global.fetch = vi.fn<typeof fetch>(
      async () =>
        new Response(JSON.stringify(raw), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
    );
    render(<OracleShell />);
    await confirmReview();

    await expectStateHeading("HUMAN_REVIEW_REQUIRED");
    expect(screen.queryByText(/no evaluation was submitted/i)).toBeNull();
    expect(screen.queryByText("Client safety hold")).toBeNull();
  });

  // D23 "OPTION B-STUDIO", end-to-end wiring: an ENGINE response whose only
  // review reason is the Studio code must reach `VerdictReveal` with
  // `isSecondHomeStudioOnly` true — proven here through the real fetch ->
  // `buildEngineOutcome` -> `OracleShell` -> `VerdictReveal` path, not a
  // component-level stub. GUILT: no "human"/"algorithm" wording anywhere.
  it("D23: a Studio-only review reason renders the Studio headline, with no human/algorithm wording anywhere", async () => {
    const response = makeVisaOracleResponse("HUMAN_REVIEW_REQUIRED");
    response.decision.review_reasons[0].code =
      "SECOND_HOME_BELOW_THRESHOLD_STUDIO";
    global.fetch = vi.fn<typeof fetch>(
      async () =>
        new Response(JSON.stringify(response), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
    );
    render(<OracleShell />);
    await confirmReview();

    expect(
      await screen.findByRole("heading", {
        name: "Below the Second Home guarantee threshold",
      }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", {
        name: translate("en", "verdict.headline.HUMAN_REVIEW_REQUIRED"),
      }),
    ).toBeNull();
    expect(
      screen.getByRole("link", { name: "Open the Second Home Studio" }),
    ).toBeInTheDocument();
    // Scoped to the verdict card + outcome body — NOT the whole page, which
    // always carries an unrelated, state-independent "Talk to a consultant"
    // WhatsApp-fallback CTA (ConsentHandoff) that has nothing to do with
    // D23's review-reason framing.
    const verdictAndOutcomeText =
      (document.querySelector(".oracle-verdict-card")?.textContent ?? "") +
      (document.querySelector(".oracle-outcome")?.textContent ?? "");
    expect(verdictAndOutcomeText.length).toBeGreaterThan(0);
    expect(verdictAndOutcomeText).not.toMatch(/\ba human\b/i);
    expect(verdictAndOutcomeText).not.toMatch(/algorithm/i);
    expect(verdictAndOutcomeText).not.toMatch(/consultant/i);
  });

  // INNOCENCE: an unrelated review reason keeps the pre-existing generic
  // human-review headline (already covered by the it.each state matrix
  // above; re-asserted here alongside the Studio-only case for contrast).
  it("D23: a non-Studio review reason keeps the generic human-review headline", async () => {
    global.fetch = engineFetch("HUMAN_REVIEW_REQUIRED");
    render(<OracleShell />);
    await confirmReview();

    expect(
      await screen.findByRole("heading", {
        name: translate("en", "verdict.headline.HUMAN_REVIEW_REQUIRED"),
      }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Open the Second Home Studio" }),
    ).toBeNull();
  });

  it("keeps automatic network retry byte-identical and renders no fabricated result", async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => {
      throw new TypeError("network down");
    });
    global.fetch = fetchMock;
    render(<OracleShell />);
    await confirmReview();

    expect(
      await screen.findByRole("heading", {
        name: translate("en", "verdict.provenance_headline.NETWORK_FAILURE"),
      }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Visit Visa C1")).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const first = fetchMock.mock.calls[0][1];
    const second = fetchMock.mock.calls[1][1];
    expect(second?.body).toBe(first?.body);
    expect(new Headers(second?.headers).get("Idempotency-Key")).toBe(
      new Headers(first?.headers).get("Idempotency-Key"),
    );
  });

  it("keeps an exhausted HTTP 429 operationally retryable", async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => engineErrorResponse(429));
    global.fetch = fetchMock;
    render(<OracleShell />);
    await confirmReview();

    expect(
      await screen.findByRole("heading", {
        name: translate("en", "verdict.provenance_headline.NETWORK_FAILURE"),
      }),
    ).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(
      screen.getByRole("button", { name: "Retry verified evaluation" }),
    ).toBeVisible();
  });

  it.each([409, 422])(
    "keeps HTTP %s non-retryable after the client guard",
    async (status) => {
      const fetchMock = vi.fn<typeof fetch>(async () =>
        engineErrorResponse(status),
      );
      global.fetch = fetchMock;
      render(<OracleShell />);
      await confirmReview();

      expect(
        await screen.findByRole("heading", {
          name: translate("en", "verdict.provenance_headline.CLIENT_GUARD"),
        }),
      ).toBeInTheDocument();
      expect(fetchMock).toHaveBeenCalledOnce();
      expect(
        screen.queryByRole("button", { name: "Retry verified evaluation" }),
      ).toBeNull();
    },
  );

  it("accepts a new save after a synchronous cleanup on the previous opt-in", async () => {
    sessionStorage.clear();
    render(<OracleShell />);
    const consent = () =>
      screen.findByRole("checkbox", { name: /save my interview/i });
    fireEvent.click(await consent());
    const get = Storage.prototype.getItem;
    let failed = false;
    const spy = vi
      .spyOn(Storage.prototype, "getItem")
      .mockImplementation(function (this: Storage, key: string) {
        if (!failed && key === VISA_ORACLE_RESUME_KEY && get.call(this, key)) {
          failed = true;
          throw new Error("Read failed");
        }
        return get.call(this, key);
      });
    fireEvent.click(await screen.findByRole("button", { name: /^start$/i }));
    await screen.findByRole("button", { name: /planning ahead/i });
    spy.mockRestore();
    expect(failed).toBe(true);
    expect(screen.getByRole("alert")).toHaveTextContent(/saving stopped/i);
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
    fireEvent.click(
      screen.getByRole("button", { name: translate("en", "back.button") }),
    );
    expect(await consent()).not.toBeChecked();
    fireEvent.click(await consent());
    fireEvent.click(await screen.findByRole("button", { name: /^start$/i }));
    await screen.findByRole("button", { name: /planning ahead/i });
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).not.toBeNull();
  });

  it.each(["clear", "expire", "keep"])(
    "checks the saved interview again during date renewal (%s)",
    async (path) => {
      vi.setSystemTime(new Date("2026-12-29T15:59:59Z"));
      installVerdictResume();
      const request = engineFetch("TEMPORARILY_UNAVAILABLE");
      global.fetch = request;
      const shell = render(<OracleShell />);
      await confirmReview();
      await expectStateHeading("TEMPORARILY_UNAVAILABLE");
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).not.toBeNull();
      shell.unmount();
      vi.setSystemTime(new Date("2026-12-29T16:00:00Z"));
      let finish!: (hash: string) => void;
      nonReversibleHash
        .mockClear()
        .mockResolvedValueOnce("e".repeat(64))
        .mockImplementationOnce(
          () =>
            new Promise<string>((resolve) => {
              finish = resolve;
            }),
        );
      render(<OracleShell />);
      await confirmReview(1);
      await waitFor(() => expect(nonReversibleHash).toHaveBeenCalledTimes(2));
      expect(request).toHaveBeenCalledOnce();
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
      if (path === "clear") {
        const clear = document.querySelector(".oracle-clear-save");
        if (!clear) throw Error("missing deletion control");
        fireEvent.click(clear);
      } else if (path === "expire") {
        const saved = JSON.parse(
          sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!,
        );
        saved.expiresAtIso = new Date(Date.now() + 100).toISOString();
        sessionStorage.setItem(VISA_ORACLE_RESUME_KEY, JSON.stringify(saved));
        vi.setSystemTime(Date.parse(saved.expiresAtIso));
      }
      await act(async () => finish("e".repeat(64)));
      await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
      for (const key of [VISA_ORACLE_IDENTITY_KEY, VISA_ORACLE_RESUME_KEY]) {
        expect(sessionStorage.getItem(key) !== null).toBe(path === "keep");
      }
      const [old, fresh] = capturedRequests(request);
      expect(fresh.body.assessment_id).not.toBe(old.body.assessment_id);
      expect(fresh.key).not.toBe(old.key);
      expect(fresh.body.collected_at).toBe("2026-12-29T16:00:00.000Z");
    },
  );

  it.each(["denied", "reconfirm"])(
    "does not reuse storage from an interrupted hash (%s)",
    async (path) => {
      let finish!: (digest: string) => void;
      nonReversibleHash.mockImplementationOnce(
        () =>
          new Promise<string>((resolve) => {
            finish = resolve;
          }),
      );
      const request = vi.fn<typeof fetch>(
        () => new Promise<Response>(() => {}),
      );
      global.fetch = request;
      render(<OracleShell />);
      await confirmReview();
      await waitFor(() => expect(nonReversibleHash).toHaveBeenCalledOnce());
      const get = Storage.prototype.getItem;
      const spy = vi
        .spyOn(Storage.prototype, "getItem")
        .mockImplementation(function (this: Storage, key: string) {
          if (path === "denied" && key === VISA_ORACLE_RESUME_KEY)
            throw new Error("Read access revoked");
          return get.call(this, key);
        });
      if (path === "reconfirm") {
        fireEvent.click(screen.getByRole("button", { name: "Your route" }));
        const change = document.querySelector(
          ".oracle-atlas-route__ledger li:last-child button",
        );
        if (!change) throw new Error("Missing declaration edit");
        fireEvent.click(change);
        const none = await screen.findByRole("checkbox", {
          name: /none of these apply/i,
        });
        if (!none.matches(":checked, [aria-checked=true]"))
          fireEvent.click(none);
        fireEvent.click(
          screen.getByRole("button", {
            name: translate("en", "confirmation.cta"),
          }),
        );
        await confirmReview();
        await waitFor(() => expect(request).toHaveBeenCalledOnce());
        expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).not.toBeNull();
      }
      const previous = sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY);
      const writes = vi.spyOn(Storage.prototype, "setItem");
      await act(async () => finish("d".repeat(64)));
      spy.mockRestore();
      expect(request).toHaveBeenCalledOnce();
      expect(writes).not.toHaveBeenCalledWith(
        VISA_ORACLE_IDENTITY_KEY,
        expect.anything(),
      );
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBe(previous);
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY) !== null).toBe(
        path === "reconfirm",
      );
    },
  );

  it.each(["clear", "expired", "removed", "unmount", "replace", "keep"])(
    "checks the saved interview again after hashing (%s)",
    async (path) => {
      let finish!: (digest: string) => void;
      nonReversibleHash.mockImplementationOnce(
        () =>
          new Promise<string>((resolve) => {
            finish = resolve;
          }),
      );
      // Observe the write before a terminal response clears both keys.
      const request = vi.fn<typeof fetch>(
        () => new Promise<Response>(() => {}),
      );
      global.fetch = request;
      const shell = render(<OracleShell />);
      await confirmReview();
      await waitFor(() => expect(nonReversibleHash).toHaveBeenCalledOnce());
      expect(request).not.toHaveBeenCalled();
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();

      if (path === "clear") {
        const clear = document.querySelector(".oracle-clear-save");
        if (!clear) throw Error("missing deletion control");
        fireEvent.click(clear);
        expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
      } else if (path === "expired") {
        // Simulate a throttled tab. The cleanup timer has not run yet.
        const saved = JSON.parse(
          sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)!,
        );
        saved.expiresAtIso = new Date(Date.parse(TEST_NOW) + 100).toISOString();
        sessionStorage.setItem(VISA_ORACLE_RESUME_KEY, JSON.stringify(saved));
        vi.setSystemTime(Date.parse(saved.expiresAtIso));
        expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).not.toBeNull();
      } else if (path === "removed") {
        sessionStorage.clear();
      } else if (path === "unmount" || path === "replace") {
        shell.unmount();
        if (path === "replace") {
          render(<OracleShell initialLanguage="id" />);
          await confirmReview(0, "id");
          await waitFor(() => expect(request).toHaveBeenCalledOnce());
          expect(
            sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY),
          ).not.toBeNull();
        }
      }

      const previous = sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY);
      const writes = vi.spyOn(Storage.prototype, "setItem");
      await act(async () => finish("d".repeat(64)));
      expect(request).toHaveBeenCalledTimes(path === "unmount" ? 0 : 1);
      const identity = sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY);
      if (path === "keep") {
        expect(identity).toContain("d".repeat(64));
      } else {
        expect(writes).not.toHaveBeenCalledWith(
          VISA_ORACLE_IDENTITY_KEY,
          expect.anything(),
        );
        expect(identity).toBe(previous);
      }
      if (path === "clear" || path === "expired" || path === "removed") {
        expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
      }
    },
  );

  it("uses the current opted-in draft until a terminal reply arrives", async () => {
    sessionStorage.clear();
    let finish!: (response: Response) => void;
    const request = vi.fn<typeof fetch>(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
    global.fetch = request;
    render(<OracleShell />);
    fireEvent.click(
      await screen.findByRole("checkbox", {
        name: /save my interview on this device for 2 hours/i,
      }),
    );
    await completeFreshInterview();
    await waitFor(() => expect(request).toHaveBeenCalledOnce());
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).not.toBeNull();
    expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).not.toBeNull();
    await act(async () => finish(Response.json(makeVisaOracleResponse())));
    await expectStateHeading("SUPPORTED_CANDIDATES");
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
    expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
  });

  it.each(["expired", "removed"])(
    "does not save over the %s interview on a late return to review",
    async (path) => {
      let finish!: (response: Response) => void;
      const request = vi.fn<typeof fetch>(
        () =>
          new Promise((resolve) => {
            finish = resolve;
          }),
      );
      global.fetch = request;
      render(<OracleShell />);
      await confirmReview();
      await waitFor(() => expect(request).toHaveBeenCalledOnce());
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).not.toBeNull();
      if (path === "removed") sessionStorage.clear();
      vi.setSystemTime(Date.parse(TEST_NOW) + VISA_ORACLE_RESUME_TTL_MS);
      const writes = vi.spyOn(Storage.prototype, "setItem");
      await act(async () => finish(Response.json(makeVisaOracleResponse())));
      expect(await screen.findByText(/your result expired/i)).toBeVisible();
      expect(writes).not.toHaveBeenCalledWith(
        VISA_ORACLE_RESUME_KEY,
        expect.anything(),
      );
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
      expect(document.querySelector(".oracle-clear-save")).toBeNull();
    },
  );

  it("keeps resume-off retry identity in memory and never writes its fact hash to sessionStorage", async () => {
    window.sessionStorage.clear();
    const identityValuesSeenByFetch: Array<string | null> = [];
    let attempt = 0;
    const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
    const fetchMock = vi.fn<typeof fetch>(async () => {
      attempt += 1;
      identityValuesSeenByFetch.push(
        window.sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY),
      );
      if (attempt === 1) throw new TypeError("network down");
      return new Response(JSON.stringify(response), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    });
    global.fetch = fetchMock;
    render(
      <StrictMode>
        <OracleShell />
      </StrictMode>,
    );

    await completeFreshInterview();
    await expectStateHeading("SUPPORTED_CANDIDATES");

    expect(fetchMock).toHaveBeenCalledTimes(2);
    const first = fetchMock.mock.calls[0][1];
    const second = fetchMock.mock.calls[1][1];
    expect(second?.body).toBe(first?.body);
    expect(new Headers(second?.headers).get("Idempotency-Key")).toBe(
      new Headers(first?.headers).get("Idempotency-Key"),
    );
    expect(identityValuesSeenByFetch).toEqual([null, null]);
    expect(window.sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
  });

  it("waits for confirmation after a pending reload and ignores its late response", async () => {
    let finish!: (response: Response) => void;
    const request = engineFetch("HUMAN_REVIEW_REQUIRED");
    request.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
    global.fetch = request;
    const first = render(<OracleShell />);
    await confirmReview();
    await waitFor(() => expect(request).toHaveBeenCalledOnce());
    first.unmount();
    const identity = sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY);
    expect(identity).not.toBeNull();
    render(<OracleShell initialLanguage="id" />);
    await act(async () => finish(Response.json(makeVisaOracleResponse())));
    expect(
      screen.getByRole("heading", {
        name: translate("id", "confirmation.title"),
      }),
    ).toBeVisible();
    expect(screen.queryByText("Visit Visa C1")).toBeNull();
    expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBe(identity);
    fireEvent.click(
      screen.getByRole("button", { name: translate("id", "back.button") }),
    );
    fireEvent.click(
      screen.getByRole("checkbox", {
        name: translate("id", "q.review_gate.item.health_flag"),
      }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: translate("id", "confirmation.cta") }),
    );
    expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
    await confirmReview(1, "id");
    await screen.findByRole("heading", {
      name: translate("id", "verdict.headline.HUMAN_REVIEW_REQUIRED"),
    });
    expect(request).toHaveBeenCalledTimes(2);
    const [before, after] = capturedRequests(request);
    expect(before.body.facts["immigration.violation_history"]).toEqual({
      status: "KNOWN",
      value: [],
    });
    expect(after.body.facts).toEqual({
      ...before.body.facts,
      "immigration.violation_history": {
        status: "UNKNOWN",
        reason: "UNVERIFIED",
      },
    });
    expect(after.body.disclosed_review_flags).toEqual(["HEALTH_CONCERN"]);
    expect(after.body.assessment_id).not.toBe(before.body.assessment_id);
    expect(after.key).not.toBe(before.key);
  });

  it("cancels a confirmed request when unmounted during telemetry preparation", async () => {
    let finish!: (value: string) => void;
    nonReversibleHash
      .mockResolvedValueOnce("e".repeat(64))
      .mockImplementationOnce(
        () =>
          new Promise<string>((resolve) => {
            finish = resolve;
          }),
      );
    global.fetch = engineFetch();
    const first = render(<OracleShell />);
    await confirmReview();
    await waitFor(() => expect(nonReversibleHash).toHaveBeenCalledTimes(2));
    first.unmount();
    await act(async () => finish("i".repeat(64)));
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it("confirms an edited supplemental answer once, preserving uncertainty and language", async () => {
    const missing = makeVisaOracleResponse("NEEDS_INPUT");
    missing.decision.missing_facts = ["process.wants_onshore_conversion"];
    const request = engineFetch("SUPPORTED_CANDIDATES");
    request.mockImplementationOnce(async () => Response.json(missing));
    global.fetch = request;
    render(<OracleShell />);
    expect(nonReversibleHash).not.toHaveBeenCalled();
    expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
    await confirmReview();
    await expectStateHeading("NEEDS_INPUT");
    fireEvent.click(
      screen.getByRole("button", {
        name: translate("en", "outcome.answer_missing_input"),
      }),
    );
    fireEvent.click(
      screen.getByRole("button", {
        name: translate("en", "notsure.trigger"),
      }),
    );
    const assumption = document.querySelector(
      ".oracle-confirmation__assumption",
    );
    expect(assumption).toBeVisible();
    expect(request).toHaveBeenCalledOnce();
    fireEvent.click(assumption!.querySelector("button")!);
    fireEvent.click(
      screen.getByRole("button", { name: translate("en", "q.boolean.yes") }),
    );
    fireEvent.click(
      screen.getByRole("button", {
        name: translate("en", "language.option.id.aria"),
      }),
    );
    const row = () =>
      screen
        .getByText(translate("id", "q.wants_onshore_conversion.offshore"), {
          selector: ".oracle-confirmation__label",
        })
        .closest(".oracle-confirmation__row");
    expect(row()).toHaveTextContent(translate("id", "q.boolean.yes"));
    expect(
      document.querySelector(".oracle-confirmation__assumption"),
    ).toBeNull();
    await confirmReview(1, "id");
    const edit = await screen.findByRole("button", {
      name: translate("id", "verdict.edit_answers"),
    });
    await act(async () => {
      fireEvent.click(edit);
    });
    expect(row()).toHaveTextContent(translate("id", "q.boolean.yes"));
    expect(request).toHaveBeenCalledTimes(2);
    const [original, revised] = capturedRequests(request);
    expect(revised.key).toBeTruthy();
    expect(revised.key).not.toBe(original.key);
    expect(revised.body.assessment_id).not.toBe(original.body.assessment_id);
    expect(revised.body.facts).toEqual({
      ...original.body.facts,
      "process.wants_onshore_conversion": { status: "KNOWN", value: true },
    });
  });

  it("preserves the reviewed supplement when the positive assessment expires", async () => {
    const missing = makeVisaOracleResponse("NEEDS_INPUT");
    missing.decision.missing_facts = ["process.wants_onshore_conversion"];
    const request = engineFetch("SUPPORTED_CANDIDATES");
    request.mockImplementationOnce(async () => Response.json(missing));
    global.fetch = request;
    render(<OracleShell />);
    expect(nonReversibleHash).not.toHaveBeenCalled();
    expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
    await confirmReview();
    await expectStateHeading("NEEDS_INPUT");
    fireEvent.click(
      screen.getByRole("button", {
        name: translate("en", "outcome.answer_missing_input"),
      }),
    );
    fireEvent.click(
      screen.getByRole("button", {
        name: translate("en", "notsure.trigger"),
      }),
    );
    const assumption = document.querySelector(
      ".oracle-confirmation__assumption",
    );
    expect(assumption).toBeVisible();
    expect(request).toHaveBeenCalledOnce();
    fireEvent.click(assumption!.querySelector("button")!);
    fireEvent.click(
      screen.getByRole("button", { name: translate("en", "q.boolean.yes") }),
    );
    fireEvent.click(
      screen.getByRole("button", {
        name: translate("en", "language.option.id.aria"),
      }),
    );
    const row = () =>
      screen
        .getByText(translate("id", "q.wants_onshore_conversion.offshore"), {
          selector: ".oracle-confirmation__label",
        })
        .closest(".oracle-confirmation__row");
    expect(row()).toHaveTextContent(translate("id", "q.boolean.yes"));
    expect(
      document.querySelector(".oracle-confirmation__assumption"),
    ).toBeNull();
    await confirmReview(1, "id");
    await screen.findByRole("button", {
      name: translate("id", "verdict.edit_answers"),
    });
    vi.setSystemTime(new Date(Date.parse(TEST_NOW) + 1800000));
    fireEvent(document, new Event("visibilitychange"));
    expect(
      await screen.findByText(/Hasil Anda sudah kedaluwarsa/),
    ).toBeVisible();
    expect(row()).toHaveTextContent(translate("id", "q.boolean.yes"));
    expect(request).toHaveBeenCalledTimes(2);
    const [original, revised] = capturedRequests(request);
    expect(revised.key).toBeTruthy();
    expect(revised.key).not.toBe(original.key);
    expect(revised.body.assessment_id).not.toBe(original.body.assessment_id);
    expect(revised.body.facts).toEqual({
      ...original.body.facts,
      "process.wants_onshore_conversion": { status: "KNOWN", value: true },
    });
  });

  it("replays a byte-identical resume-on evaluation only after confirmation on remount", async () => {
    const fetchMock = engineFetch("TEMPORARILY_UNAVAILABLE");
    global.fetch = fetchMock;
    const firstMount = render(<OracleShell />);
    await confirmReview();
    await expectStateHeading("TEMPORARILY_UNAVAILABLE");
    expect(
      window.sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY),
    ).not.toBeNull();

    firstMount.unmount();
    render(<OracleShell />);
    await confirmReview(1);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    await expectStateHeading("TEMPORARILY_UNAVAILABLE");

    const first = fetchMock.mock.calls[0][1];
    const reload = fetchMock.mock.calls[1][1];
    expect(reload?.body).toBe(first?.body);
    expect(new Headers(reload?.headers).get("Idempotency-Key")).toBe(
      new Headers(first?.headers).get("Idempotency-Key"),
    );
  });

  function needsQuestion(
    code: ReturnType<
      typeof makeVisaOracleResponse
    >["decision"]["missing_facts"][number],
  ) {
    const reply = makeVisaOracleResponse("NEEDS_INPUT");
    reply.decision.missing_facts = [code];
    return async () => Response.json(reply);
  }

  function doubleTap(button: HTMLElement) {
    act(() => {
      button.click();
      button.click();
    });
  }

  const command = (name: string) => screen.getByRole("button", { name });
  const backButton = () => command(translate("en", "back.button"));
  const seeOptions = () => command(translate("en", "confirmation.cta"));

  it("waits at review on a double tap and accepts only one confirmation", async () => {
    const request = engineFetch();
    global.fetch = request;
    render(<OracleShell />);
    await screen.findByRole("heading", {
      name: translate("en", "confirmation.title"),
    });
    fireEvent.click(backButton());
    const none = await screen.findByRole("checkbox", {
      name: /none of these apply/i,
    });
    if (!none.matches(":checked, [aria-checked=true]")) fireEvent.click(none);
    doubleTap(seeOptions());
    expect(
      screen.getByRole("heading", {
        name: translate("en", "confirmation.title"),
      }),
    ).toBeVisible();
    expect(request).not.toHaveBeenCalled();
    doubleTap(seeOptions());
    await expectStateHeading("SUPPORTED_CANDIDATES");
    expect(request).toHaveBeenCalledOnce();
  });

  it("does not replace the first accepted click's clock one millisecond before midnight", async () => {
    const before = "2026-12-29T15:59:59.998Z";
    vi.spyOn(performance, "now").mockReturnValue(0);
    vi.setSystemTime(new Date(before));
    installVerdictResume();
    const request = engineFetch("HUMAN_REVIEW_REQUIRED");
    global.fetch = request;
    render(<OracleShell />);
    await screen.findByRole("heading", {
      name: translate("en", "confirmation.title"),
    });
    const button = seeOptions();
    act(() => {
      button.click();
      vi.setSystemTime(new Date("2026-12-29T15:59:59.999Z"));
      button.click();
    });
    await waitFor(() => expect(request).toHaveBeenCalledOnce());
    expect(capturedRequests(request)[0].body.collected_at).toBe(before);
  });

  it("does not dispatch either click across Bali midnight", async () => {
    const before = "2026-12-29T15:59:59.999Z";
    vi.spyOn(performance, "now").mockReturnValue(0);
    vi.setSystemTime(new Date(before));
    installVerdictResume();
    const request = engineFetch("HUMAN_REVIEW_REQUIRED");
    global.fetch = request;
    render(<OracleShell />);
    await screen.findByRole("heading", {
      name: translate("en", "confirmation.title"),
    });
    const button = seeOptions();
    act(() => {
      button.click();
      vi.setSystemTime(new Date("2026-12-29T16:00:00.000Z"));
      button.click();
    });
    await act(async () => {});
    await screen.findByRole("heading", {
      name: translate("en", "confirmation.title"),
    });
    expect(request).not.toHaveBeenCalled();
    expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
  });

  it("cancels a delayed view transition on Back", async () => {
    const descriptor = Object.getOwnPropertyDescriptor(
      document,
      "startViewTransition",
    );
    let finish: (() => void) | undefined;
    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      value: (callback: () => void) => {
        finish = callback;
      },
    });
    try {
      global.fetch = engineFetch();
      render(<OracleShell />);
      await confirmReview();
      expect(finish).toBeTypeOf("function");
      fireEvent.click(backButton());
      await act(async () => {
        finish?.();
      });
      expect(
        screen.getByRole("heading", { name: translate("en", "q.review_gate") }),
      ).toBeVisible();
      expect(global.fetch).not.toHaveBeenCalled();
    } finally {
      if (descriptor)
        Object.defineProperty(document, "startViewTransition", descriptor);
      else Reflect.deleteProperty(document, "startViewTransition");
    }
  });

  it.each(["q.boolean.yes", "notsure.trigger"] as const)(
    "removes the supplemental %s answer after a double tap and two Back steps",
    async (key) => {
      const request = engineFetch();
      request.mockImplementationOnce(
        needsQuestion("process.wants_onshore_conversion"),
      );
      global.fetch = request;
      render(<OracleShell />);
      await confirmReview();
      await expectStateHeading("NEEDS_INPUT");
      fireEvent.click(command(translate("en", "outcome.answer_missing_input")));
      doubleTap(
        await screen.findByRole("button", { name: translate("en", key) }),
      );
      const label = translate("en", "q.wants_onshore_conversion.offshore");
      if (key === "notsure.trigger")
        expect(
          document.querySelector(".oracle-confirmation__assumption"),
        ).toBeVisible();
      else
        expect(
          screen.getByText(label, { selector: ".oracle-confirmation__label" }),
        ).toBeVisible();
      fireEvent.click(backButton());
      expect(screen.getByRole("heading", { name: label })).toBeVisible();
      fireEvent.click(backButton());
      expect(screen.queryByText(label)).toBeNull();
      expect(
        document.querySelector(".oracle-confirmation__assumption"),
      ).toBeNull();
      await confirmReview(1);
      await expectStateHeading("SUPPORTED_CANDIDATES");
      expect(request).toHaveBeenCalledTimes(2);
      const [original, final] = capturedRequests(request);
      expect(final.body.facts).toEqual(original.body.facts);
    },
  );

  it("ignores a saved supplemental question and answer when restoring a verdict", async () => {
    const base = verdictSnapshot();
    const draft = {
      ...base,
      history: [
        ...base.history,
        { kind: "question", questionId: "wants_onshore_conversion" },
        { kind: "confirmation" },
        { kind: "verdict" },
      ],
      facts: { ...base.facts, wants_onshore_conversion: "yes" },
    };
    expect(saveInterviewResume(draft, { now: new Date() })).toBe(true);
    const request = engineFetch();
    global.fetch = request;
    render(<OracleShell />);
    await screen.findByRole("heading", {
      name: translate("en", "confirmation.title"),
    });
    expect(
      screen.queryByText(
        translate("en", "q.wants_onshore_conversion.offshore"),
      ),
    ).toBeNull();
    await confirmReview();
    await expectStateHeading("SUPPORTED_CANDIDATES");
    expect(
      capturedRequests(request)[0].body.facts[
        "process.wants_onshore_conversion"
      ].status,
    ).toBe("UNKNOWN");
  });

  it.each(["review", "expiry", "undo"])(
    "retains two trusted supplements on %s",
    async (returnVia) => {
      const request = engineFetch();
      request
        .mockImplementationOnce(needsQuestion("study.level"))
        .mockImplementationOnce(needsQuestion("study.admission_confirmed"));
      global.fetch = request;
      render(<OracleShell />);
      for (const [prior, key] of [
        [0, "q.study_level.opt.RESEARCH"],
        [1, "q.boolean.yes"],
      ] as const) {
        await confirmReview(prior);
        await expectStateHeading("NEEDS_INPUT");
        fireEvent.click(
          command(translate("en", "outcome.answer_missing_input")),
        );
        fireEvent.click(
          await screen.findByRole("button", { name: translate("en", key) }),
        );
      }
      await confirmReview(2);
      await expectStateHeading("SUPPORTED_CANDIDATES");
      if (returnVia === "undo") {
        fireEvent.click(screen.getByRole("button", { name: "Edit stay" }));
        fireEvent.click(
          screen.getByRole("button", { name: "Undo stay change" }),
        );
      } else if (returnVia === "expiry") {
        vi.setSystemTime(new Date(Date.parse(TEST_NOW) + 1800000));
        fireEvent(window, new Event("focus"));
      } else {
        fireEvent.click(command(translate("en", "verdict.edit_answers")));
      }
      await screen.findByRole("heading", {
        name: translate("en", "confirmation.title"),
      });
      for (const key of [
        "q.study_level",
        "q.study_admission_confirmed",
      ] as const)
        expect(
          screen.getByText(translate("en", key), {
            selector: ".oracle-confirmation__label",
          }),
        ).toBeVisible();
      expect(request).toHaveBeenCalledTimes(3);
    },
  );

  it("rechecks the Bali day at confirmation after a birthday during review", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      vi.setSystemTime(new Date("2026-12-29T15:59:59Z"));
      installVerdictResume([
        ...ANSWERS.slice(0, 3),
        ["birth_date", "2008-12-30"],
        ["guardian_consent", "yes"],
        ...ANSWERS.slice(4),
      ]);
      global.fetch = engineFetch("HUMAN_REVIEW_REQUIRED");
      render(<OracleShell />);
      await screen.findByRole("heading", {
        name: translate("en", "confirmation.title"),
      });
      vi.setSystemTime(new Date("2026-12-29T16:00:00Z"));
      await confirmReview();
      expect(
        screen.getByRole("heading", {
          name: translate("en", "q.category"),
        }),
      ).toBeVisible();
      expect(global.fetch).not.toHaveBeenCalled();
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it.each(["retry", "remount"] as const)(
    "requires a new confirmation and identity on %s across Bali midnight",
    async (operation) => {
      vi.useFakeTimers({ toFake: ["Date"] });
      try {
        vi.setSystemTime(new Date("2026-12-29T15:59:59Z"));
        installVerdictResume();
        const request = engineFetch("TEMPORARILY_UNAVAILABLE");
        global.fetch = request;
        const first = render(<OracleShell />);
        await confirmReview();
        await expectStateHeading("TEMPORARILY_UNAVAILABLE");
        vi.setSystemTime(new Date("2026-12-29T16:00:00Z"));
        if (operation === "retry") {
          fireEvent.click(
            screen.getByRole("button", { name: "Retry verified evaluation" }),
          );
        } else {
          first.unmount();
          render(<OracleShell />);
        }
        expect(
          screen.getByRole("heading", {
            name: translate("en", "confirmation.title"),
          }),
        ).toBeVisible();
        await confirmReview(1);
        await expectStateHeading("TEMPORARILY_UNAVAILABLE");
        const [before, after] = capturedRequests(request);
        expect(after.body.facts).toEqual(before.body.facts);
        expect(after.body.collected_at).toBe(new Date().toISOString());
        expect(after.body.assessment_id).not.toBe(before.body.assessment_id);
        expect(after.key).not.toBe(before.key);
      } finally {
        vi.useRealTimers();
      }
    },
  );

  it("rotates assessment and idempotency identity on explicit TEMP retry", async () => {
    const fetchMock = engineFetch("TEMPORARILY_UNAVAILABLE");
    global.fetch = fetchMock;
    render(<OracleShell />);
    await confirmReview();
    await expectStateHeading("TEMPORARILY_UNAVAILABLE");

    fireEvent.click(
      screen.getByRole("button", { name: "Retry verified evaluation" }),
    );
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    const [first, second] = capturedRequests(fetchMock);
    expect(second.key).toBeTruthy();
    expect(second.key).not.toBe(first.key);
    expect(second.body.assessment_id).toBeTruthy();
    expect(second.body.assessment_id).not.toBe(first.body.assessment_id);
  });

  it.each([false, true])(
    "clears a retryable resume and its notice on restart (evicted: %s)",
    async (evicted) => {
      global.fetch = engineFetch("TEMPORARILY_UNAVAILABLE");
      render(<OracleShell />);
      await confirmReview();
      await expectStateHeading("TEMPORARILY_UNAVAILABLE");
      expect(
        window.sessionStorage.getItem(VISA_ORACLE_RESUME_KEY),
      ).not.toBeNull();
      expect(
        window.sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY),
      ).not.toBeNull();

      if (evicted) {
        sessionStorage.removeItem(VISA_ORACLE_RESUME_KEY);
        fireEvent.focus(window);
        expect(document.querySelector(".oracle-save-notice")).toHaveTextContent(
          /saving stopped/i,
        );
      }
      fireEvent.click(screen.getByRole("button", { name: /start over/i }));
      expect(document.querySelector(".oracle-save-notice")).toBeNull();
      expect(window.sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
      expect(
        window.sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY),
      ).toBeNull();
      expect(
        await screen.findByRole("button", { name: /^start$/i }),
      ).toBeInTheDocument();
    },
  );

  it("survives StrictMode effect replacement with one final authority and no spinner", async () => {
    const fetchMock = engineFetch();
    global.fetch = fetchMock;
    render(
      <StrictMode>
        <OracleShell />
      </StrictMode>,
    );
    await confirmReview();

    await expectStateHeading("SUPPORTED_CANDIDATES");
    expect(fetchMock).toHaveBeenCalledOnce();
    expect(
      screen.queryByText("Checking the verified Visa Oracle engine…"),
    ).toBeNull();
  });

  it("starts a fresh evaluation after leaving and revisiting the same verdict", async () => {
    const fetchMock = engineFetch();
    global.fetch = fetchMock;
    render(<OracleShell />);
    await confirmReview();
    await expectStateHeading("SUPPORTED_CANDIDATES");

    fireEvent.click(screen.getByRole("button", { name: "Edit answers" }));
    fireEvent.click(
      await screen.findByRole("button", {
        name: translate("en", "confirmation.cta"),
      }),
    );

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    await expectStateHeading("SUPPORTED_CANDIDATES");
    const [first, second] = capturedRequests(fetchMock);
    expect(second.key).toBeTruthy();
    expect(second.key).not.toBe(first.key);
    expect(second.body.assessment_id).toBeTruthy();
    expect(second.body.assessment_id).not.toBe(first.body.assessment_id);
  });

  it.each([false, true])(
    "reconfirms the original minor's sponsor after undo, also after changing the stay (%s)",
    async (change) => {
      installVerdictResume([
        ...ANSWERS.slice(0, 2),
        ["nationalities", "IT"],
        ["birth_date", "2012-01-01"],
        ["guardian_consent", "yes"],
        ["category", "tourism"],
        ["trip_scope", "single"],
        ["stay_days", "21"],
        ["entry_pattern", "SINGLE"],
        ["review_gate", "none"],
      ]);
      const missing = makeVisaOracleResponse("NEEDS_INPUT");
      missing.decision.missing_facts = ["family.sponsor_confirmed"];
      const request = engineFetch();
      request.mockImplementationOnce(async () => Response.json(missing));
      global.fetch = request;
      render(<OracleShell />);
      await confirmReview();
      await expectStateHeading("NEEDS_INPUT");
      fireEvent.click(
        screen.getByRole("button", {
          name: translate("en", "outcome.answer_missing_input"),
        }),
      );
      fireEvent.click(
        await screen.findByRole("button", {
          name: translate("en", "q.boolean.yes"),
        }),
      );
      await confirmReview(1);
      await expectStateHeading("SUPPORTED_CANDIDATES");
      const before = capturedRequests(request)[1];
      expect(before.body.facts["family.sponsor_confirmed"]).toMatchObject({
        status: "KNOWN",
        value: true,
      });
      fireEvent.click(screen.getByRole("button", { name: "Edit stay" }));
      if (change) {
        fireEvent.change(await screen.findByRole("textbox", { name: /./ }), {
          target: { value: "45" },
        });
        fireEvent.click(screen.getByRole("button", { name: /^continue$/i }));
        fireEvent.click(
          await screen.findByRole("checkbox", { name: /none of these apply/i }),
        );
        fireEvent.click(
          screen.getByRole("button", { name: /see my options/i }),
        );
        await confirmReview(2);
        await expectStateHeading("SUPPORTED_CANDIDATES");
        expect(
          capturedRequests(request)[2].body.facts["family.sponsor_confirmed"]
            .status,
        ).toBe("UNKNOWN");
      }
      fireEvent.click(
        await screen.findByRole("button", { name: "Undo stay change" }),
      );
      const count = change ? 3 : 2;
      await confirmReview(count);
      await expectStateHeading("SUPPORTED_CANDIDATES");
      expect(request).toHaveBeenCalledTimes(count + 1);
      const restored = capturedRequests(request)[count];
      expect(restored.body.facts).toEqual(before.body.facts);
      expect(restored.key).not.toBe(before.key);
    },
  );

  it.each([0, -1, -60_001])(
    "can recover from Undo on a revised result with a clock change of %i ms",
    async (offset) => {
      const request = engineFetch();
      global.fetch = request;
      render(<OracleShell />);
      await confirmReview();
      await expectStateHeading("SUPPORTED_CANDIDATES");
      fireEvent.click(screen.getByRole("button", { name: "Edit stay" }));
      fireEvent.change(await screen.findByRole("textbox", { name: /./ }), {
        target: { value: "45" },
      });
      fireEvent.click(screen.getByRole("button", { name: /^continue$/i }));
      fireEvent.click(
        await screen.findByRole("checkbox", { name: /none of these apply/i }),
      );
      fireEvent.click(screen.getByRole("button", { name: /see my options/i }));
      await confirmReview(1);
      await expectStateHeading("SUPPORTED_CANDIDATES");
      const undo = screen.getByRole("button", { name: "Undo stay change" });
      vi.setSystemTime(new Date(Date.parse(TEST_NOW) + offset));
      fireEvent.click(undo);
      expect(
        await screen.findByRole("heading", {
          name: translate("en", "confirmation.title"),
        }),
      ).toBeInTheDocument();
      expect(screen.queryByRole("region", { name: "Your visit" })).toBeNull();
      expect(
        screen.queryByText(/Checking the verified Visa Oracle engine/),
      ).toBeNull();
      expect(
        screen.queryByText(/couldn.t restore your previous stay/) !== null,
      ).toBe(offset < 0);
      expect(global.fetch).toHaveBeenCalledTimes(2);
      vi.setSystemTime(new Date(TEST_NOW));
      await confirmReview(2);
      await expectStateHeading("SUPPORTED_CANDIDATES");
      expect(capturedRequests(request)[2].body.facts).toEqual(
        capturedRequests(request)[offset < 0 ? 1 : 0].body.facts,
      );
    },
  );

  it("keeps a stay edit usable when Undo is refused before a new result", async () => {
    global.fetch = engineFetch();
    render(<OracleShell />);
    await confirmReview();
    await expectStateHeading("SUPPORTED_CANDIDATES");
    fireEvent.click(screen.getByRole("button", { name: "Edit stay" }));
    const field = await screen.findByRole("textbox", { name: /./ });
    fireEvent.change(field, { target: { value: "45" } });
    vi.setSystemTime(new Date(Date.parse(TEST_NOW) - 1));
    fireEvent.click(screen.getByRole("button", { name: "Undo stay change" }));
    expect(
      screen.getByText(/couldn.t restore your previous stay/),
    ).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: /./ })).toHaveValue("45");
    fireEvent.click(screen.getByRole("button", { name: /^continue$/i }));
    expect(
      await screen.findByRole("button", { name: /^one entry$/i }),
    ).toBeVisible();
    expect(global.fetch).toHaveBeenCalledTimes(1);
  });

  it("drops the old visit and requests confirmation after the tab sleeps", async () => {
    global.fetch = engineFetch();
    render(<OracleShell />);
    await confirmReview();
    await expectStateHeading("SUPPORTED_CANDIDATES");
    expect(screen.getByText("Visit Visa C1")).toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: "Your visit" }),
    ).toBeInTheDocument();
    vi.setSystemTime(new Date(Date.parse(TEST_NOW) + 1800000));
    fireEvent(document, new Event("visibilitychange"));
    expect(
      await screen.findByRole("heading", {
        name: translate("en", "confirmation.title"),
      }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Visit Visa C1")).toBeNull();
    expect(screen.queryByRole("region", { name: "Your visit" })).toBeNull();
    expect(global.fetch).toHaveBeenCalledTimes(1);
  });

  it("never displays a positive answer from an expired visit, even on first paint", async () => {
    vi.setSystemTime(new Date(Date.parse(TEST_NOW) + 1800000));
    installVerdictResume();
    global.fetch = engineFetch();
    render(<OracleShell />);
    await confirmReview();
    expect(await screen.findByText(/your result expired/i)).toBeVisible();
    expect(
      screen.getByRole("heading", {
        name: translate("en", "confirmation.title"),
      }),
    ).toBeVisible();
    expect(screen.queryByText("Visit Visa C1")).toBeNull();
    expect(screen.queryByRole("region", { name: "Your visit" })).toBeNull();
    expect(global.fetch).toHaveBeenCalledTimes(1);
  });

  it.each(["pageshow", "focus"])(
    "closes a public result on %s and renews only on explicit confirmation",
    async (event) => {
      const request = engineFetch();
      global.fetch = request;
      render(<OracleShell />);
      await confirmReview();
      await expectStateHeading("SUPPORTED_CANDIDATES");
      vi.setSystemTime(new Date(Date.parse(TEST_NOW) + 1800001));
      fireEvent(window, new Event(event));
      expect(await screen.findByText(/your result expired/i)).toBeVisible();
      expect(request).toHaveBeenCalledTimes(1);
      expect(sessionStorage.getItem(VISA_ORACLE_IDENTITY_KEY)).toBeNull();
      request.mockImplementationOnce(engineFetch("HUMAN_REVIEW_REQUIRED"));
      fireEvent.click(
        screen.getByRole("button", {
          name: translate("en", "confirmation.cta"),
        }),
      );
      await expectStateHeading("HUMAN_REVIEW_REQUIRED");
      expect(screen.queryByText(/your result expired/i)).toBeNull();
      expect(request).toHaveBeenCalledTimes(2);
      const [first, second] = request.mock.calls.map(([, init]) => ({
        key: new Headers(init?.headers).get("Idempotency-Key"),
        body: JSON.parse(String(init?.body)),
      }));
      expect(second.key).toBeTruthy();
      expect(second.key).not.toBe(first.key);
      expect(second.body.assessment_id).not.toBe(first.body.assessment_id);
      expect(second.body.facts).toEqual(first.body.facts);
    },
  );
  it("checks an Indonesian result on its scheduled callback", async () => {
    vi.spyOn(performance, "now").mockReturnValue(0);
    const timers = vi.spyOn(window, "setTimeout");
    global.fetch = engineFetch();
    render(<OracleShell initialLanguage="id" />);
    await confirmReview(0, "id");
    await screen.findByRole("heading", {
      name: translate("id", "verdict.headline.SUPPORTED_CANDIDATES"),
    });
    // The heading can commit before React installs the passive effect.
    await waitFor(() =>
      expect(timers).toHaveBeenCalledWith(expect.any(Function), 1800000),
    );
    const timer = timers.mock.calls.find(([, d]) => d === 1800000)?.[0];
    if (typeof timer !== "function") throw Error("no activation timer");
    vi.setSystemTime(new Date(Date.parse(TEST_NOW) + 1800000));
    act(() => {
      timer();
    });
    expect(
      await screen.findByText(/Hasil Anda sudah kedaluwarsa/),
    ).toBeVisible();
    expect(global.fetch).toHaveBeenCalledTimes(1);
  });
  it("leaves a non-positive result in place after 30 minutes", async () => {
    global.fetch = engineFetch("HUMAN_REVIEW_REQUIRED");
    render(<OracleShell />);
    await confirmReview();
    await expectStateHeading("HUMAN_REVIEW_REQUIRED");
    vi.setSystemTime(new Date(Date.parse(TEST_NOW) + 1800000));
    fireEvent(document, new Event("visibilitychange"));
    await expectStateHeading("HUMAN_REVIEW_REQUIRED");
    expect(global.fetch).toHaveBeenCalledTimes(1);
  });
  it("keeps an internal curated preview distinct from public expiry", async () => {
    vi.setSystemTime(new Date(Date.parse(TEST_NOW) + 1800000));
    global.fetch = engineFetch("SUPPORTED_CANDIDATES", "CURATED");
    render(<OracleShell internalMode />);
    await confirmReview();
    expect(await screen.findByText("Visit Visa C1")).toBeInTheDocument();
    fireEvent(window, new Event("pageshow"));
    expect(screen.queryByText(/your result expired/i)).toBeNull();
  });

  it("uses only a hash of the random assessment UUID for telemetry", async () => {
    global.fetch = engineFetch();
    render(<OracleShell />);
    await confirmReview();
    await expectStateHeading("SUPPORTED_CANDIDATES");

    const engineEvent = emitVisaOracleTelemetry.mock.calls.find(
      ([event]) => event.event === "visa_oracle_v2_engine_result",
    )?.[0];
    expect(engineEvent?.correlationHash).toBe("i".repeat(64));
    expect(engineEvent?.correlationHash).not.toBe("e".repeat(64));
    expect(nonReversibleHash).toHaveBeenCalledWith(
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    );
  });
});

describe("OracleShell persistent consultant contact", () => {
  const originalFetch = global.fetch;
  const consultant = "Talk to a consultant";

  function resumeBeforeVerdict(
    answers: readonly (readonly [string, string])[],
  ): void {
    let state = flowReducer(initialFlowState(), { type: "ADVANCE" });
    for (const [questionId, value] of answers) {
      state = flowReducer(state, { type: "ANSWER", questionId, value });
    }
    expect(
      saveInterviewResume(createInterviewSnapshot(state, new Date())),
    ).toBe(true);
  }

  function whatsappMessage(): string {
    const link = screen.getByRole("link", { name: "Open WhatsApp" });
    return new URL(link.getAttribute("href")!).searchParams.get("text")!;
  }

  beforeEach(() => {
    // Successful fixtures were evaluated at TEST_NOW. Keep actual timers.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(TEST_NOW));
    window.sessionStorage.clear();
    window.localStorage.clear();
    emitVisaOracleTelemetry.mockReset();
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_MODE", "ENGINE");
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_WHATSAPP_NUMBER", "6284000030000");
    global.fetch = engineFetch();
  });

  afterEach(() => {
    vi.useRealTimers();
    global.fetch = originalFetch;
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it.each([
    ["2026-12-28T15:59:59.999Z", true],
    ["2026-12-28T16:00:00.000Z", false],
  ] as const)(
    "uses the decision's effective Bali day for guardian consent at %s",
    async (instant, minor) => {
      vi.useFakeTimers({ toFake: ["Date"] });
      try {
        vi.spyOn(performance, "now").mockReturnValue(0);
        vi.setSystemTime(new Date(instant));
        const answers: [string, string][] = ANSWERS.map(([key, value]) => [
          key,
          key === "birth_date" ? "2008-12-29" : value,
        ]);
        if (minor) answers.splice(4, 0, ["guardian_consent", "yes"]);
        installVerdictResume(answers);
        const response = makeVisaOracleResponse(
          "SUPPORTED_CANDIDATES",
          instant,
        );
        global.fetch = vi.fn<typeof fetch>(async () => Response.json(response));
        render(<OracleShell />);
        await confirmReview();
        await expectStateHeading("SUPPORTED_CANDIDATES");
        expect(
          screen.getByRole("button", { name: consultant }),
        ).toHaveAttribute("aria-expanded", "true");
        const consent = screen.getByRole("checkbox", {
          name: /minimal Visa Oracle receipt/,
        });
        if (minor) {
          expect(consent).toBeDisabled();
          expect(
            screen.getByRole("checkbox", { name: /parent or legal guardian/ }),
          ).not.toBeChecked();
        } else {
          expect(consent).toBeEnabled();
          expect(
            screen.queryByRole("checkbox", {
              name: /parent or legal guardian/,
            }),
          ).toBeNull();
        }
      } finally {
        vi.useRealTimers();
      }
    },
  );

  it.each(["en", "id"] as const)(
    "restores the first screen position on Back even if the guide still has focus in %s",
    async (language) => {
      const root = document.documentElement;
      const previous = root.scrollTop;
      try {
        const { container } = render(
          <OracleShell initialLanguage={language} />,
        );
        const start = () =>
          screen.getByRole("button", {
            name: translate(language, "framing.cta"),
          });
        await waitFor(() => expect(start()).toBeInTheDocument());
        fireEvent.click(start());
        const back = screen.getByRole("button", {
          name: translate(language, "back.button"),
        });
        const link = container.querySelector<HTMLAnchorElement>(
          '.oracle-guide a[href="/services/tax"]',
        )!;
        link.focus();
        expect(link).toHaveFocus();
        root.scrollTop = 800;
        // A button activation need not transfer keyboard focus.
        fireEvent.click(back);
        expect(start()).toBeInTheDocument();
        expect(root.scrollTop).toBe(0);
      } finally {
        root.scrollTop = previous;
      }
    },
  );

  it.each([
    "lost",
    "top clipped",
    "no paint",
    "back",
    "visible",
    "keydown",
    "wheel",
    "pointerdown",
    "touchstart",
    "blur",
    "pagehide",
    "persisted",
    "unmount",
    "complete",
    "new intent",
  ] as const)(
    "reconciles delayed browser restoration once and respects %s",
    async (scenario) => {
      vi.spyOn(document, "readyState", "get").mockReturnValue(
        scenario === "complete" ? "complete" : "interactive",
      );
      resumeBeforeVerdict([]);
      const container = document.body.appendChild(
        document.createElement("div"),
      );
      const shell = (
        <StrictMode>
          <OracleShell />
        </StrictMode>
      );
      const referral = () =>
        container.querySelector<HTMLAnchorElement>(
          '.oracle-guide a[href="/services/tax"]',
        )!;
      container.innerHTML = renderToString(shell);
      referral().focus();
      const mounted = render(shell, { container, hydrate: true });
      await act(async () => {});
      const link = referral();
      expect(link).toHaveFocus();
      const scroll = vi.fn();
      link.scrollIntoView = scroll;
      const focus = vi.spyOn(link, "focus");
      vi.spyOn(link, "getBoundingClientRect").mockReturnValue(
        new DOMRect(
          10,
          scenario === "visible"
            ? 50
            : scenario === "top clipped"
              ? -8
              : window.innerHeight + 50,
          100,
          24,
        ),
      );
      if (scenario === "blur") {
        link.blur();
        link.focus();
        focus.mockClear();
      }
      if (
        ["wheel", "keydown", "pointerdown", "touchstart", "pagehide"].includes(
          scenario,
        )
      ) {
        window.dispatchEvent(new Event(scenario));
      }
      // In an offscreen WebKit view the next paint may be suspended.
      if (scenario === "no paint") {
        vi.spyOn(window, "requestAnimationFrame").mockImplementation(() => 1);
      }
      const settle = async () => {
        await new Promise<void>((done) => window.setTimeout(done, 0));
        if (scenario !== "no paint") {
          await new Promise<void>((done) =>
            requestAnimationFrame(() => done()),
          );
        }
      };
      window.dispatchEvent(
        new PageTransitionEvent("pageshow", {
          persisted: scenario === "persisted",
        }),
      );
      if (scenario === "new intent") window.dispatchEvent(new Event("wheel"));
      if (scenario === "unmount") mounted.unmount();
      if (scenario === "back") {
        fireEvent.click(
          screen.getByRole("button", {
            name: translate("en", "back.button"),
          }),
        );
        expect(screen.getAllByRole("radio")).toHaveLength(3);
        expect(link).not.toHaveFocus();
      }
      await settle();
      expect(scroll).toHaveBeenCalledTimes(
        ["lost", "top clipped", "no paint"].includes(scenario) ? 1 : 0,
      );
      expect(focus).not.toHaveBeenCalled();
      scroll.mockClear();
      window.dispatchEvent(new PageTransitionEvent("pageshow"));
      await settle();
      expect(scroll).not.toHaveBeenCalled();
      expect(global.fetch).not.toHaveBeenCalled();
    },
  );

  for (const language of ["en", "id"] as const) {
    it.each(["new", "question", "review", "expired"] as const)(
      `keeps focus on the guide referral in ${language} on %s`,
      async (kind) => {
        if (kind === "question") resumeBeforeVerdict([]);
        if (kind === "review" || kind === "expired") installVerdictResume();
        if (kind === "expired")
          vi.setSystemTime(Date.now() + VISA_ORACLE_RESUME_TTL_MS);
        const box = document.body.appendChild(document.createElement("div"));
        const shell = (
          <StrictMode>
            <OracleShell initialLanguage={language} />
          </StrictMode>
        );
        box.innerHTML = renderToString(shell);
        const referral = () =>
          box.querySelector<HTMLAnchorElement>(
            '.oracle-guide a[href="/services/tax"]',
          )!;
        referral().focus();
        expect(referral()).toHaveFocus();
        const root = document.documentElement;
        const previous = root.scrollTop;
        try {
          root.scrollTop = 800;
          render(shell, { container: box, hydrate: true });
          await act(async () => {});
          expect(box.querySelector(".oracle-loading")).toBeNull();
          if (kind === "review") {
            expect(
              screen.getByRole("heading", {
                name: translate(language, "confirmation.title"),
              }),
            ).toBeVisible();
          } else if (kind === "question") {
            expect(
              screen.getByRole("button", {
                name: translate(language, "back.button"),
              }),
            ).toBeVisible();
          } else {
            expect(screen.getAllByRole("radio")).toHaveLength(3);
            if (kind === "expired")
              expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
          }
          expect(referral()).toHaveFocus();
          expect(root.scrollTop).toBe(800);
          expect(global.fetch).not.toHaveBeenCalled();
        } finally {
          root.scrollTop = previous;
        }
      },
    );

    it.each(["new", "question", "review"] as const)(
      `respects the recovery handoff and resumed headings in ${language} on %s`,
      async (kind) => {
        if (kind === "question") resumeBeforeVerdict([]);
        if (kind === "review") installVerdictResume();
        const box = document.body.appendChild(document.createElement("div"));
        const shell = <OracleShell initialLanguage={language} />;
        box.innerHTML = renderToString(shell);
        box
          .querySelector<HTMLAnchorElement>(".oracle-opening-actions a")!
          .focus();
        render(shell, { container: box, hydrate: true });
        await act(async () => {});
        expect(
          box.querySelector(kind === "new" ? "main" : 'main h1[tabindex="-1"]'),
        ).toHaveFocus();
        expect(global.fetch).not.toHaveBeenCalled();
      },
    );
  }

  it.each(["en", "id"] as const)(
    "offers the first question and recovery before scripts load in %s",
    (language) => {
      const box = document.createElement("div");
      box.innerHTML = renderToString(
        <OracleShell initialLanguage={language} />,
      );
      const opening = box.querySelector(".oracle-loading")!;
      const other = language === "en" ? "id" : "en";
      expect(opening.querySelector("h2")?.textContent).toBe(
        translate(language, "q.in_indonesia"),
      );
      expect(opening.textContent).toContain(
        translate(language, "why.in_indonesia"),
      );
      expect(opening.querySelector("[role=status]")?.textContent).toContain(
        language === "en" ? "saved session" : "sesi tersimpan",
      );
      const links = Array.from(opening.querySelectorAll("a"));
      expect(links.map((a) => [a.textContent, a.getAttribute("href")])).toEqual(
        [
          [
            language === "en" ? "Reload interview" : "Muat ulang wawancara",
            language === "en" ? "/visa-oracle" : "/visa-oracle?lang=id",
          ],
          [
            other === "id" ? "Bahasa Indonesia" : "English",
            other === "id" ? "/visa-oracle?lang=id" : "/visa-oracle",
          ],
        ],
      );
      expect(links[1].lang).toBe(other);
      expect(
        box.querySelector("form, input, button, select, textarea"),
      ).toBeNull();
      expect(global.fetch).not.toHaveBeenCalled();
    },
  );

  it("withholds consultant consent until browser session hydration completes", () => {
    const container = document.createElement("div");
    container.innerHTML = renderToString(<OracleShell />);
    expect(container.querySelector('[role="status"]')?.textContent).toContain(
      "Loading the interview. We’ll check for a saved session in this tab.",
    );
    expect(container.querySelector("#oracle-consultant-toggle")).toBeNull();
    expect(container.querySelector("#oracle-consultant-panel")).toBeNull();
    expect(container.querySelector('input[type="checkbox"]')).toBeNull();
    expect(container.querySelectorAll("#oracle-handoff-title")).toHaveLength(0);
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it("shows verdict consent immediately while allowing the user to close and reopen contact", async () => {
    installVerdictResume();
    render(<OracleShell />);
    await confirmReview();
    await expectStateHeading("SUPPORTED_CANDIDATES");
    const toggle = screen.getByRole("button", { name: consultant });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("region", { name: consultant })).toBeVisible();
    expect(
      screen.getByRole("checkbox", { name: /minimal Visa Oracle receipt/ }),
    ).not.toBeChecked();
    expect(screen.queryByRole("link", { name: "Open WhatsApp" })).toBeNull();
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(global.fetch).toHaveBeenCalledOnce();
  });

  it.each(["framing", "question", "confirmation"] as const)(
    "offers generic contact during %s without advancing or evaluating",
    async (stage) => {
      if (stage !== "framing")
        resumeBeforeVerdict(
          // D19 (2026-09-16): slice boundary moves 7 -> 6 (one fewer entry
          // ahead of "stay_days" now that `overstay_days` is gone).
          stage === "question" ? ANSWERS.slice(0, 6) : ANSWERS,
        );
      render(<OracleShell />);
      const heading = await screen.findByRole("heading", {
        name: translate(
          "en",
          stage === "framing"
            ? "framing.title"
            : stage === "question"
              ? "q.stay_days"
              : "confirmation.title",
        ),
      });
      if (stage === "question")
        fireEvent.change(screen.getByRole("textbox", { name: /./ }), {
          target: { value: "31" },
        });

      const toggle = screen.getByRole("button", { name: consultant });
      expect(toggle).toHaveAttribute("aria-expanded", "false");
      expect(toggle.closest(".oracle-no-print")).not.toBeNull();
      fireEvent.click(toggle);
      expect(screen.getByRole("region", { name: consultant })).toBeVisible();
      fireEvent.click(
        screen.getByRole("checkbox", {
          name: /I consent to open WhatsApp to speak/,
        }),
      );
      const message = whatsappMessage();
      expect(message).toContain("speak with a consultant");
      expect(message).not.toMatch(
        /Result state|Assessment reference|1990-01-01|nationalities|stay_days/,
      );
      expect(document.querySelectorAll("#oracle-handoff-title")).toHaveLength(
        1,
      );
      fireEvent.click(toggle);

      expect(heading).toBeVisible();
      if (stage === "question")
        expect(screen.getByRole("textbox", { name: /./ })).toHaveValue("31");
      expect(global.fetch).not.toHaveBeenCalled();
    },
  );

  it("requires new consent only when an actual verdict replaces generic contact, and clears result context after Edit", async () => {
    installVerdictResume();
    let resolveEvaluation!: (response: Response) => void;
    global.fetch = vi.fn<typeof fetch>(
      () =>
        new Promise<Response>((resolve) => {
          resolveEvaluation = resolve;
        }),
    );
    render(<OracleShell />);
    await confirmReview();
    await screen.findByText("Checking the verified Visa Oracle engine…");
    await waitFor(() => expect(global.fetch).toHaveBeenCalledOnce());
    fireEvent.click(screen.getByRole("button", { name: consultant }));
    fireEvent.click(
      screen.getByRole("checkbox", {
        name: /I consent to open WhatsApp to speak/,
      }),
    );
    expect(whatsappMessage()).not.toMatch(/Result state|Assessment reference/);

    await act(async () => {
      resolveEvaluation(
        new Response(JSON.stringify(makeVisaOracleResponse()), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      );
    });
    await expectStateHeading("SUPPORTED_CANDIDATES");
    const resultConsent = screen.getByRole("checkbox", {
      name: /minimal Visa Oracle receipt/,
    });
    expect(resultConsent).not.toBeChecked();
    expect(screen.queryByRole("link", { name: "Open WhatsApp" })).toBeNull();
    fireEvent.click(resultConsent);
    expect(whatsappMessage()).toContain("Result state: SUPPORTED_CANDIDATES");
    expect(whatsappMessage()).toContain("Assessment reference:");
    expect(whatsappMessage()).not.toMatch(/1990-01-01|nationalities|stay_days/);
    fireEvent.click(
      screen.getByText("Choose answers to share with my advisor"),
    );
    expect(
      screen.getByRole("checkbox", { name: /Which nationalities appear/ }),
    ).not.toBeChecked();
    expect(document.querySelectorAll("#oracle-handoff-title")).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Edit answers" }));
    await screen.findByRole("heading", {
      name: translate("en", "confirmation.title"),
    });
    const interviewToggle = screen.getByRole("button", { name: consultant });
    expect(interviewToggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(interviewToggle);
    const genericConsent = screen.getByRole("checkbox", {
      name: /I consent to open WhatsApp to speak/,
    });
    expect(genericConsent).not.toBeChecked();
    expect(screen.queryByRole("link", { name: "Open WhatsApp" })).toBeNull();
    fireEvent.click(genericConsent);
    expect(
      screen.queryByText("Choose answers to share with my advisor"),
    ).toBeNull();
    expect(whatsappMessage()).not.toMatch(/Result state|Assessment reference/);
    expect(global.fetch).toHaveBeenCalledOnce();
  });

  it.each(["en", "id"] as const)(
    "honours %s language and hydrated guardian authority before offering a known minor consent",
    async (language) => {
      const birthDate = `${new Date().getUTCFullYear() - 10}-01-01`;
      // D19 (2026-09-16): slice boundary moves 4 -> 3 (one fewer entry
      // ahead of "nationalities" now that `overstay_days` is gone).
      resumeBeforeVerdict([...ANSWERS.slice(0, 3), ["birth_date", birthDate]]);
      render(<OracleShell />);
      await screen.findByRole("button", { name: consultant });
      if (language === "id") {
        fireEvent.click(
          screen.getByRole("button", {
            name: translate("en", "language.option.id.aria"),
          }),
        );
      }
      fireEvent.click(
        await screen.findByRole("button", {
          name: language === "en" ? consultant : "Bicara dengan konsultan",
        }),
      );
      const consent = screen.getByRole("checkbox", {
        name:
          language === "en"
            ? /I consent to open WhatsApp to speak/
            : /Saya setuju membuka WhatsApp untuk berbicara/,
      });
      expect(consent).toBeDisabled();
      fireEvent.click(
        screen.getByRole("checkbox", {
          name:
            language === "en"
              ? /parent or legal guardian/
              : /orang tua atau wali sah/,
        }),
      );
      expect(consent).toBeEnabled();
      fireEvent.click(consent);
      const link = screen.getByRole("link", {
        name: language === "en" ? "Open WhatsApp" : "Buka WhatsApp",
      });
      expect(
        new URL(link.getAttribute("href")!).searchParams.get("text"),
      ).not.toContain(birthDate);
      expect(global.fetch).not.toHaveBeenCalled();
    },
  );

  it("supports keyboard disclosure, Escape focus return and Indonesian without resetting the interview", async () => {
    const user = userEvent.setup();
    // D19 (2026-09-16): slice boundary moves 7 -> 6 (one fewer entry ahead
    // of "stay_days" now that `overstay_days` is gone).
    resumeBeforeVerdict(ANSWERS.slice(0, 6));
    render(<OracleShell />);
    const toggle = await screen.findByRole("button", { name: consultant });
    toggle.focus();
    await user.keyboard("{Enter}");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    await user.tab();
    expect(
      screen.getByRole("checkbox", {
        name: /I consent to open WhatsApp to speak/,
      }),
    ).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(toggle).toHaveFocus();
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await user.keyboard(" ");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    await user.click(
      screen.getByRole("button", {
        name: translate("en", "language.option.id.aria"),
      }),
    );
    expect(
      screen.getByRole("button", { name: "Bicara dengan konsultan" }),
    ).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByRole("checkbox", {
        name: /Saya setuju membuka WhatsApp untuk berbicara/,
      }),
    ).toBeVisible();
    expect(
      screen.getByRole("heading", { name: translate("id", "q.stay_days") }),
    ).toBeVisible();
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it("renders an SSR <h1> heading before client hydration", () => {
    const html = renderToString(<OracleShell />);
    expect(html).toMatch(/<h1\b[^>]*>[\s\S]*Visa[\s\S]*Oracle[\s\S]*<\/h1>/i);
  });
});
