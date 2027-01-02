import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PrivacySettings } from "./PrivacySettings";

const { get, portal } = vi.hoisted(() => ({
  get: vi.fn(),
  portal: { language: "en", viewedAs: null as number | null },
}));
vi.mock("@/hooks/usePortal", () => ({
  usePortalPreferences: () => ({ data: { language: portal.language } }),
}));
vi.mock("@/lib/api", () => ({
  api: {
    get,
    post: vi.fn(),
    getUserProfile: () => ({ id: "u-1" }),
    getPortalImpersonation: () => portal.viewedAs,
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
  beforeEach(() => {
    get.mockReset();
    portal.language = "en";
    portal.viewedAs = null;
  });

  it("speaks the language the client chose for the portal", async () => {
    portal.language = "it";
    get.mockResolvedValue({ items: [] });
    show();
    expect(
      screen.getByRole("button", { name: "Invia la richiesta" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Fai una richiesta sui tuoi dati" }),
    ).toBeInTheDocument();
  });

  it("offers no form to a colleague who looks at the portal as the client", async () => {
    portal.viewedAs = 101;
    get.mockResolvedValue({ items: [] });
    show();
    expect(
      screen.getByText(/Only the client can send a request/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Send the request" }),
    ).toBeNull();
  });

  it("says when the earlier requests cannot be loaded, and tries again", async () => {
    get.mockRejectedValueOnce(new Error("down"));
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your earlier requests could not be loaded.",
    );
    get.mockResolvedValue({ items: [] });
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });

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
