/**
 * The preview dialog's "Publish Article" worked from a stale copy of the item:
 * it stayed live after a successful publish, it was offered for articles
 * already queued or published, and a second press while the first request was
 * in flight sent the same article twice. A published article is not a draft:
 * it is sent once, and never offered again. Invented articles only.
 */
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import NewsRoomPage from "./page";
import {
  intelligenceApi,
  type PublishResponse,
  type StagingItem,
} from "@/lib/api/intelligence.api";

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));

vi.mock("@/lib/api/intelligence.api");
vi.mock("@/lib/logger");
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
// The position picker as a native select, so that a test can choose a position.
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

const DELTA = "Delta regulation update";
const ECHO = "Echo infrastructure bill";

function article(
  id: string,
  title: string,
  status: StagingItem["status"] = "pending",
): StagingItem {
  return {
    id,
    type: "news",
    title,
    status,
    detected_at: "2025-01-03T12:00:00Z",
    source: "Example Source",
    detection_type: "NEW",
    is_critical: false,
  };
}

const DELTA_ARTICLE = article("news-d", DELTA);
const ECHO_ARTICLE = article("news-e", ECHO);

const publishMock = vi.mocked(intelligenceApi.publishItem);

function queued(id: string): PublishResponse {
  return {
    success: true,
    message: "Queued",
    id,
    title: id,
    published_url: `https://example.test/${id}`,
    published_at: "2025-01-03T12:00:00Z",
    collection: "news",
  };
}

type User = ReturnType<typeof userEvent.setup>;

async function openPage(items: StagingItem[]) {
  listedItems = items;
  vi.mocked(intelligenceApi.getPendingItems).mockResolvedValue({
    items,
    count: items.length,
  });
  const user = userEvent.setup();
  const { container } = render(<NewsRoomPage />);
  await screen.findByText(items[0].title);
  return { user, container };
}

// The preview button carries only an Eye icon, no accessible name.
function eyeButton(container: HTMLElement): HTMLElement {
  const button = [...container.querySelectorAll("button")].find((b) =>
    b.querySelector("svg.lucide-eye"),
  );
  if (!button) throw new Error("preview button not found");
  return button;
}

async function openPreview(user: User, container: HTMLElement) {
  await user.click(eyeButton(container));
  return await screen.findByRole("dialog");
}

async function choosePositionInDialog(user: User, dialog: HTMLElement) {
  await user.selectOptions(within(dialog).getByRole("combobox"), "latest");
}

const dialogPublishButton = (dialog: HTMLElement) =>
  within(dialog).queryByRole("button", { name: "Publish Article" });

let listedItems: StagingItem[] = [];

beforeEach(() => {
  vi.clearAllMocks();
  listedItems = [];
  // The preview endpoint returns the raw staging item, which carries its own
  // status; mirror that.
  vi.mocked(intelligenceApi.getPreview).mockImplementation(async (_type, id) => {
    const listed = listedItems.find((item) => item.id === id);
    return { ...article(id, id === "news-e" ? ECHO : DELTA), ...listed, content: "Body of the draft." };
  });
  publishMock.mockImplementation(async (_type, id) => queued(id));
});

describe("News Room: publish from the preview dialog", () => {
  it("queues the article exactly once and closes the dialog, however often Publish is pressed", async () => {
    const { user, container } = await openPage([DELTA_ARTICLE]);
    const dialog = await openPreview(user, container);
    await choosePositionInDialog(user, dialog);

    await user.click(
      within(dialog).getByRole("button", { name: "Publish Article" }),
    );
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith(
        "Queued for publication",
        expect.any(String),
      ),
    );

    // The card says Queued, never Published: only the live verifier publishes.
    expect(await screen.findAllByText("Queued")).not.toHaveLength(0);
    expect(screen.queryByText("Published")).not.toBeInTheDocument();

    // The dialog is gone, so there is nothing left to press again. If a
    // Publish button is still reachable, pressing it must not re-send.
    const stillOpen = screen.queryByRole("dialog");
    const again = stillOpen && dialogPublishButton(stillOpen);
    if (again && !(again as HTMLButtonElement).disabled) {
      await user.click(again);
    }
    expect(publishMock).toHaveBeenCalledTimes(1);
    expect(publishMock).toHaveBeenCalledWith("news", "news-d", "latest");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("reports a 200 with success:false as 'Not queued' and changes nothing", async () => {
    publishMock.mockResolvedValue({
      ...queued("news-d"),
      success: false,
      message: "Slug already exists",
    });
    const { user, container } = await openPage([DELTA_ARTICLE]);
    const dialog = await openPreview(user, container);
    await choosePositionInDialog(user, dialog);

    await user.click(
      within(dialog).getByRole("button", { name: "Publish Article" }),
    );

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Not queued",
        expect.stringContaining("Slug already exists"),
      ),
    );
    expect(toast.success).not.toHaveBeenCalled();
    expect(screen.queryByText("Queued")).not.toBeInTheDocument();
    expect(publishMock).toHaveBeenCalledTimes(1);
  });

  it("never offers Publish for an article that is already queued", async () => {
    const { user, container } = await openPage([
      article("news-d", DELTA, "publication_pending"),
    ]);
    const dialog = await openPreview(user, container);

    // Try every publish affordance the dialog might still offer.
    const positionPicker = within(dialog).queryByRole("combobox");
    if (positionPicker) await user.selectOptions(positionPicker, "latest");
    const publish = dialogPublishButton(dialog);
    if (publish && !(publish as HTMLButtonElement).disabled) {
      await user.click(publish);
    }

    expect(publishMock).not.toHaveBeenCalled();
    expect(within(dialog).queryByRole("combobox")).not.toBeInTheDocument();
    expect(
      within(dialog).getByRole("button", { name: "Queued" }),
    ).toBeDisabled();
  });

  it("disables Publish in a preview opened again after the article was queued", async () => {
    const { user, container } = await openPage([DELTA_ARTICLE]);
    const dialog = await openPreview(user, container);
    await choosePositionInDialog(user, dialog);
    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );

    // Queue the article from the card; the position choice survives.
    await user.click(screen.getByRole("button", { name: "Publish" }));
    await waitFor(() => expect(toast.success).toHaveBeenCalled());

    const reopened = await openPreview(user, container);
    expect(
      within(reopened).getByRole("button", { name: "Queued" }),
    ).toBeDisabled();
    expect(
      within(reopened).queryByRole("button", { name: "Publish Article" }),
    ).not.toBeInTheDocument();
    expect(publishMock).toHaveBeenCalledTimes(1);
  });

  it("ignores a second press while the first request is still in flight", async () => {
    let release!: (value: PublishResponse) => void;
    publishMock.mockImplementation(
      () =>
        new Promise<PublishResponse>((resolve) => {
          release = resolve;
        }),
    );
    const { user, container } = await openPage([DELTA_ARTICLE]);
    const dialog = await openPreview(user, container);
    await choosePositionInDialog(user, dialog);

    const button = within(dialog).getByRole("button", {
      name: "Publish Article",
    });
    fireEvent.click(button);
    await act(async () => {});
    // The button is disabled mid-flight and React drops a click on a disabled
    // button, so this second click never reaches the handler. The handler's own
    // refusal is pinned in page.in-flight.test.tsx, which calls it directly.
    const inFlight = within(dialog).getByRole("button", {
      name: /Publishing|Publish Article/,
    });
    fireEvent.click(inFlight);

    expect(publishMock).toHaveBeenCalledTimes(1);
    release(queued("news-d"));
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    expect(publishMock).toHaveBeenCalledTimes(1);
  });

  it("refuses when the preview itself says the article is already queued", async () => {
    // The list answer can be older than the preview answer: the card was
    // fetched as pending, but the staging file is already queued.
    vi.mocked(intelligenceApi.getPreview).mockResolvedValue({
      ...article("news-d", DELTA, "publication_pending"),
      content: "Body of the draft.",
    });
    const { user, container } = await openPage([DELTA_ARTICLE]);
    const dialog = await openPreview(user, container);
    await choosePositionInDialog(user, dialog);

    await user.click(
      within(dialog).getByRole("button", { name: "Publish Article" }),
    );

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Already queued",
        expect.any(String),
      ),
    );
    expect(publishMock).not.toHaveBeenCalled();
  });

  it("refuses one homepage slot for two articles in a bulk publish", async () => {
    const { user } = await openPage([DELTA_ARTICLE, ECHO_ARTICLE]);
    await user.click(screen.getByRole("button", { name: `Select ${DELTA}` }));
    await user.click(screen.getByRole("button", { name: `Select ${ECHO}` }));
    const pickers = screen
      .getAllByRole("combobox")
      .filter(
        (el) => within(el).queryByRole("option", { name: "Hero Main" }) !== null,
      );
    for (const picker of pickers) await user.selectOptions(picker, "hero_main");

    await user.click(screen.getByRole("button", { name: "Publish all" }));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Duplicate homepage slot",
        expect.any(String),
      ),
    );
    expect(publishMock).not.toHaveBeenCalled();
  });
});
