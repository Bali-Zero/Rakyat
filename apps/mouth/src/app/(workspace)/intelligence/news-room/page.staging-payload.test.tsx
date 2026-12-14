/**
 * h49 + h28: the staging backend never sends what this page used to read.
 * Every scraper item carries detection_type "scraper_auto" (the only writer is
 * intel_scraper.py), is_critical is never projected, and the preview route
 * returns the raw staging JSON (source_url/item_id, no source/id) with an
 * uploaded cover stored as a staging-relative path. The page must filter and
 * render the payload the backend really sends. Invented articles only.
 */
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import NewsRoomPage from "./page";
import { intelligenceApi, type StagingItem } from "@/lib/api/intelligence.api";

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));

vi.mock("@/lib/api/intelligence.api");
vi.mock("@/lib/logger");
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
// The selects as native selects, so that a test can pick a filter value.
vi.mock("@/components/ui/select", () => ({
  Select: ({
    value,
    onValueChange,
    children,
  }: {
    value?: string;
    onValueChange?: (value: string) => void;
    children?: ReactNode;
  }) => (
    <select
      value={value ?? ""}
      onChange={(event) => onValueChange?.(event.target.value)}
    >
      <option value="">none</option>
      {children}
    </select>
  ),
  SelectTrigger: () => null,
  SelectValue: () => null,
  SelectContent: ({ children }: { children?: ReactNode }) => <>{children}</>,
  SelectItem: ({
    value,
    children,
  }: {
    value: string;
    children?: ReactNode;
  }) => <option value={value}>{children}</option>,
}));

const ALPHA = "Alpha border crossing bulletin";
const BETA = "Beta harbour fee revision";

function article(
  id: string,
  title: string,
  detectionType: StagingItem["detection_type"] = "scraper_auto",
): StagingItem {
  return {
    id,
    type: "news",
    title,
    status: "pending",
    detected_at: "2025-01-03T12:00:00Z",
    source: `https://source.example/${id}`,
    detection_type: detectionType,
  };
}

async function openPage(items: StagingItem[]) {
  vi.mocked(intelligenceApi.getPendingItems).mockResolvedValue({
    items,
    count: items.length,
  });
  const user = userEvent.setup();
  const { container } = render(<NewsRoomPage />);
  await screen.findByText(items[0].title);
  return { user, container };
}

// The type filter is the combobox that offers "New Only".
function filterSelect(): HTMLElement {
  const select = screen
    .getAllByRole("combobox")
    .find(
      (el) => within(el).queryByRole("option", { name: "New Only" }) !== null,
    );
  if (!select) throw new Error("type filter not found");
  return select;
}

// The preview button carries only an Eye icon, no accessible name.
function eyeButton(container: HTMLElement): HTMLElement {
  const button = [...container.querySelectorAll("button")].find((b) =>
    b.querySelector("svg.lucide-eye"),
  );
  if (!button) throw new Error("preview button not found");
  return button;
}

// What GET /api/intel/staging/preview/{type}/{id} really returns: the raw
// staging JSON — item_id and source_url, no id, source or type.
function rawStagingPayload(overrides: Record<string, unknown> = {}) {
  return {
    item_id: "news-a",
    intel_type: "news",
    title: ALPHA,
    source_url: "https://source.example/news-a",
    source_name: "Example Gazette",
    detected_at: "2025-01-03T12:00:00Z",
    detection_type: "scraper_auto",
    status: "pending",
    content: "Body of the draft.",
    ...overrides,
  } as unknown as StagingItem;
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("News Room: the type filter reads the payload the backend sends (h49)", () => {
  it("lists scraper_auto items under the 'New' filter", async () => {
    const { user } = await openPage([
      article("news-a", ALPHA),
      article("news-b", BETA),
    ]);

    await user.selectOptions(filterSelect(), "NEW");

    expect(screen.getByText(ALPHA)).toBeInTheDocument();
    expect(screen.getByText(BETA)).toBeInTheDocument();
    expect(screen.queryByText(/No items match/)).not.toBeInTheDocument();
  });

  it("lists only exact UPDATED items under the 'Updated' filter", async () => {
    const { user } = await openPage([
      article("news-a", ALPHA, "UPDATED"),
      article("news-b", BETA, "scraper_auto"),
    ]);

    await user.selectOptions(filterSelect(), "UPDATED");

    expect(screen.getByText(ALPHA)).toBeInTheDocument();
    expect(screen.queryByText(BETA)).not.toBeInTheDocument();
  });

  it("offers no Critical filter option (the backend never sets is_critical)", async () => {
    await openPage([article("news-a", ALPHA)]);

    expect(
      within(filterSelect()).queryByRole("option", { name: "Critical Only" }),
    ).not.toBeInTheDocument();
  });

  it("keeps the filter reachable when the filter matches nothing", async () => {
    const { user } = await openPage([article("news-b", BETA)]);

    await user.selectOptions(filterSelect(), "UPDATED");

    expect(screen.getByText(/No items match/)).toBeInTheDocument();
    expect(filterSelect()).toBeInTheDocument();
  });
});

describe("News Room: the preview reads the raw staging payload (h28)", () => {
  it("shows View Source with source_url when the payload has no source", async () => {
    const { user, container } = await openPage([article("news-a", ALPHA)]);
    vi.mocked(intelligenceApi.getPreview).mockResolvedValue(
      rawStagingPayload(),
    );

    await user.click(eyeButton(container));
    await screen.findByRole("dialog");

    const link = await screen.findByRole("link", { name: "View Source" });
    expect(link).toHaveAttribute("href", "https://source.example/news-a");
  });

  it("serves a staging-relative cover through the proxied cover route", async () => {
    const { user, container } = await openPage([article("news-a", ALPHA)]);
    vi.mocked(intelligenceApi.getPreview).mockResolvedValue(
      rawStagingPayload({ cover_image: "covers/news-a.jpg" }),
    );

    await user.click(eyeButton(container));
    const dialog = await screen.findByRole("dialog");

    expect(within(dialog).getByRole("img")).toHaveAttribute(
      "src",
      "/api/intel/staging/news/news-a/cover",
    );
    expect(
      within(dialog).queryByText("Cover uploaded (no preview in this dialog)"),
    ).not.toBeInTheDocument();
  });

  it("falls back to a line of text when the cover fails to load", async () => {
    const { user, container } = await openPage([article("news-a", ALPHA)]);
    vi.mocked(intelligenceApi.getPreview).mockResolvedValue(
      rawStagingPayload({ cover_image: "covers/news-a.jpg" }),
    );

    await user.click(eyeButton(container));
    const dialog = await screen.findByRole("dialog");
    fireEvent.error(within(dialog).getByRole("img"));

    expect(within(dialog).queryByRole("img")).not.toBeInTheDocument();
    expect(
      within(dialog).getByText("Cover uploaded (preview could not be loaded)"),
    ).toBeInTheDocument();
  });

  it("does not request a cover for a path that is not covers/<file>", async () => {
    const { user, container } = await openPage([article("news-a", ALPHA)]);
    vi.mocked(intelligenceApi.getPreview).mockResolvedValue(
      rawStagingPayload({ cover_image: "covers/../secrets/x.jpg" }),
    );

    await user.click(eyeButton(container));
    const dialog = await screen.findByRole("dialog");

    expect(within(dialog).queryByRole("img")).not.toBeInTheDocument();
    expect(
      within(dialog).getByText("Cover uploaded (no preview in this dialog)"),
    ).toBeInTheDocument();
  });

  it("still renders an https cover image", async () => {
    const { user, container } = await openPage([article("news-a", ALPHA)]);
    vi.mocked(intelligenceApi.getPreview).mockResolvedValue(
      rawStagingPayload({ cover_image: "https://cdn.example/cover.jpg" }),
    );

    await user.click(eyeButton(container));
    const dialog = await screen.findByRole("dialog");

    expect(within(dialog).getByRole("img")).toHaveAttribute(
      "src",
      "https://cdn.example/cover.jpg",
    );
  });

  it("takes the source from url when source_url is missing, like the list", async () => {
    const { user, container } = await openPage([article("news-a", ALPHA)]);
    vi.mocked(intelligenceApi.getPreview).mockResolvedValue(
      rawStagingPayload({
        source_url: undefined,
        url: "https://source.example/from-url",
      }),
    );

    await user.click(eyeButton(container));

    const link = await screen.findByRole("link", { name: "View Source" });
    expect(link).toHaveAttribute("href", "https://source.example/from-url");
  });

  it("publishes from the preview with the item's id, which the payload only calls item_id", async () => {
    const { user, container } = await openPage([article("news-a", ALPHA)]);
    vi.mocked(intelligenceApi.getPreview).mockResolvedValue(
      rawStagingPayload(),
    );
    vi.mocked(intelligenceApi.publishItem).mockResolvedValue({
      success: true,
      message: "Queued",
    } as never);

    await user.click(eyeButton(container));
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByRole("link", { name: "View Source" });
    await user.selectOptions(within(dialog).getByRole("combobox"), "latest");
    await user.click(
      within(dialog).getByRole("button", { name: "Publish Article" }),
    );

    expect(intelligenceApi.publishItem).toHaveBeenCalledWith(
      "news",
      "news-a",
      "latest",
    );
  });

  it("publishes the id the list shows, not the payload's item_id, and keeps the published guard", async () => {
    const listed = {
      ...article("news-a", ALPHA),
      status: "published" as const,
    };
    const { user, container } = await openPage([listed]);
    vi.mocked(intelligenceApi.getPreview).mockResolvedValue(
      rawStagingPayload({ item_id: "news-a-old", status: "pending" }),
    );
    vi.mocked(intelligenceApi.publishItem).mockResolvedValue({
      success: true,
      message: "Queued",
    } as never);

    await user.click(eyeButton(container));
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByRole("link", { name: "View Source" });
    const box = within(dialog).queryByRole("combobox");
    if (box) await user.selectOptions(box, "latest");
    const publish = within(dialog).queryByRole("button", {
      name: "Publish Article",
    });
    if (publish && !(publish as HTMLButtonElement).disabled) {
      await user.click(publish);
    }

    expect(intelligenceApi.publishItem).not.toHaveBeenCalled();
  });

  it("labels a scraper item NEW in the preview, not with the raw value", async () => {
    const { user, container } = await openPage([article("news-a", ALPHA)]);
    vi.mocked(intelligenceApi.getPreview).mockResolvedValue(
      rawStagingPayload(),
    );

    await user.click(eyeButton(container));
    const dialog = await screen.findByRole("dialog");

    expect(await within(dialog).findByText("NEW")).toBeInTheDocument();
    expect(within(dialog).queryByText("scraper_auto")).not.toBeInTheDocument();
  });
});
