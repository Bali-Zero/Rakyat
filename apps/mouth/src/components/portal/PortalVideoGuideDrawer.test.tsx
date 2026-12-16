import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { PortalVideoGuideDrawer } from "./PortalVideoGuideDrawer";

const { mockGetVideoGuides, mockGetVideoGuidePlay } = vi.hoisted(() => ({
  mockGetVideoGuides: vi.fn(),
  mockGetVideoGuidePlay: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: {
    portal: {
      getVideoGuides: mockGetVideoGuides,
      getVideoGuidePlay: mockGetVideoGuidePlay,
    },
  },
}));

const SAMPLE_GUIDE = {
  video_id: "PTL-01",
  title: "Welcome & Live Milestones",
  summary:
    "How to track each immigration, company, and tax milestone live inside your portal.",
  category: "onboarding",
  duration_sec: 18.21,
  milestone_tags: ["inquiry", "in_progress"],
};

const SECOND_GUIDE = {
  video_id: "PTL-02",
  title: "Encrypted Document Vault",
  summary: "Where to upload passport scans and supporting files safely.",
  category: "documents",
  duration_sec: 18.75,
  milestone_tags: ["waiting_documents"],
};

describe("PortalVideoGuideDrawer", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("performs zero API fetches and renders no video element while closed", () => {
    const { container } = render(
      <PortalVideoGuideDrawer open={false} onOpenChange={vi.fn()} />,
    );

    expect(mockGetVideoGuides).not.toHaveBeenCalled();
    expect(mockGetVideoGuidePlay).not.toHaveBeenCalled();
    expect(container.querySelector("video")).toBeNull();
  });

  it("loads guides on open, fetches presigned URL on click, and renders video playback", async () => {
    const user = userEvent.setup();
    mockGetVideoGuides.mockResolvedValue({
      items: [SAMPLE_GUIDE, SECOND_GUIDE],
      total: 2,
    });
    mockGetVideoGuidePlay.mockResolvedValue({
      ...SAMPLE_GUIDE,
      video_url:
        "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com/balizero-portal-media/portal/ptl-01/PTL-01.mp4",
      poster_url:
        "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com/balizero-portal-media/posters/portal/ptl-01/PTL-01.jpg",
      expires_in: 300,
    });

    render(<PortalVideoGuideDrawer open={true} onOpenChange={vi.fn()} />);

    const firstButton = await screen.findByRole("button", {
      name: /Welcome & Live Milestones/i,
    });
    expect(document.querySelector("video")).toBeNull();
    expect(mockGetVideoGuidePlay).not.toHaveBeenCalled();

    await user.click(firstButton);

    await waitFor(() => {
      const video = document.querySelector("video");
      expect(video).not.toBeNull();
      expect(video?.getAttribute("src")).toContain("r2.cloudflarestorage.com");
      expect(video?.getAttribute("poster")).toContain(
        "r2.cloudflarestorage.com",
      );
      expect(video?.hasAttribute("crossorigin")).toBe(false);
    });
  });

  it("traps keyboard focus inside the Radix dialog and closes on Escape", async () => {
    const user = userEvent.setup();
    const onOpenChange = vi.fn();
    mockGetVideoGuides.mockResolvedValue({
      items: [SAMPLE_GUIDE, SECOND_GUIDE],
      total: 2,
    });

    render(
      <div>
        <button type="button">Background button</button>
        <PortalVideoGuideDrawer open={true} onOpenChange={onOpenChange} />
      </div>,
    );

    const closeBtn = await screen.findByRole("button", {
      name: /Close video guides/i,
    });
    const dialog = screen.getByRole("dialog");
    expect(dialog.contains(document.activeElement)).toBe(true);

    await user.tab();
    await user.tab();
    await user.tab();
    await user.tab();
    expect(dialog.contains(document.activeElement)).toBe(true);
    expect(document.activeElement).not.toBe(
      screen.queryByRole("button", { name: "Background button" }),
    );
    expect(closeBtn).toBeInTheDocument();

    await user.keyboard("{Escape}");
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("shows a client-safe retry UI if presigning fails", async () => {
    const user = userEvent.setup();
    mockGetVideoGuides.mockResolvedValue({
      items: [SAMPLE_GUIDE],
      total: 1,
    });
    mockGetVideoGuidePlay.mockRejectedValueOnce(new Error("503"));

    render(<PortalVideoGuideDrawer open={true} onOpenChange={vi.fn()} />);

    const guideBtn = await screen.findByRole("button", {
      name: /Welcome & Live Milestones/i,
    });
    await user.click(guideBtn);

    expect(
      await screen.findByText(/Unable to prepare video playback right now/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Retry playback/i }),
    ).toBeInTheDocument();
  });

  it("stops after one failed catalog fetch and only retries on explicit click", async () => {
    const user = userEvent.setup();
    mockGetVideoGuides
      .mockRejectedValueOnce(new Error("503"))
      .mockResolvedValueOnce({ items: [SAMPLE_GUIDE], total: 1 });

    render(<PortalVideoGuideDrawer open={true} onOpenChange={vi.fn()} />);

    expect(
      await screen.findByText(/Unable to load video guides right now/i),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(mockGetVideoGuides).toHaveBeenCalledTimes(1);
    });

    await user.click(screen.getByRole("button", { name: /Try again/i }));

    expect(
      await screen.findByRole("button", { name: /Welcome & Live Milestones/i }),
    ).toBeInTheDocument();
    expect(mockGetVideoGuides).toHaveBeenCalledTimes(2);
  });

  it("stops after one empty catalog fetch and renders an empty-state message", async () => {
    mockGetVideoGuides.mockResolvedValue({ items: [], total: 0 });

    render(<PortalVideoGuideDrawer open={true} onOpenChange={vi.fn()} />);

    expect(
      await screen.findByText(/No video guides are available right now\./i),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(mockGetVideoGuides).toHaveBeenCalledTimes(1);
    });
  });

  it("handles video load errors (such as expired signed URLs) and refreshes link on retry", async () => {
    const user = userEvent.setup();
    mockGetVideoGuides.mockResolvedValue({
      items: [SAMPLE_GUIDE],
      total: 1,
    });
    mockGetVideoGuidePlay
      .mockResolvedValueOnce({
        ...SAMPLE_GUIDE,
        video_url:
          "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com/balizero-portal-media/portal/ptl-01/v.mp4?X-Amz-Signature=initial",
        poster_url:
          "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com/balizero-portal-media/posters/portal/ptl-01/v.jpg",
        expires_in: 300,
      })
      .mockResolvedValueOnce({
        ...SAMPLE_GUIDE,
        video_url:
          "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com/balizero-portal-media/portal/ptl-01/v.mp4?X-Amz-Signature=refreshed",
        poster_url:
          "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com/balizero-portal-media/posters/portal/ptl-01/v.jpg",
        expires_in: 300,
      });

    render(<PortalVideoGuideDrawer open={true} onOpenChange={vi.fn()} />);

    const guideBtn = await screen.findByRole("button", {
      name: /Welcome & Live Milestones/i,
    });
    await user.click(guideBtn);

    await waitFor(() => {
      expect(document.querySelector("video")).not.toBeNull();
    });

    const videoEl = document.querySelector("video")!;
    fireEvent.error(videoEl);

    expect(
      await screen.findByText(
        /Your private video link expired or could not load\. Refresh the link to try again\./i,
      ),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Retry playback/i }));

    await waitFor(() => {
      expect(mockGetVideoGuidePlay).toHaveBeenCalledTimes(2);
      const refreshedVideo = document.querySelector("video");
      expect(refreshedVideo?.getAttribute("src")).toContain("refreshed");
    });
  });
});
