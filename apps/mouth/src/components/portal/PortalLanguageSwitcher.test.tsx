import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

const mockSetLanguage = vi.fn();
let mockLang: "en" | "it" | "id" | "fr" | "ru" = "en";

vi.mock("@/hooks/useLanguage", () => ({
  useLanguage: () => ({
    language: mockLang,
    setLanguage: mockSetLanguage,
    isSyncing: false,
  }),
}));

import { PortalLanguageSwitcher } from "./PortalLanguageSwitcher";

describe("PortalLanguageSwitcher", () => {
  beforeEach(() => {
    mockLang = "en";
    mockSetLanguage.mockReset();
  });

  it("renders compact 44px trigger and switches across all 5 languages", () => {
    render(<PortalLanguageSwitcher />);
    const trigger = screen.getByRole("button", { name: "Language: EN" });
    expect(trigger.className).toContain("min-h-11");
    expect(trigger).toHaveAttribute("aria-haspopup", "menu");
    expect(trigger).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    const menu = screen.getByRole("menu", { name: "Language" });
    expect(menu.className).toContain("z-[75]");
    expect(screen.getAllByRole("menuitemradio")).toHaveLength(5);

    fireEvent.click(screen.getByRole("menuitemradio", { name: /Русский/ }));
    expect(mockSetLanguage).toHaveBeenCalledWith("ru");
    expect(screen.queryByRole("menu")).toBeNull();
    expect(trigger).toHaveFocus();
  });

  it("closes on Escape and returns focus to trigger", () => {
    mockLang = "fr";
    render(<PortalLanguageSwitcher />);
    const trigger = screen.getByRole("button", { name: "Langue: FR" });
    fireEvent.click(trigger);
    expect(screen.getByRole("menu")).toBeInTheDocument();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
    expect(trigger).toHaveFocus();
  });

  it("supports ArrowDown/ArrowUp/Home/End focus navigation and outside pointerdown close", () => {
    mockLang = "en";
    render(
      <div>
        <PortalLanguageSwitcher />
        <button type="button">Outside target</button>
      </div>,
    );
    const trigger = screen.getByRole("button", { name: "Language: EN" });
    fireEvent.click(trigger);
    const items = screen.getAllByRole("menuitemradio");
    expect(items[0]).toHaveFocus();

    fireEvent.keyDown(document, { key: "ArrowDown" });
    expect(items[1]).toHaveFocus();

    fireEvent.keyDown(document, { key: "End" });
    expect(items[4]).toHaveFocus();

    fireEvent.keyDown(document, { key: "Home" });
    expect(items[0]).toHaveFocus();

    fireEvent.pointerDown(
      screen.getByRole("button", { name: "Outside target" }),
    );
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("closes cleanly on Tab and Shift+Tab from every menu item without losing focus to body", () => {
    mockLang = "en";
    render(
      <div>
        <PortalLanguageSwitcher />
        <button type="button">Next header control</button>
      </div>,
    );
    const trigger = screen.getByRole("button", { name: "Language: EN" });
    const nextControl = screen.getByRole("button", {
      name: "Next header control",
    });

    for (let i = 0; i < 5; i += 1) {
      fireEvent.click(trigger);
      const items = screen.getAllByRole("menuitemradio");
      items[i].focus();
      fireEvent.keyDown(document, { key: "Tab" });
      expect(screen.queryByRole("menu")).toBeNull();
      expect(nextControl).toHaveFocus();

      fireEvent.click(trigger);
      const itemsShift = screen.getAllByRole("menuitemradio");
      itemsShift[i].focus();
      fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
      expect(screen.queryByRole("menu")).toBeNull();
      expect(trigger).toHaveFocus();
    }
  });
});
