import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { usePrivacyRequestCount } from "./usePrivacyRequestCount";

const { ask, session } = vi.hoisted(() => ({
  ask: vi.fn(),
  session: { sub: "u-1" as string | null },
}));
vi.mock("@/lib/crm/privacy-requests", () => ({
  PRIVACY_REQUESTS: ["crm", "privacy-requests"],
  askPrivacyRequests: ask,
}));
vi.mock("@/lib/auth/session-identity", () => ({
  useSessionIdentity: () => session.sub && { sub: session.sub, epoch: 0 },
}));

const Count = () => <output>{usePrivacyRequestCount()}</output>;
function show() {
  const client = new QueryClient();
  const page = () => (
    <QueryClientProvider client={client}>
      <Count />
    </QueryClientProvider>
  );
  const view = render(page());
  return () => view.rerender(page());
}
const number = () => screen.getByRole("status").textContent;

beforeEach(() => {
  ask.mockReset();
  session.sub = "u-1";
});

describe("the number beside Data requests", () => {
  it("counts the open requests", async () => {
    ask.mockResolvedValue({ open: 2, late: 1 });
    show();
    await waitFor(() => expect(number()).toBe("2"));
    expect(ask).toHaveBeenCalledExactlyOnceWith("u-1", "/count");
  });

  it("breaks no menu when the server has no such number", async () => {
    ask.mockRejectedValue(new Error("404"));
    show();
    await waitFor(() => expect(ask).toHaveBeenCalledOnce());
    expect(number()).toBe("0");
  });

  it.each([null, {}])("breaks no menu on an answer of %j", async (answer) => {
    ask.mockResolvedValue(answer);
    show();
    await act(async () => {});
    expect(number()).toBe("0");
  });

  it("asks nothing when nobody is signed in, and shows nobody the number of another", async () => {
    ask.mockResolvedValue({ open: 2, late: 0 });
    const again = show();
    await waitFor(() => expect(number()).toBe("2"));
    session.sub = null;
    again();
    expect(number()).toBe("0");
    expect(ask).toHaveBeenCalledOnce();
    session.sub = "u-2";
    ask.mockReturnValue(new Promise(() => {}));
    again();
    expect(number()).toBe("0");
  });
});
