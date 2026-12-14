/**
 * An article is sent to publication once from this page. A card, the preview
 * dialog and a "Publish all" run all send articles, and they used to know
 * nothing of each other: Publish all marked an article in flight only when its
 * loop reached it, and a single publish could start for an article that a
 * running Publish all was about to send. One shared in-flight record now backs
 * the disabled buttons and the handlers. Invented articles only.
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
import { logger } from "@/lib/logger";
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

const ALPHA = "Alpha visa update";
const BRAVO = "Bravo tax notice";

function article(
  id: string,
  title: string,
  detected_at: string,
  status: StagingItem["status"] = "pending",
): StagingItem {
  return {
    id,
    type: "news",
    title,
    status,
    detected_at,
    source: "Example Source",
    detection_type: "NEW",
    is_critical: false,
  };
}

// Newest first on screen: Alpha, Bravo.
const ARTICLES = [
  article("news-a", ALPHA, "2025-01-03T12:00:00Z"),
  article("news-b", BRAVO, "2025-01-02T12:00:00Z"),
];

const publishMock = vi.mocked(intelligenceApi.publishItem);
const sentIds = () => publishMock.mock.calls.map((call) => call[1]);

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

// Every publish request waits here until the test releases that id.
let releases: Record<string, () => void> = {};
function holdEveryRequest() {
  releases = {};
  publishMock.mockImplementation(
    (_type, id) =>
      new Promise<PublishResponse>((resolve) => {
        releases[id] = () => resolve(queued(id));
      }),
  );
}

async function openPage(items: StagingItem[] = ARTICLES) {
  vi.mocked(intelligenceApi.getPendingItems).mockResolvedValue({
    items,
    count: items.length,
  });
  const user = userEvent.setup();
  const { container } = render(<NewsRoomPage />);
  await screen.findByText(items[0].title);
  return { user, container };
}

async function givePositionToEveryCard(user: User) {
  const pickers = screen
    .getAllByRole("combobox")
    .filter(
      (el) => within(el).queryByRole("option", { name: "Hero Main" }) !== null,
    );
  for (const picker of pickers) await user.selectOptions(picker, "latest");
}

async function select(user: User, ...titles: string[]) {
  for (const title of titles) {
    await user.click(screen.getByRole("button", { name: `Select ${title}` }));
  }
}

const publishAll = (user: User) =>
  user.click(screen.getByRole("button", { name: "Publish all" }));

// The card buttons read "Publish", or "Publishing..." while a request is out.
const cardButtons = () =>
  screen.getAllByRole("button", { name: /^Publish(ing\.\.\.)?$/ });

// React never calls onClick of a button whose disabled prop is set, so a DOM
// click proves nothing about the handler. Call the handler the way a stale
// closure or a programmatic dispatch would, and see whether it refuses.
function callHandlerOf(button: HTMLElement) {
  const key = Object.keys(button).find((k) => k.startsWith("__reactProps$"));
  const props = (button as unknown as Record<string, { onClick?: () => void }>)[
    key as string
  ];
  act(() => {
    props.onClick?.();
  });
}

function eyeButtons(container: HTMLElement): HTMLElement[] {
  return [...container.querySelectorAll("button")].filter((b) =>
    b.querySelector("svg.lucide-eye"),
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  releases = {};
  vi.mocked(intelligenceApi.getPreview).mockImplementation(
    async (_type, id) => ({
      ...(ARTICLES.find((item) => item.id === id) as StagingItem),
      content: "Body of the draft.",
    }),
  );
  publishMock.mockImplementation(async (_type, id) => queued(id));
});

describe("News Room: one in-flight record for card, preview and Publish all", () => {
  it("while Publish all is held on the first article, no other path can send the second", async () => {
    holdEveryRequest();
    const { user, container } = await openPage();
    await select(user, ALPHA, BRAVO);
    await givePositionToEveryCard(user);
    await publishAll(user);
    await waitFor(() => expect(sentIds()).toEqual(["news-a"]));

    // The card of the article the loop has not reached yet is already disabled.
    const [cardA, cardB] = cardButtons();
    expect(cardA).toBeDisabled();
    expect(cardB).toBeDisabled();
    callHandlerOf(cardB);

    // So is the preview dialog's Publish.
    fireEvent.click(eyeButtons(container)[1]);
    const dialog = await screen.findByRole("dialog");
    const dialogPublish = await within(dialog).findByRole("button", {
      name: /Publishing/,
    });
    expect(dialogPublish).toBeDisabled();
    callHandlerOf(dialogPublish);
    await act(async () => {});
    expect(sentIds()).toEqual(["news-a"]);

    await act(async () => releases["news-a"]());
    await waitFor(() => expect(sentIds()).toEqual(["news-a", "news-b"]));
    await act(async () => releases["news-b"]());
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    expect(sentIds()).toEqual(["news-a", "news-b"]);
  });

  it("Publish all skips an article whose single publish is still out", async () => {
    holdEveryRequest();
    const { user } = await openPage();
    await givePositionToEveryCard(user);
    await user.click(cardButtons()[1]);
    await waitFor(() => expect(sentIds()).toEqual(["news-b"]));
    await select(user, ALPHA, BRAVO);

    await publishAll(user);
    await waitFor(() => expect(sentIds()).toEqual(["news-b", "news-a"]));
    await act(async () => releases["news-a"]());
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    expect(sentIds()).toEqual(["news-b", "news-a"]);

    await act(async () => releases["news-b"]());
    await waitFor(() => expect(toast.success).toHaveBeenCalledTimes(2));
    expect(sentIds().filter((id) => id === "news-b")).toHaveLength(1);
  });

  it("the handler itself refuses an article already in flight when it is called directly", async () => {
    holdEveryRequest();
    const { user } = await openPage();
    await givePositionToEveryCard(user);
    await user.click(cardButtons()[1]);
    await waitFor(() => expect(sentIds()).toEqual(["news-b"]));

    callHandlerOf(cardButtons()[1]);
    await act(async () => {});

    expect(sentIds()).toEqual(["news-b"]);
    await act(async () => releases["news-b"]());
    await waitFor(() => expect(toast.success).toHaveBeenCalledTimes(1));
    expect(sentIds()).toEqual(["news-b"]);
  });

  it("a run that ends on an unexpected error gives the buttons and the articles back", async () => {
    // String(error) throws on an object without a prototype.
    publishMock.mockRejectedValueOnce(Object.create(null));
    const { user } = await openPage();
    await select(user, ALPHA, BRAVO);
    await givePositionToEveryCard(user);

    await publishAll(user);

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Bulk publication stopped",
        expect.any(String),
      ),
    );
    expect(screen.getByRole("button", { name: "Publish all" })).toBeEnabled();
    for (const button of cardButtons()) expect(button).toBeEnabled();

    // Nothing is stuck in flight: the first article can be sent again.
    await user.click(cardButtons()[0]);
    await waitFor(() => expect(sentIds()).toEqual(["news-a", "news-a"]));
  });

  it("a run that ends normally enables Publish all and the cards of what failed", async () => {
    publishMock.mockRejectedValue(new Error("not allowed"));
    const { user } = await openPage();
    await select(user, ALPHA, BRAVO);
    await givePositionToEveryCard(user);

    await publishAll(user);

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Bulk publication incomplete",
        expect.any(String),
      ),
    );
    expect(screen.getByRole("button", { name: "Publish all" })).toBeEnabled();
    for (const button of cardButtons()) expect(button).toBeEnabled();
  });

  it("a preview whose article is no longer in the list falls back to the preview's own status", async () => {
    const delta = article("news-a", ALPHA, "2025-01-03T12:00:00Z");
    vi.mocked(intelligenceApi.getPreview).mockResolvedValue({
      ...delta,
      status: "publication_pending",
      content: "Body of the draft.",
    });
    const { user, container } = await openPage([delta]);
    await givePositionToEveryCard(user);
    fireEvent.click(eyeButtons(container)[0]);
    const dialog = await screen.findByRole("dialog");
    expect(
      await within(dialog).findByRole("button", { name: "Publish Article" }),
    ).toBeEnabled();

    // A refresh drops the article from the list; the dialog stays open.
    vi.mocked(intelligenceApi.getPendingItems).mockResolvedValue({
      items: [],
      count: 0,
    });
    // The modal hides the toolbar from the accessibility tree.
    const sync = [...container.querySelectorAll("button")].find(
      (b) => b.textContent?.trim() === "Sync",
    ) as HTMLElement;
    await act(async () => fireEvent.click(sync));

    expect(
      await within(screen.getByRole("dialog")).findByRole("button", {
        name: "Queued",
      }),
    ).toBeDisabled();
    expect(publishMock).not.toHaveBeenCalled();
  });
});

describe("News Room: an article is released only by the request that owns it", () => {
  it("a retry from the card keeps its article locked when the Publish all run ends", async () => {
    const { user } = await openPage();
    await select(user, ALPHA, BRAVO);
    await givePositionToEveryCard(user);
    // Bulk A fails at once, bulk B is held; the retry of A is held too.
    let aCalls = 0;
    releases = {};
    publishMock.mockImplementation((_type, id) => {
      if (id === "news-a") {
        aCalls++;
        if (aCalls === 1) return Promise.reject(new Error("refused"));
      }
      return new Promise<PublishResponse>((resolve) => {
        releases[id] = () => resolve(queued(id));
      });
    });

    await publishAll(user);
    await waitFor(() => expect(sentIds()).toEqual(["news-a", "news-b"]));
    // A failed and was released at once, B is still out.
    await waitFor(() => expect(cardButtons()[0]).toBeEnabled());
    await user.click(cardButtons()[0]);
    await waitFor(() =>
      expect(sentIds()).toEqual(["news-a", "news-b", "news-a"]),
    );

    // B ends, so the run ends: the retry of A still owns A.
    await act(async () => releases["news-b"]());
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Publish all" })).toBeEnabled(),
    );
    expect(cardButtons()[0]).toBeDisabled();
    callHandlerOf(cardButtons()[0]);
    await act(async () => {});
    expect(sentIds().filter((id) => id === "news-a")).toHaveLength(2);

    await act(async () => releases["news-a"]());
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    expect(sentIds().filter((id) => id === "news-a")).toHaveLength(2);
  });

  it("a run stopped early gives back the articles it never sent", async () => {
    publishMock.mockRejectedValueOnce(new Error("refused"));
    // The failure path of the first article throws outside its own try.
    vi.mocked(logger.error).mockImplementationOnce(() => {
      throw new Error("logger down");
    });
    const { user } = await openPage();
    await select(user, ALPHA, BRAVO);
    await givePositionToEveryCard(user);

    await publishAll(user);

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Bulk publication stopped",
        expect.any(String),
      ),
    );
    expect(sentIds()).toEqual(["news-a"]);
    expect(screen.getByRole("button", { name: "Publish all" })).toBeEnabled();
    for (const button of cardButtons()) expect(button).toBeEnabled();
    await user.click(cardButtons()[1]);
    await waitFor(() => expect(sentIds()).toEqual(["news-a", "news-b"]));
  });

  it("a card publish that succeeds leaves the preview of another article open", async () => {
    const { user, container } = await openPage();
    await givePositionToEveryCard(user);
    fireEvent.click(eyeButtons(container)[0]);
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByRole("button", { name: "Publish Article" });

    // The cards sit behind the modal: click Bravo's own Publish by DOM.
    const cardPublishB = [...container.querySelectorAll("button")].filter(
      (b) => b.textContent?.trim() === "Publish",
    )[1] as HTMLElement;
    await act(async () => fireEvent.click(cardPublishB));
    await waitFor(() => expect(sentIds()).toEqual(["news-b"]));
    await waitFor(() => expect(toast.success).toHaveBeenCalled());

    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("the handler refuses a stale preview copy when the live list says the article is queued", async () => {
    const { user, container } = await openPage([ARTICLES[0]]);
    await givePositionToEveryCard(user);
    fireEvent.click(eyeButtons(container)[0]);
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByRole("button", { name: "Publish Article" });

    // A Sync brings the article back as queued; the dialog keeps its old copy.
    vi.mocked(intelligenceApi.getPendingItems).mockResolvedValue({
      items: [
        article("news-a", ALPHA, "2025-01-03T12:00:00Z", "publication_pending"),
      ],
      count: 1,
    });
    const sync = [...container.querySelectorAll("button")].find(
      (b) => b.textContent?.trim() === "Sync",
    ) as HTMLElement;
    await act(async () => fireEvent.click(sync));
    const queuedButton = await within(screen.getByRole("dialog")).findByRole(
      "button",
      { name: "Queued" },
    );

    callHandlerOf(queuedButton);
    await act(async () => {});

    expect(publishMock).not.toHaveBeenCalled();
    expect(toast.error).toHaveBeenCalledWith(
      "Already queued",
      expect.any(String),
    );
  });

  it("a single publish that fails or is not queued gives its article back for a retry", async () => {
    publishMock
      .mockRejectedValueOnce(new Error("refused"))
      .mockResolvedValueOnce({ ...queued("news-b"), success: false })
      .mockImplementation(async (_type, id) => queued(id));
    const { user } = await openPage();
    await givePositionToEveryCard(user);

    await user.click(cardButtons()[1]);
    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(1));
    expect(cardButtons()[1]).toBeEnabled();

    await user.click(cardButtons()[1]);
    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(2));
    expect(cardButtons()[1]).toBeEnabled();

    await user.click(cardButtons()[1]);
    await waitFor(() => expect(toast.success).toHaveBeenCalledTimes(1));
    expect(sentIds()).toEqual(["news-b", "news-b", "news-b"]);
  });
});

describe("News Room: what one path has sent stays queued for every other path", () => {
  const publishAllButton = () =>
    screen.getByRole("button", { name: "Publish all" });

  // A Sync whose answer left the server before the publish completed: the list
  // says "pending" again, and only the page's own record knows better.
  async function syncStaleList(user: User) {
    await user.click(
      screen
        .getAllByRole("button")
        .find((b) => b.textContent?.trim() === "Sync") as HTMLElement,
    );
    await waitFor(() => expect(cardButtons()).toHaveLength(2));
  }

  it("Publish all clicked before the render that follows a card publish does not send it again", async () => {
    holdEveryRequest();
    const { user } = await openPage();
    await select(user, ALPHA, BRAVO);
    await givePositionToEveryCard(user);
    await user.click(cardButtons()[0]);

    // Inside one act() React renders nothing until the end: the request has
    // succeeded, but the click still runs the handler of the previous render.
    await act(async () => {
      releases["news-a"]();
      for (let i = 0; i < 5; i++) await Promise.resolve();
      fireEvent.click(publishAllButton());
    });

    expect(sentIds()).toEqual(["news-a", "news-b"]);
    await act(async () => releases["news-b"]());
  });

  it("an article sent by its card is not sent again after a stale Sync", async () => {
    const { user } = await openPage();
    await givePositionToEveryCard(user);
    await user.click(cardButtons()[0]);
    await screen.findAllByText("Queued");
    await syncStaleList(user);

    await user.click(cardButtons()[0]);
    await select(user, ALPHA);
    await user.click(publishAllButton());

    expect(sentIds()).toEqual(["news-a"]);
    expect(toast.error).toHaveBeenCalledWith(
      "Already queued",
      expect.any(String),
    );
    expect(toast.error).toHaveBeenCalledWith(
      "Nothing to publish",
      expect.any(String),
    );
  });

  it("an article sent by Publish all is refused by its card after a stale Sync", async () => {
    const { user } = await openPage();
    await select(user, ALPHA);
    await givePositionToEveryCard(user);
    await user.click(publishAllButton());
    await screen.findAllByText("Queued");
    await syncStaleList(user);

    await user.click(cardButtons()[0]);

    expect(sentIds()).toEqual(["news-a"]);
    expect(toast.error).toHaveBeenCalledWith(
      "Already queued",
      expect.any(String),
    );
  });

  it("a Publish all success shows the article as Queued and takes its card Publish away", async () => {
    const { user } = await openPage();
    await select(user, ALPHA);
    await givePositionToEveryCard(user);

    await user.click(publishAllButton());

    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    expect(screen.queryAllByText("Queued")).not.toHaveLength(0);
    expect(cardButtons()).toHaveLength(1);
  });

  it("a Publish all answer of 'not queued' leaves the article free to send again", async () => {
    publishMock.mockResolvedValueOnce({
      ...queued("news-a"),
      success: false,
      message: "Slug already exists",
    });
    const { user } = await openPage();
    await select(user, ALPHA);
    await givePositionToEveryCard(user);
    await user.click(publishAllButton());
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Bulk publication incomplete",
        expect.any(String),
      ),
    );

    await user.click(cardButtons()[0]);

    expect(sentIds()).toEqual(["news-a", "news-a"]);
    expect(toast.error).not.toHaveBeenCalledWith(
      "Already queued",
      expect.any(String),
    );
  });

  it("two Publish all clicks handled in one frame send each article once", async () => {
    holdEveryRequest();
    const { user } = await openPage();
    await select(user, ALPHA, BRAVO);
    await givePositionToEveryCard(user);

    await act(async () => {
      fireEvent.click(publishAllButton());
      fireEvent.click(publishAllButton());
    });
    await act(async () => releases["news-a"]());
    await waitFor(() => expect(sentIds()).toContain("news-b"));
    await act(async () => releases["news-b"]());

    await waitFor(() => expect(toast.success).toHaveBeenCalledTimes(1));
    expect(sentIds()).toEqual(["news-a", "news-b"]);
  });
});
