import {
  focusManager,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ClientMessage } from "@/lib/api/crm/crm.types";
import { useClientMessageCount } from "./useClientMessageCount";

const { getClientMessages, session } = vi.hoisted(() => ({
  getClientMessages: vi.fn(),
  session: { sub: "u-1" as string | null },
}));
vi.mock("@/lib/api", () => ({ api: { crm: { getClientMessages } } }));
vi.mock("@/lib/auth/session-identity", () => ({
  useSessionIdentity: () => session.sub && { sub: session.sub, epoch: 0 },
}));

const message = (over: Partial<ClientMessage>) =>
  ({ mine: true, state: "ready", to: "a@example.test", ...over }) as object;

const Count = () => <output>{useClientMessageCount()}</output>;

function show() {
  // As the app's own.
  const client = new QueryClient({
    defaultOptions: { queries: { refetchOnWindowFocus: false } },
  });
  const page = () => (
    <QueryClientProvider client={client}>
      <Count />
    </QueryClientProvider>
  );
  const view = render(page());
  return {
    again: () => act(() => client.refetchQueries()),
    rerender: () => view.rerender(page()),
  };
}
const number = () => screen.getByRole("status").textContent;

beforeEach(() => {
  vi.clearAllMocks();
  session.sub = "u-1";
});

describe("the number beside Messages", () => {
  it("counts the person's own messages that need them", async () => {
    getClientMessages.mockResolvedValue({
      messages: [
        message({}),
        message({ state: "check", to: null }),
        message({ to: null }),
        message({ state: "sending" }),
        message({ mine: false }),
      ],
    });
    show();
    await waitFor(() => expect(number()).toBe("2"));
    expect(getClientMessages).toHaveBeenCalledExactlyOnceWith("u-1");
  });

  it.each([
    ["no answer", () => Promise.reject(new Error("down"))],
    ["nothing", () => Promise.resolve(null)],
    ["another shape", () => Promise.resolve({ success: true, data: {} })],
    ["a list of nothing", () => Promise.resolve({ messages: [null] })],
  ])("breaks no menu when it gets %s", async (_, answer) => {
    getClientMessages.mockImplementation(answer);
    const { again } = show();
    await again();
    expect(number()).toBe("0");
  });

  it("asks again when the person comes back to the tab", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      getClientMessages.mockResolvedValue({ messages: [message({})] });
      show();
      await waitFor(() => expect(number()).toBe("1"));
      getClientMessages.mockResolvedValue({ messages: [] });
      act(() => focusManager.setFocused(false));
      await act(() => vi.advanceTimersByTimeAsync(60 * 60_000));
      expect(number()).toBe("1");
      act(() => focusManager.setFocused(true));
      await waitFor(() => expect(number()).toBe("0"));
    } finally {
      focusManager.setFocused(undefined);
      vi.useRealTimers();
    }
  });

  it("asks nothing when nobody is signed in, and shows nobody the number of another", async () => {
    getClientMessages.mockResolvedValue({ messages: [message({})] });
    const { rerender } = show();
    await waitFor(() => expect(number()).toBe("1"));
    session.sub = null;
    rerender();
    expect(number()).toBe("0");
    expect(getClientMessages).toHaveBeenCalledOnce();
    session.sub = "u-2";
    getClientMessages.mockReturnValue(new Promise(() => {}));
    rerender();
    expect(number()).toBe("0");
  });
});
