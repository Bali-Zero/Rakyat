import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const updatePreferences = vi.fn();
const usePortalPreferencesMock = vi.fn();

vi.mock("@/hooks/usePortal", () => ({
  usePortalPreferences: () => usePortalPreferencesMock(),
}));

import { LanguageSettings } from "./LanguageSettings";

describe("LanguageSettings", () => {
  beforeEach(() => {
    document.cookie = "bz_lang=; Max-Age=0; Path=/";
    updatePreferences.mockReset();
    usePortalPreferencesMock.mockReset();
    usePortalPreferencesMock.mockReturnValue({
      data: {
        language: "en",
        timezone: "Asia/Jakarta",
      },
      error: null,
      isLoading: false,
      isUpdating: false,
      updatePreferences,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    document.cookie = "bz_lang=; Max-Age=0; Path=/";
  });

  it("renders five language radio buttons", () => {
    render(<LanguageSettings />);
    const radios = screen.getAllByRole("radio");
    expect(radios).toHaveLength(5);
    expect(screen.getByLabelText(/Italiano/)).toBeInTheDocument();
    expect(screen.getByLabelText(/English/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Bahasa Indonesia/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Français/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Русский/)).toBeInTheDocument();
  });

  it.each([
    ["en", "it", null, "Italiano", "English"],
    ["it", "it", "en", "English", "Italiano"],
    ["it", "en", "fr", "Français", "Italiano"],
  ])(
    "saved %s, browser %s, cookie %s: shows %s and can pick %s",
    (saved, browser, cookie, shown, other) => {
      vi.spyOn(window.navigator, "language", "get").mockReturnValue(browser);
      if (cookie) document.cookie = `bz_lang=${cookie}; Path=/`;
      updatePreferences.mockImplementation((_update, options) => {
        options.onSuccess();
      });
      usePortalPreferencesMock.mockReturnValue({
        data: { language: saved, timezone: "Asia/Jakarta" },
        error: null,
        isLoading: false,
        isUpdating: false,
        updatePreferences,
      });

      render(<LanguageSettings />);
      expect(screen.getByLabelText(shown)).toBeChecked();
      fireEvent.click(screen.getByLabelText(other));

      const picked = other === "English" ? "en" : "it";
      expect(updatePreferences).toHaveBeenCalledWith(
        { language: picked },
        expect.anything(),
      );
      expect(document.cookie).toContain(`bz_lang=${picked}`);
      expect(screen.getByLabelText(other)).toBeChecked();
    },
  );

  it("persists a selection before updating the shared cookie", () => {
    updatePreferences.mockImplementation((_update, options) => {
      options.onSuccess();
    });

    render(<LanguageSettings />);
    fireEvent.click(screen.getByLabelText(/Bahasa Indonesia/));

    expect(updatePreferences).toHaveBeenCalledWith(
      { language: "id" },
      expect.objectContaining({
        onSuccess: expect.any(Function),
        onError: expect.any(Function),
      }),
    );
    expect(document.cookie).toMatch(/bz_lang=id/);
    expect(screen.getByText("Language preference saved.")).toBeInTheDocument();
  });

  it("rolls back the optimistic selection and shows a save error", () => {
    updatePreferences.mockImplementation((_update, options) => {
      options.onError();
    });

    render(<LanguageSettings />);
    fireEvent.click(screen.getByLabelText(/Italiano/));

    expect(screen.getByLabelText(/English/)).toBeChecked();
    expect(document.cookie).not.toMatch(/bz_lang=it/);
    expect(
      screen.getByText("Unable to save language preference. Please try again."),
    ).toBeInTheDocument();
  });

  it("fails closed when the persisted preference cannot be loaded", () => {
    usePortalPreferencesMock.mockReturnValue({
      data: undefined,
      error: new Error("HTTP 500"),
      isLoading: false,
      isUpdating: false,
      updatePreferences,
    });

    render(<LanguageSettings />);

    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Unable to load language preference.",
    );
  });
});
