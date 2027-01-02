import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { usePrivacyRequestCount } from "./usePrivacyRequestCount";

const { get, session } = vi.hoisted(() => ({
  get: vi.fn(),
  session: { sub: "u-1" as string | null },
}));
vi.mock("@/lib/api", () => ({ api: { get } }));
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
  get.mockReset();
  session.sub = "u-1";
});

describe("the number beside Data requests", () => {
  it("counts the open requests", async () => {
    get.mockResolvedValue({ open: 2, late: 1 });
    show();
    await waitFor(() => expect(number()).toBe("2"));
    expect(get).toHaveBeenCalledExactlyOnceWith(
      "/api/crm/privacy-requests/count",
    );
  });

  it("breaks no menu when the server has no such number", async () => {
    get.mockRejectedValue(new Error("404"));
    show();
    await waitFor(() => expect(get).toHaveBeenCalledOnce());
    expect(number()).toBe("0");
  });

  it("asks nothing when nobody is signed in, and shows nobody the number of another", async () => {
    get.mockResolvedValue({ open: 2, late: 0 });
    const again = show();
    await waitFor(() => expect(number()).toBe("2"));
    session.sub = null;
    again();
    expect(number()).toBe("0");
    expect(get).toHaveBeenCalledOnce();
    session.sub = "u-2";
    get.mockReturnValue(new Promise(() => {}));
    again();
    expect(number()).toBe("0");
  });
});
