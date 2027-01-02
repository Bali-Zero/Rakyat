import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PrivacySettings } from "./PrivacySettings";

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api: {
    get,
    post: vi.fn(),
    getUserProfile: () => ({ id: "u-1" }),
    getPortalImpersonation: () => null,
  },
}));

const show = () =>
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <PrivacySettings />
    </QueryClientProvider>,
  );

describe("PrivacySettings", () => {
  beforeEach(() => get.mockReset());

  it("lets the client send a request from here, with no e-mail to write", async () => {
    get.mockResolvedValue({ items: [] });
    show();
    expect(
      screen.getByRole("button", { name: "Send the request" }),
    ).toBeInTheDocument();
    expect(document.querySelector('a[href^="mailto:"]')).toBeNull();
    expect(screen.queryByText("Your requests")).toBeNull();
  });

  it("shows what became of the requests already sent", async () => {
    get.mockResolvedValue({
      items: [
        {
          reference: "DR-7K3M9QXA",
          kind: "copy",
          status: "in_progress",
          received_at: "2027-01-16T04:30:00+00:00",
          due_at: "2027-01-19T04:30:00+00:00",
          closed_at: null,
        },
      ],
    });
    show();
    expect(await screen.findByText("Your requests")).toBeInTheDocument();
    expect(
      screen.getByText(
        /DR-7K3M9QXA · In progress · we answer by 19 January 2027/,
      ),
    ).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith("/api/portal/privacy-requests");
  });
});
