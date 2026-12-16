import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

const trackHelp = vi.hoisted(() => vi.fn());
vi.mock("@/lib/portal-analytics", () => ({ trackPortalHelp: trackHelp }));
vi.mock("@/lib/api", () => ({
  api: {
    getUserProfile: () => ({ role: "client" }),
    getPortalImpersonation: () => null,
  },
}));

import { Term } from "./Term";

beforeEach(() => trackHelp.mockClear());

describe("Term — help_tooltip_open", () => {
  it("sends one event per opening, with the glossary term", () => {
    render(<Term term="KITAS" />);
    const word = screen.getByRole("button", { name: "KITAS" });
    expect(trackHelp).not.toHaveBeenCalled();

    fireEvent.focus(word);
    fireEvent.click(word); // already open: no second event
    expect(trackHelp).toHaveBeenCalledTimes(1);
    expect(trackHelp.mock.calls[0][0]).toEqual({
      event: "help_tooltip_open",
      term: "KITAS",
    });
    expect(trackHelp.mock.calls[0][1]()).toEqual({
      role: "client",
      impersonating: false,
    });

    fireEvent.blur(word);
    fireEvent.mouseEnter(word.parentElement as HTMLElement);
    expect(trackHelp).toHaveBeenCalledTimes(2);
  });
});
