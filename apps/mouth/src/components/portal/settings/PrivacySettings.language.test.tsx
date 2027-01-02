import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { REQUEST_COPY } from "@/components/privacy/request-copy";
import {
  PortalLanguageProvider,
  writeLanguageCookie,
} from "@/hooks/useLanguage";
import { PrivacySettings } from "./PrivacySettings";

const { preferences } = vi.hoisted(() => ({ preferences: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api: {
    get: async () => ({ items: [] }),
    portal: { getPreferences: preferences },
    getUserProfile: () => ({ id: "u-1" }),
    getPortalImpersonation: () => null,
  },
}));

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <PortalLanguageProvider>
        <PrivacySettings />
      </PortalLanguageProvider>
    </QueryClientProvider>,
  );
const button = (language: "it" | "id") =>
  screen.findByRole("button", { name: REQUEST_COPY[language].send });

describe("PrivacySettings, with the portal's own language", () => {
  afterEach(() => {
    document.cookie = "bz_lang=; Max-Age=0; Path=/";
    preferences.mockReset();
  });

  it("speaks the saved preference when no cookie says otherwise", async () => {
    preferences.mockResolvedValue({ language: "id" });
    show();
    expect(await button("id")).toBeInTheDocument();
  });

  it("puts the cookie before the saved preference", async () => {
    writeLanguageCookie("it");
    preferences.mockResolvedValue({ language: "id" });
    show();
    expect(await button("it")).toBeInTheDocument();
    expect(preferences).not.toHaveBeenCalled();
  });

  it("keeps what was chosen and written when the language changes", async () => {
    writeLanguageCookie("it");
    show();
    await button("it");
    const kind = screen.getByLabelText(REQUEST_COPY.it.kindLabel);
    const words = screen.getByLabelText(REQUEST_COPY.it.details);
    fireEvent.change(kind, { target: { value: "delete" } });
    fireEvent.change(words, { target: { value: "Everything, please." } });
    act(() => writeLanguageCookie("id"));
    expect(await button("id")).toBeInTheDocument();
    expect(screen.getByLabelText(REQUEST_COPY.id.kindLabel)).toHaveValue(
      "delete",
    );
    expect(screen.getByLabelText(REQUEST_COPY.id.details)).toHaveValue(
      "Everything, please.",
    );
  });
});
