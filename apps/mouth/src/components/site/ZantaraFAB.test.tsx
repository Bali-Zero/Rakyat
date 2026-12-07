import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const trackZantaraFAB = vi.fn();
vi.mock("@/lib/analytics", () => ({
  trackZantaraFAB: (...args: unknown[]) => trackZantaraFAB(...args),
}));
vi.mock("@balizero/core/components/BZLogo", () => ({
  BZLogo: () => null,
}));

import { ZANTARA_TOPICS, ZantaraFAB } from "./ZantaraFAB";

afterEach(() => {
  cleanup();
  trackZantaraFAB.mockClear();
});

const fab = () => screen.getByRole("button", { name: /ask zantara/i });

describe("ZantaraFAB", () => {
  it("is a plain button, not a stray submit, and starts collapsed", () => {
    render(<ZantaraFAB />);
    expect(fab()).toHaveAttribute("type", "button");
    expect(fab()).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("opens a labelled panel wired to the button and tracks the open", () => {
    render(<ZantaraFAB />);
    fireEvent.click(fab());
    const panel = screen.getByRole("dialog");
    expect(fab()).toHaveAttribute("aria-expanded", "true");
    expect(fab()).toHaveAttribute("aria-controls", panel.id);
    expect(panel).toHaveAttribute("aria-labelledby");
    expect(trackZantaraFAB).toHaveBeenCalledWith("open");
  });

  it("lists one link per topic plus a WhatsApp handoff", () => {
    render(<ZantaraFAB />);
    fireEvent.click(fab());
    const panel = screen.getByRole("dialog");
    const topicLinks = panel.querySelectorAll("a[data-topic]");
    expect(topicLinks).toHaveLength(ZANTARA_TOPICS.length);
    topicLinks.forEach((link, i) => {
      expect(link.getAttribute("href")).toBe(ZANTARA_TOPICS[i].href);
    });
    const handoff = screen.getByTestId("zantara-handoff");
    expect(handoff.getAttribute("href")).toMatch(/^https:\/\/wa\.me\//);
    expect(handoff).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("tracks topic and handoff clicks", () => {
    render(<ZantaraFAB />);
    fireEvent.click(fab());
    const first = screen
      .getByRole("dialog")
      .querySelector<HTMLAnchorElement>("a[data-topic]")!;
    first.addEventListener("click", (e) => e.preventDefault());
    fireEvent.click(first);
    expect(trackZantaraFAB).toHaveBeenCalledWith(
      "topic_click",
      ZANTARA_TOPICS[0].id,
    );
    fireEvent.click(screen.getByTestId("zantara-handoff"));
    expect(trackZantaraFAB).toHaveBeenCalledWith("whatsapp_click");
  });

  it("closes on Escape and returns focus to the button", () => {
    render(<ZantaraFAB />);
    fireEvent.click(fab());
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fab()).toHaveAttribute("aria-expanded", "false");
    expect(document.activeElement).toBe(fab());
  });

  it("closes on a pointer down outside", () => {
    render(<ZantaraFAB />);
    fireEvent.click(fab());
    fireEvent.pointerDown(document.body);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
