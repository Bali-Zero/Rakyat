import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Plane } from "lucide-react";
import { PortalEmptyState } from "./PortalEmptyState";

describe("PortalEmptyState — next step", () => {
  it("puts the primary action first and Ask the team second", () => {
    render(
      <PortalEmptyState
        icon={Plane}
        title="Nothing here yet"
        cta={{ label: "Upload your passport", href: "/portal/vault" }}
        askTeam
      />,
    );
    const links = screen.getAllByRole("link");
    expect(links.map((l) => l.textContent)).toEqual([
      "Upload your passport",
      "Ask the team",
    ]);
    expect(links[1]).toHaveAttribute("href", "/portal/messages");
  });

  it("adds no Ask the team link unless asked", () => {
    render(
      <PortalEmptyState
        icon={Plane}
        title="Nothing here yet"
        cta={{ label: "Message our team", href: "/portal/chat" }}
      />,
    );
    expect(screen.queryByRole("link", { name: "Ask the team" })).toBeNull();
  });
});
