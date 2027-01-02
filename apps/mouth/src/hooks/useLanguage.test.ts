import React from "react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  PortalLanguageProvider,
  detectBrowserLanguage,
  readLanguageCookie,
  useLanguage,
  writeLanguageCookie,
} from "./useLanguage";

vi.mock("@/lib/api", () => ({
  api: {
    patch: vi.fn(),
    portal: {
      getPreferences: vi.fn(),
    },
  },
}));

import { api } from "@/lib/api";

function clearAllCookies(): void {
  const all = document.cookie.split(";");
  for (const c of all) {
    const eq = c.indexOf("=");
    const name = (eq > -1 ? c.substring(0, eq) : c).trim();
    if (name) {
      document.cookie = `${name}=; Max-Age=0; Path=/`;
    }
  }
}

describe("useLanguage — cookie plumbing", () => {
  beforeEach(() => {
    clearAllCookies();
    vi.clearAllMocks();
    Object.defineProperty(window.navigator, "language", {
      value: "en-US",
      configurable: true,
    });
  });

  afterEach(() => {
    clearAllCookies();
    vi.restoreAllMocks();
  });

  it("writeLanguageCookie writes parseable cookies for all 5 languages", () => {
    for (const lang of ["en", "it", "id", "fr", "ru"] as const) {
      writeLanguageCookie(lang);
      expect(document.cookie).toMatch(new RegExp(`bz_lang=${lang}`));
      expect(readLanguageCookie()).toBe(lang);
      expect(document.documentElement.lang).toBe(lang);
    }
  });

  it("readLanguageCookie returns null when cookie is absent", () => {
    expect(readLanguageCookie()).toBeNull();
  });

  it("readLanguageCookie returns null when cookie holds an unsupported locale", () => {
    document.cookie = "bz_lang=de; Path=/";
    expect(readLanguageCookie()).toBeNull();
  });

  it("detectBrowserLanguage maps supported prefixes and falls back to en", () => {
    Object.defineProperty(window.navigator, "language", {
      value: "ru-RU",
      configurable: true,
    });
    expect(detectBrowserLanguage()).toBe("ru");

    Object.defineProperty(window.navigator, "language", {
      value: "fr-CA",
      configurable: true,
    });
    expect(detectBrowserLanguage()).toBe("fr");

    Object.defineProperty(window.navigator, "language", {
      value: "ja-JP",
      configurable: true,
    });
    expect(detectBrowserLanguage()).toBe("en");
  });
});

describe("useLanguage — hook", () => {
  beforeEach(() => {
    clearAllCookies();
    vi.clearAllMocks();
    Object.defineProperty(window.navigator, "language", {
      value: "en-US",
      configurable: true,
    });
  });

  afterEach(() => {
    clearAllCookies();
    vi.restoreAllMocks();
  });

  it("defaults to 'en' when no cookie is present and browser is en-US", () => {
    vi.mocked(api.patch).mockResolvedValue({} as never);
    const { result } = renderHook(() => useLanguage());
    expect(result.current.language).toBe("en");
  });

  it("falls back to navigator.language when no cookie is set", async () => {
    Object.defineProperty(window.navigator, "language", {
      value: "fr-FR",
      configurable: true,
    });
    const { result } = renderHook(() => useLanguage());
    await waitFor(() => expect(result.current.language).toBe("fr"));
  });

  it("hydrates from an existing cookie on mount", async () => {
    document.cookie = "bz_lang=it; Path=/";
    const { result } = renderHook(() => useLanguage());
    await waitFor(() => expect(result.current.language).toBe("it"));
  });

  it("setLanguage writes cookie AND fires BE sync (happy path)", async () => {
    vi.mocked(api.patch).mockResolvedValue({} as never);
    const { result } = renderHook(() => useLanguage());

    await act(async () => {
      result.current.setLanguage("ru");
    });

    expect(document.cookie).toMatch(/bz_lang=ru/);
    expect(result.current.language).toBe("ru");
    await waitFor(() => expect(vi.mocked(api.patch)).toHaveBeenCalledTimes(1));
    expect(vi.mocked(api.patch)).toHaveBeenCalledWith("/api/portal/settings", {
      language: "ru",
    });
    await waitFor(() => expect(result.current.isSyncing).toBe(false));
  });

  it("setLanguage keeps cookie when BE sync fails (cookie-first tolerance)", async () => {
    vi.mocked(api.patch).mockRejectedValue(new Error("HTTP 500"));
    const { result } = renderHook(() => useLanguage());

    await act(async () => {
      result.current.setLanguage("it");
    });

    expect(document.cookie).toMatch(/bz_lang=it/);
    expect(result.current.language).toBe("it");
    await waitFor(() => expect(result.current.isSyncing).toBe(false));
  });

  it("setLanguage ignores unsupported locales (defensive)", () => {
    const { result } = renderHook(() => useLanguage());

    act(() => {
      (result.current.setLanguage as (l: string) => void)("de");
    });

    expect(document.cookie).not.toMatch(/bz_lang=de/);
    expect(result.current.language).toBe("en");
  });

  it("syncs across consumers when writeLanguageCookie is called inside PortalLanguageProvider", async () => {
    const wrapper = ({ children }: { children: React.ReactNode }) =>
      React.createElement(PortalLanguageProvider, null, children);
    const { result } = renderHook(() => useLanguage(), { wrapper });

    act(() => {
      writeLanguageCookie("fr");
    });

    await waitFor(() => expect(result.current.language).toBe("fr"));
  });

  it("updates portal preferences cache after confirmed PATCH and keeps stale value on failure", async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    queryClient.setQueryData(["portal", "preferences"], {
      language: "en",
      timezone: "Asia/Jakarta",
    });
    const wrapper = ({ children }: { children: React.ReactNode }) =>
      React.createElement(
        QueryClientProvider,
        { client: queryClient },
        React.createElement(PortalLanguageProvider, null, children),
      );

    vi.mocked(api.portal.getPreferences).mockResolvedValue({
      language: "en",
      timezone: "Asia/Jakarta",
    } as never);
    vi.mocked(api.patch).mockResolvedValueOnce({} as never);

    const { result } = renderHook(() => useLanguage(), { wrapper });
    await act(async () => {
      result.current.setLanguage("ru");
    });

    await waitFor(() =>
      expect(
        queryClient.getQueryData<{ language: string }>([
          "portal",
          "preferences",
        ])?.language,
      ).toBe("ru"),
    );

    vi.mocked(api.patch).mockRejectedValueOnce(new Error("HTTP 500"));
    await act(async () => {
      result.current.setLanguage("it");
    });
    await waitFor(() => expect(result.current.isSyncing).toBe(false));
    expect(
      queryClient.getQueryData<{ language: string }>(["portal", "preferences"])
        ?.language,
    ).toBe("ru");
  });

  it.each([
    ["it", "a saved choice wins over the browser", "it", "it"],
    ["en", "the default every account starts with does not", "fr", null],
  ])(
    "no cookie, saved %s: %s",
    async (saved, _why, expected, expectedCookie) => {
      Object.defineProperty(window.navigator, "language", {
        value: "fr-FR",
        configurable: true,
      });
      const queryClient = new QueryClient({
        defaultOptions: { queries: { retry: false } },
      });
      vi.mocked(api.portal.getPreferences).mockResolvedValue({
        language: saved,
        timezone: "Asia/Jakarta",
      } as never);
      const wrapper = ({ children }: { children: React.ReactNode }) =>
        React.createElement(
          QueryClientProvider,
          { client: queryClient },
          React.createElement(PortalLanguageProvider, null, children),
        );

      const { result } = renderHook(() => useLanguage(), { wrapper });
      await waitFor(() =>
        expect(
          queryClient.getQueryData(["portal", "preferences"]),
        ).toBeDefined(),
      );
      await waitFor(() => expect(result.current.language).toBe(expected));
      expect(readLanguageCookie()).toBe(expectedCookie);
    },
  );
});
