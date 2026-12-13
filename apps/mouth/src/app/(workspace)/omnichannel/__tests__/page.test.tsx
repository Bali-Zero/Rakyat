/**
 * Omnichannel page: a late answer for a thread that is no longer selected must
 * never reach the screen, and a reply goes to the thread that is on screen.
 * Data is invented (Client A / Client B).
 */

import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import OmnichannelPage from "../page";
import { api } from "@/lib/api";
import type {
  CRMContext,
  Thread,
  ThreadFilter,
} from "@/lib/api/omnichannel/omnichannel.types";

vi.mock("@/lib/logger");
vi.mock("@/lib/api", () => ({
  api: { request: vi.fn(), getUserProfile: vi.fn() },
}));

vi.mock("@/components/omnichannel/ThreadList", () => ({
  ThreadList: (props: {
    threads: Thread[];
    onSelect: (id: string) => void;
    onFilterChange: (f: Partial<ThreadFilter>) => void;
  }) => (
    <div>
      <button type="button" onClick={() => props.onSelect("A")}>
        pick A
      </button>
      <button type="button" onClick={() => props.onSelect("B")}>
        pick B
      </button>
      <input
        aria-label="search"
        onChange={(e) => props.onFilterChange({ search: e.target.value })}
      />
      {props.threads.map((t) => (
        <span key={t.id}>{`list:${t.subject}`}</span>
      ))}
    </div>
  ),
}));

vi.mock("@/components/omnichannel/CRMPanel", () => ({
  CRMPanel: (props: {
    context: CRMContext | null;
    isLoading: boolean;
    onAssign: (email: string) => void;
  }) => (
    <div>
      <button type="button" onClick={() => props.onAssign("staff@example.test")}>
        assign me
      </button>
      <div>{`ctx:${props.context?.client?.full_name ?? "none"}`}</div>
      <div>{`ctx-loading:${props.isLoading ? "yes" : "no"}`}</div>
    </div>
  ),
}));

interface Call {
  url: string;
  init?: { method?: string; body?: string };
  settled: boolean;
  resolve: (v: unknown) => void;
  reject: (e: Error) => void;
}

let calls: Call[] = [];

function thread(
  id: string,
  name: string,
  channels: string[] = ["whatsapp"],
): Thread {
  return {
    id,
    client_id: null,
    client_name: name,
    client_email: null,
    status: "open",
    priority: "normal",
    assigned_to: null,
    subject: `subject ${id}`,
    channels,
    intent: null,
    unread_count: 0,
    last_message_preview: null,
    last_activity_at: null,
    created_at: null,
    metadata: {},
  };
}

function detail(id: string, name: string, channels?: string[]) {
  return {
    thread: thread(id, name, channels),
    messages: [
      {
        id: 1,
        channel: "whatsapp",
        direction: "inbound",
        sender_id: `sender-${id}`,
        content: `hello from ${name}`,
        metadata: {},
        created_at: "2026-12-01T00:00:00Z",
      },
    ],
  };
}

function context(name: string): CRMContext {
  return {
    client: { id: 1, full_name: name } as CRMContext["client"],
    practices: [],
    alerts: [],
    interactions: [],
  };
}

/** The oldest unsettled call whose URL contains `part` (and method matches). */
function pending(part: string, method = "GET"): Call {
  const call = calls.find(
    (c) =>
      !c.settled &&
      c.url.includes(part) &&
      (c.init?.method ?? "GET") === method,
  );
  if (!call) throw new Error(`no pending ${method} ${part}`);
  return call;
}

async function resolve(call: Call, value: unknown) {
  await act(async () => {
    call.settled = true;
    call.resolve(value);
  });
}

async function reject(call: Call) {
  await act(async () => {
    call.settled = true;
    call.reject(new Error("boom"));
  });
}

async function click(label: string) {
  await act(async () => {
    fireEvent.click(screen.getByText(label));
  });
}

async function renderPage() {
  render(<OmnichannelPage />);
  await resolve(pending("/api/omnichannel/threads?"), {
    threads: [],
    total: 0,
  });
}

async function send(text: string, placeholder = "Type a reply...") {
  const box = screen.getByPlaceholderText(placeholder);
  await act(async () => {
    fireEvent.change(box, { target: { value: text } });
  });
  await act(async () => {
    fireEvent.keyDown(box, { key: "Enter" });
  });
}

const posts = () => calls.filter((c) => c.init?.method === "POST");

beforeEach(() => {
  calls = [];
  vi.mocked(api.getUserProfile).mockReturnValue({
    email: "staff@example.test",
  } as never);
  vi.mocked(api.request).mockImplementation(
    ((url: string, init?: Call["init"]) =>
      new Promise((res, rej) => {
        calls.push({ url, init, settled: false, resolve: res, reject: rej });
      })) as never,
  );
});

describe("omnichannel page stale answers", () => {
  it("GUILT: A answering late after B was selected never shows A, and the reply goes to B", async () => {
    await renderPage();
    await click("pick A");
    const aDetail = pending("/threads/A?");
    const aCtx = pending("/threads/A/context");
    await click("pick B");
    const bDetail = pending("/threads/B?");
    const bCtx = pending("/threads/B/context");

    await resolve(aDetail, detail("A", "Client A"));
    expect(screen.queryByText("Client A")).not.toBeInTheDocument();
    expect(screen.queryByText("hello from Client A")).not.toBeInTheDocument();
    // A's late answer must not clear the loading flag while B is pending.
    expect(screen.getByText("Loading...")).toBeInTheDocument();
    await resolve(aCtx, context("Client A"));
    expect(screen.getByText("ctx-loading:yes")).toBeInTheDocument();
    await resolve(bDetail, detail("B", "Client B"));
    await resolve(bCtx, context("Client B"));

    expect(screen.getByText("Client B")).toBeInTheDocument();
    expect(screen.queryByText("Loading...")).not.toBeInTheDocument();
    expect(screen.getByText("ctx-loading:no")).toBeInTheDocument();
    expect(screen.queryByText("Client A")).not.toBeInTheDocument();

    await send("reply for B");
    expect(posts()).toHaveLength(1);
    expect(posts()[0].url).toBe("/api/omnichannel/threads/B/messages");
  });

  it("GUILT: B answering first and A afterwards leaves B on screen", async () => {
    await renderPage();
    await click("pick A");
    const aDetail = pending("/threads/A?");
    await click("pick B");
    const bDetail = pending("/threads/B?");

    await resolve(bDetail, detail("B", "Client B"));
    await resolve(aDetail, detail("A", "Client A"));

    expect(screen.getByText("Client B")).toBeInTheDocument();
    expect(screen.queryByText("Client A")).not.toBeInTheDocument();
  });

  it("GUILT: a failed fetch of B does not bring A back, and nothing is sent from a stale view", async () => {
    await renderPage();
    await click("pick A");
    await resolve(pending("/threads/A?"), detail("A", "Client A"));
    await resolve(pending("/threads/A/context"), context("Client A"));
    expect(screen.getByText("Client A")).toBeInTheDocument();

    await click("pick B");
    await reject(pending("/threads/B?"));

    expect(screen.queryByText("Client A")).not.toBeInTheDocument();
    expect(screen.queryByText("ctx:Client A")).not.toBeInTheDocument();
    expect(screen.queryByPlaceholderText("Type a reply...")).toBeNull();
    expect(posts()).toHaveLength(0);
  });

  it("GUILT: A's late context does not replace B's", async () => {
    await renderPage();
    await click("pick A");
    const aCtx = pending("/threads/A/context");
    await click("pick B");
    const bCtx = pending("/threads/B/context");

    await resolve(bCtx, context("Client B"));
    await resolve(aCtx, context("Client A"));

    expect(screen.getByText("ctx:Client B")).toBeInTheDocument();
    expect(screen.queryByText("ctx:Client A")).not.toBeInTheDocument();
  });

  it("GUILT: an older list answer resolving last does not replace the newer list", async () => {
    await renderPage();
    const box = screen.getByLabelText("search");
    await act(async () => {
      fireEvent.change(box, { target: { value: "old" } });
    });
    const oldList = pending("search=old");
    await act(async () => {
      fireEvent.change(box, { target: { value: "newer" } });
    });
    const newList = pending("search=newer");

    await resolve(newList, { threads: [thread("N", "New")], total: 1 });
    await resolve(oldList, { threads: [thread("O", "Old")], total: 1 });

    expect(screen.getByText("list:subject N")).toBeInTheDocument();
    expect(screen.queryByText("list:subject O")).not.toBeInTheDocument();
  });

  it("GUILT: the refresh after a send on A does not show A nor stick B on Loading", async () => {
    await renderPage();
    await click("pick A");
    await resolve(pending("/threads/A?"), detail("A", "Client A"));
    await resolve(pending("/threads/A/context"), context("Client A"));
    await send("reply for A");
    const post = pending("/threads/A/messages", "POST");

    await click("pick B");
    const bDetail = pending("/threads/B?");
    await resolve(post, {});
    // The post-send refresh of A, if any, answers while B is still loading.
    const refresh = calls.find(
      (c) => !c.settled && c.url.includes("/threads/A?"),
    );
    if (refresh) await resolve(refresh, detail("A", "Client A"));
    const listRefresh = calls.find(
      (c) => !c.settled && c.url.includes("/api/omnichannel/threads?"),
    );
    if (listRefresh) await resolve(listRefresh, { threads: [], total: 0 });

    expect(screen.queryByText("Client A")).not.toBeInTheDocument();
    expect(screen.getByText("Loading...")).toBeInTheDocument();

    await resolve(bDetail, detail("B", "Client B"));
    expect(screen.getByText("Client B")).toBeInTheDocument();
    expect(screen.queryByText("Loading...")).not.toBeInTheDocument();
  });

  it("GUILT: clicking the thread that is already open issues no new GET and keeps it on screen", async () => {
    await renderPage();
    await click("pick A");
    await resolve(pending("/threads/A?"), detail("A", "Client A"));
    await resolve(pending("/threads/A/context"), context("Client A"));
    expect(screen.getByText("Client A")).toBeInTheDocument();
    const aGets = () =>
      calls.filter(
        (c) =>
          (c.init?.method ?? "GET") === "GET" &&
          (c.url.includes("/threads/A?") ||
            c.url.includes("/threads/A/context")),
      ).length;
    expect(aGets()).toBe(2);

    await click("pick A");

    expect(aGets()).toBe(2);
    expect(screen.getByText("Client A")).toBeInTheDocument();
    expect(screen.getByText("hello from Client A")).toBeInTheDocument();
    expect(screen.getByText("ctx:Client A")).toBeInTheDocument();
  });

  it("INNOCENCE: a single selection loads and a send is posted to it with the usual body", async () => {
    await renderPage();
    await click("pick A");
    await resolve(pending("/threads/A?"), detail("A", "Client A"));
    await resolve(pending("/threads/A/context"), context("Client A"));

    expect(screen.getByText("Client A")).toBeInTheDocument();
    expect(screen.getByText("ctx:Client A")).toBeInTheDocument();

    await send("hello back");
    expect(posts()).toHaveLength(1);
    expect(posts()[0].url).toBe("/api/omnichannel/threads/A/messages");
    expect(JSON.parse(posts()[0].init?.body ?? "{}")).toEqual({
      content: "hello back",
      channel: "whatsapp",
      is_internal_note: false,
    });
  });
});

const NOTE = "Write an internal note...";
const REPLY = "Type a reply...";

async function openA(channels?: string[]) {
  await renderPage();
  await click("pick A");
  await resolve(pending("/threads/A?"), detail("A", "Client A", channels));
  await resolve(pending("/threads/A/context"), context("Client A"));
}

/** Settle the refresh that follows a successful POST (thread, then list). */
async function settleRefresh(channels?: string[]) {
  await resolve(pending("/threads/A?"), detail("A", "Client A", channels));
  await resolve(pending("/api/omnichannel/threads?"), { threads: [], total: 0 });
}

describe("omnichannel composer survives refreshes and failed sends", () => {
  it("GUILT: note mode stays after a note is sent, and the next send is still a note", async () => {
    await openA();
    await click("Internal Note");
    await send("first note", NOTE);
    await resolve(pending("/threads/A/messages", "POST"), {});
    await settleRefresh();

    expect(screen.getByPlaceholderText(NOTE)).toBeInTheDocument();
    await send("second note", NOTE);
    expect(posts()).toHaveLength(2);
    const body = JSON.parse(posts()[1].init?.body ?? "{}");
    expect(body.is_internal_note).toBe(true);
    expect(body.channel).toBeUndefined();
  });

  it("GUILT: the chosen channel stays after a send and a refresh", async () => {
    await openA(["whatsapp", "email"]);
    await act(async () => {
      fireEvent.change(screen.getByRole("combobox"), {
        target: { value: "email" },
      });
    });
    await send("one");
    await resolve(pending("/threads/A/messages", "POST"), {});
    await settleRefresh(["whatsapp", "email"]);

    await send("two");
    expect(posts()).toHaveLength(2);
    expect(JSON.parse(posts()[1].init?.body ?? "{}").channel).toBe("email");
  });

  it("GUILT: a failed POST keeps the text and says it was not sent", async () => {
    await openA();
    await send("precious text");
    await reject(pending("/threads/A/messages", "POST"));

    expect(screen.getByPlaceholderText(REPLY)).toHaveValue("precious text");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Not sent. Your text is kept.",
    );
  });

  it("GUILT: two Enter presses while the POST is pending send once", async () => {
    await openA();
    const box = screen.getByPlaceholderText(REPLY);
    await act(async () => {
      fireEvent.change(box, { target: { value: "once" } });
    });
    await act(async () => {
      fireEvent.keyDown(box, { key: "Enter" });
      fireEvent.keyDown(box, { key: "Enter" });
    });
    await act(async () => {
      fireEvent.keyDown(box, { key: "Enter" });
    });
    expect(posts()).toHaveLength(1);
  });

  it("GUILT (L1): the list refresh after a send uses the filter typed meanwhile", async () => {
    await openA();
    await send("hi");
    const post = pending("/threads/A/messages", "POST");
    await act(async () => {
      fireEvent.change(screen.getByLabelText("search"), {
        target: { value: "newer" },
      });
    });
    await resolve(pending("search=newer"), { threads: [], total: 0 });

    await resolve(post, {});
    await resolve(pending("/threads/A?"), detail("A", "Client A"));
    const listRefresh = pending("/api/omnichannel/threads?");
    expect(listRefresh.url).toContain("search=newer");
  });

  it("INNOCENCE: switching thread resets the composer to Reply with an empty draft", async () => {
    await openA();
    await click("Internal Note");
    await act(async () => {
      fireEvent.change(screen.getByPlaceholderText(NOTE), {
        target: { value: "draft for A" },
      });
    });
    await click("pick B");
    await resolve(pending("/threads/B?"), detail("B", "Client B"));
    await resolve(pending("/threads/B/context"), context("Client B"));

    expect(screen.getByPlaceholderText(REPLY)).toHaveValue("");
  });

  it("INNOCENCE: a successful reply clears the input", async () => {
    await openA();
    await send("sent ok");
    await resolve(pending("/threads/A/messages", "POST"), {});
    await settleRefresh();

    expect(screen.getByPlaceholderText(REPLY)).toHaveValue("");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("GUILT: a draft typed while the send is pending survives the success", async () => {
    await openA();
    await send("first");
    const box = screen.getByPlaceholderText(REPLY);
    await act(async () => {
      fireEvent.change(box, { target: { value: "second" } });
    });
    await resolve(pending("/threads/A/messages", "POST"), {});
    await settleRefresh();

    expect(screen.getByPlaceholderText(REPLY)).toHaveValue("second");
  });

  it("GUILT (M5a): a channel added by a refetch keeps the user's choice; a removed one falls back", async () => {
    await openA(["whatsapp", "email"]);
    await act(async () => {
      fireEvent.change(screen.getByRole("combobox"), {
        target: { value: "email" },
      });
    });
    await click("Resolve");
    await resolve(pending("/threads/A", "PATCH"), {});
    await settleRefresh(["whatsapp", "email", "sms"]);
    await send("one");
    expect(JSON.parse(posts()[0].init?.body ?? "{}").channel).toBe("email");
    await resolve(pending("/threads/A/messages", "POST"), {});
    await settleRefresh(["whatsapp", "email", "sms"]);

    await click("Resolve");
    await resolve(pending("/threads/A", "PATCH"), {});
    await settleRefresh(["whatsapp"]);
    await send("two");
    expect(JSON.parse(posts()[1].init?.body ?? "{}").channel).toBe("whatsapp");
  });

  it("GUILT (M9): the Send button is disabled while a send is pending", async () => {
    await openA();
    await send("pending");
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("GUILT (M6b): the list refresh after a status update and after an assign uses the current filters", async () => {
    await openA();
    await click("Resolve");
    const patch = pending("/threads/A", "PATCH");
    await act(async () => {
      fireEvent.change(screen.getByLabelText("search"), {
        target: { value: "newer" },
      });
    });
    await resolve(pending("search=newer"), { threads: [], total: 0 });
    await resolve(patch, {});
    await resolve(pending("/threads/A?"), detail("A", "Client A"));
    expect(pending("/api/omnichannel/threads?").url).toContain("search=newer");
    await resolve(pending("/api/omnichannel/threads?"), {
      threads: [],
      total: 0,
    });

    await click("assign me");
    const assign = pending("/threads/A/assign", "POST");
    await act(async () => {
      fireEvent.change(screen.getByLabelText("search"), {
        target: { value: "latest" },
      });
    });
    await resolve(pending("search=latest"), { threads: [], total: 0 });
    await resolve(assign, {});
    await resolve(pending("/threads/A?"), detail("A", "Client A"));
    expect(pending("/api/omnichannel/threads?").url).toContain("search=latest");
  });

  it("GUILT (F1): a send that fails after switching away raises a page alert and comes back on reopen", async () => {
    await openA(["whatsapp", "email"]);
    await click("Internal Note");
    await send("lost note", NOTE);
    const post = pending("/threads/A/messages", "POST");
    await click("pick B");
    await resolve(pending("/threads/B?"), detail("B", "Client B"));
    await reject(post);

    expect(screen.getByRole("alert")).toHaveTextContent(
      "A message was not sent.",
    );

    await click("pick A");
    await resolve(
      pending("/threads/A?"),
      detail("A", "Client A", ["whatsapp", "email"]),
    );
    expect(screen.getByPlaceholderText(NOTE)).toHaveValue("lost note");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Not sent. Your text is kept.",
    );
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });

  it("GUILT (F1b): the failed channel is restored too", async () => {
    await openA(["whatsapp", "email"]);
    await act(async () => {
      fireEvent.change(screen.getByRole("combobox"), {
        target: { value: "email" },
      });
    });
    await send("via email");
    const post = pending("/threads/A/messages", "POST");
    await click("pick B");
    await resolve(pending("/threads/B?"), detail("B", "Client B"));
    await reject(post);
    await click("pick A");
    await resolve(
      pending("/threads/A?"),
      detail("A", "Client A", ["whatsapp", "email"]),
    );
    expect(screen.getByRole("combobox")).toHaveValue("email");
    expect(screen.getByPlaceholderText(REPLY)).toHaveValue("via email");
  });

  it("GUILT (N1): the composer is free as soon as the POST succeeds, while the refresh is pending", async () => {
    await openA();
    await send("quick");
    await resolve(pending("/threads/A/messages", "POST"), {});

    expect(pending("/threads/A?")).toBeTruthy();
    expect(screen.getByPlaceholderText(REPLY)).toHaveValue("");
    await act(async () => {
      fireEvent.change(screen.getByPlaceholderText(REPLY), {
        target: { value: "next" },
      });
    });
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("GUILT (N2): text appended while the send is pending leaves only the appended part", async () => {
    await openA();
    await send("first");
    await act(async () => {
      fireEvent.change(screen.getByPlaceholderText(REPLY), {
        target: { value: "first and more" },
      });
    });
    await resolve(pending("/threads/A/messages", "POST"), {});
    await settleRefresh();

    expect(screen.getByPlaceholderText(REPLY)).toHaveValue("and more");
  });

  it("GUILT (F1c): a send that fails after switching away and back is restored into the open composer", async () => {
    await openA(["whatsapp", "email"]);
    await click("Internal Note");
    await send("back again", NOTE);
    const post = pending("/threads/A/messages", "POST");
    await click("pick B");
    await resolve(pending("/threads/B?"), detail("B", "Client B"));
    await click("pick A");
    await resolve(
      pending("/threads/A?"),
      detail("A", "Client A", ["whatsapp", "email"]),
    );
    expect(screen.getByPlaceholderText(REPLY)).toHaveValue("");
    await reject(post);

    expect(screen.getByPlaceholderText(NOTE)).toHaveValue("back again");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Not sent. Your text is kept.",
    );
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });
});
