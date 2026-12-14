import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { getTeamTrailerBySlug } from "@/lib/team-trailers";
import { TeamTrailerModal } from "./TeamTrailerModal";

describe("TeamTrailerModal", () => {
  const trailer = getTeamTrailerBySlug("ari")!;

  it("renders only the trigger button initially with zero video or h3 elements", () => {
    const { container } = render(
      <TeamTrailerModal
        memberName="Ari"
        memberRole="Tax Responsible"
        trailer={trailer}
      />,
    );

    const button = screen.getByRole("button", {
      name: /Watch 21-second Indonesian intro video for Ari/i,
    });
    expect(button).toBeInTheDocument();
    expect(button).toHaveAttribute("aria-haspopup", "dialog");
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(container.querySelectorAll("video")).toHaveLength(0);
    expect(container.querySelectorAll("h3")).toHaveLength(0);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens the R2 video dialog on click and closes on Close button or Escape", () => {
    const { container } = render(
      <TeamTrailerModal
        memberName="Ari"
        memberRole="Tax Responsible"
        trailer={trailer}
      />,
    );

    const trigger = screen.getByRole("button", {
      name: /Watch 21-second Indonesian intro video for Ari/i,
    });
    fireEvent.click(trigger);

    const dialog = screen.getByRole("dialog");
    expect(dialog).toBeInTheDocument();
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(container.querySelectorAll("h3")).toHaveLength(0);

    const source = container.querySelector("video source");
    expect(source).not.toBeNull();
    expect(source).toHaveAttribute("src", trailer.videoUrl);
    expect(source).toHaveAttribute("type", "video/mp4");

    fireEvent.click(
      screen.getByRole("button", { name: /Close intro video for Ari/i }),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(container.querySelectorAll("video")).toHaveLength(0);

    fireEvent.click(trigger);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(container.querySelectorAll("video")).toHaveLength(0);
  });
});
