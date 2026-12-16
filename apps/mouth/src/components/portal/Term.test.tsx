import { describe, expect, it } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import React from "react";
import { Term } from "./Term";
import { PORTAL_GLOSSARY } from "@/lib/portal/glossary";

function setup() {
  render(
    <div>
      <Term term="LKPM" />
      <button type="button">elsewhere</button>
    </div>,
  );
  const trigger = screen.getByRole("button", { name: "LKPM" });
  const definition = document.getElementById(
    trigger.getAttribute("aria-describedby") ?? "",
  );
  return { trigger, definition };
}

describe("<Term>", () => {
  it("is described by its glossary definition, hidden until opened", () => {
    const { trigger, definition } = setup();
    expect(definition).not.toBeNull();
    expect(definition).toHaveAttribute("role", "tooltip");
    expect(definition?.textContent).toContain(PORTAL_GLOSSARY.LKPM);
    expect(definition).not.toBeVisible();
    expect(trigger).toHaveAttribute("aria-expanded", "false");
  });

  it.each([
    ["tap/click", (el: HTMLElement) => fireEvent.click(el)],
    ["focus", (el: HTMLElement) => fireEvent.focus(el)],
    ["hover", (el: HTMLElement) => fireEvent.mouseEnter(el)],
  ])("opens on %s", (_how, open) => {
    const { trigger, definition } = setup();
    open(trigger);
    expect(definition).toBeVisible();
    expect(trigger).toHaveAttribute("aria-expanded", "true");
  });

  it("Esc closes it and focus stays on the word", () => {
    const { trigger, definition } = setup();
    act(() => trigger.focus());
    expect(definition).toBeVisible();
    fireEvent.keyDown(trigger, { key: "Escape" });
    expect(definition).not.toBeVisible();
    expect(document.activeElement).toBe(trigger);
  });

  it("closes on mouse leave and on a tap elsewhere", () => {
    const { trigger, definition } = setup();
    fireEvent.mouseEnter(trigger);
    fireEvent.mouseLeave(trigger);
    expect(definition).not.toBeVisible();
    fireEvent.click(trigger);
    expect(definition).toBeVisible();
    fireEvent.pointerDown(screen.getByRole("button", { name: "elsewhere" }));
    expect(definition).not.toBeVisible();
  });

  it("opening does not rely on a CSS :hover rule", () => {
    const { trigger, definition } = setup();
    expect(definition?.className ?? "").not.toMatch(/hover:/);
    expect(trigger.parentElement?.className ?? "").not.toMatch(/group-hover/);
  });
});
