import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { getTeamTrailerBySlug } from "@/lib/team-trailers";
import { TeamTrailerModal } from "./TeamTrailerModal";

describe("TeamTrailerModal", () => {
  const ariTrailer = getTeamTrailerBySlug("ari")!;
  const krisnaTrailer = getTeamTrailerBySlug("krisna")!;

  it("renders only the trigger button initially with zero video or h3 elements", () => {
    const { container } = render(
      <TeamTrailerModal
        memberName="Ari"
        memberRole="Tax Responsible"
        trailer={ariTrailer}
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

  it("traps Tab and Shift+Tab focus inside the open dialog, blocks background triggers, and closes on button or Escape", async () => {
    const user = userEvent.setup();
    render(
      <div>
        <TeamTrailerModal
          memberName="Ari"
          memberRole="Tax Responsible"
          trailer={ariTrailer}
        />
        <TeamTrailerModal
          memberName="Krisna"
          memberRole="Senior Consultant"
          trailer={krisnaTrailer}
        />
      </div>,
    );

    const ariTrigger = screen.getByRole("button", {
      name: /Watch 21-second Indonesian intro video for Ari/i,
    });
    await user.click(ariTrigger);

    const dialog = screen.getByRole("dialog");
    expect(dialog).toBeInTheDocument();
    expect(dialog.querySelectorAll("h3")).toHaveLength(0);

    const source = dialog.querySelector("video source");
    expect(source).not.toBeNull();
    expect(source).toHaveAttribute("src", ariTrailer.videoUrl);
    expect(source).toHaveAttribute("type", "video/mp4");

    // Focus stays inside the active dialog on both Tab and Shift+Tab.
    expect(dialog.contains(document.activeElement)).toBe(true);
    await user.tab();
    expect(dialog.contains(document.activeElement)).toBe(true);
    await user.tab({ shift: true });
    expect(dialog.contains(document.activeElement)).toBe(true);
    expect(screen.getAllByRole("dialog")).toHaveLength(1);

    // Closing via Escape returns focus to Ari's trigger and unmounts <video>.
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.querySelectorAll("video")).toHaveLength(0);
    expect(document.activeElement).toBe(ariTrigger);

    // Reopen and close via explicit Close button.
    await user.click(ariTrigger);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: /Close intro video for Ari/i }),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.querySelectorAll("video")).toHaveLength(0);
  });
});
