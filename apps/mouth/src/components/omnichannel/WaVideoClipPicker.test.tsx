import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { WaVideoClipPicker } from "./WaVideoClipPicker";

const { mockGetVideoClips, mockSendVideo } = vi.hoisted(() => ({
  mockGetVideoClips: vi.fn(),
  mockSendVideo: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: {
    whatsapp: {
      getVideoClips: mockGetVideoClips,
      sendVideo: mockSendVideo,
    },
  },
}));

const SAMPLE_CLIP = {
  video_id: "B2B-03",
  series: "catalog_b2b",
  language: "en" as const,
  title: "HGB via PT PMA vs Leasehold",
  caption: "Quick explainer on HGB vs leasehold structures.",
  duration_sec: 18.4,
  size_bytes: 2_100_000,
  video_url: "https://media.balizero.com/wa/B2B-03_sample.mp4",
  poster_url: "https://media.balizero.com/posters/wa/B2B-03_sample.jpg",
};

describe("WaVideoClipPicker", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("performs zero requests while closed", () => {
    render(
      <WaVideoClipPicker
        open={false}
        onOpenChange={vi.fn()}
        onInsertClip={vi.fn()}
      />,
    );
    expect(mockGetVideoClips).not.toHaveBeenCalled();
  });

  it("loads clips when opened, inserts into composer, and sends directly via WhatsApp", async () => {
    const user = userEvent.setup();
    const onInsertClip = vi.fn();
    const onOpenChange = vi.fn();
    mockGetVideoClips.mockResolvedValue({
      items: [SAMPLE_CLIP],
      total: 1,
      catalog_size: 147,
      series: [{ series: "catalog_b2b", count: 1 }],
    });
    mockSendVideo.mockResolvedValue({
      success: true,
      video_id: "B2B-03",
      message_id: "wamid.clip.1",
    });

    render(
      <WaVideoClipPicker
        open={true}
        onOpenChange={onOpenChange}
        recipientPhone="+99900012"
        onInsertClip={onInsertClip}
      />,
    );

    expect(
      await screen.findByText(/B2B-03 · HGB via PT PMA vs Leasehold/i),
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: /Send via WhatsApp/i }),
    );

    await waitFor(() => {
      expect(mockSendVideo).toHaveBeenCalledWith({
        phone: "+99900012",
        videoId: "B2B-03",
      });
    });
    expect(
      await screen.findByText(/Sent B2B-03 via WhatsApp\./i),
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: /Insert text \+ link/i }),
    );
    expect(onInsertClip).toHaveBeenCalledWith(SAMPLE_CLIP);
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});
