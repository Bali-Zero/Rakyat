import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { ClientDocument, ClientProfile } from "@/lib/api/crm/crm.types";
import { PassportCard } from "./PassportCard";

vi.mock("@/lib/api", () => ({
  api: { crm: { rereadPassports: vi.fn() }, post: vi.fn(), request: vi.fn() },
}));
vi.mock("sonner", () => ({
  toast: { success: vi.fn(), warning: vi.fn(), error: vi.fn() },
}));

const BUTTON = { name: "Baca ulang" };
const client = { id: 42, full_name: "Test Client" } as ClientProfile["client"];
const passport = (over: Partial<ClientDocument> = {}): ClientDocument => ({
  id: 7,
  client_id: 42,
  document_type: "passport",
  file_name: "passport.jpg",
  ...over,
});

const renderCard = (documents: ClientDocument[]) => {
  const onRefresh = vi.fn().mockResolvedValue(undefined);
  render(
    <PassportCard
      client={client}
      documents={documents}
      formatDate={(value) => value}
      onRefresh={onRefresh}
      clientId={42}
    />,
  );
  return onRefresh;
};

const click = () =>
  act(async () => {
    fireEvent.click(screen.getByRole("button", BUTTON));
  });

describe("PassportCard — reading a passport again", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it("offers no button for a passport that did not stop on the reader", () => {
    renderCard([passport()]);
    expect(screen.queryByRole("button", BUTTON)).toBeNull();
  });

  it("offers it when an older passport is the one that stopped", () => {
    renderCard([
      passport({ id: 9, created_at: "2026-12-24T00:00:00Z" }),
      passport({ created_at: "2026-12-16T00:00:00Z", passport_reread: true }),
    ]);
    expect(screen.getByRole("button", BUTTON)).toBeEnabled();
  });

  it("queues the passport, waits past a retry, then reloads the card", async () => {
    vi.mocked(api.crm.rereadPassports).mockResolvedValue({ queued: 1 });
    vi.mocked(api.request).mockResolvedValue({ pending_ocr: 1 });
    const onRefresh = renderCard([passport({ passport_reread: true })]);

    await click();
    expect(api.crm.rereadPassports).toHaveBeenCalledExactlyOnceWith(42);
    expect(screen.queryByRole("button", BUTTON)).toBeNull();
    expect(screen.getByRole("status")).toBeInTheDocument();

    await act(() => vi.advanceTimersByTimeAsync(100_000));
    expect(onRefresh).not.toHaveBeenCalled();

    vi.mocked(api.request).mockResolvedValue({ pending_ocr: 0 });
    await act(() => vi.advanceTimersByTimeAsync(5_000));
    expect(onRefresh).toHaveBeenCalledOnce();
  });

  it("says so and reloads when nothing was waiting any more", async () => {
    vi.mocked(api.crm.rereadPassports).mockResolvedValue({ queued: 0 });
    const onRefresh = renderCard([passport({ passport_reread: true })]);
    await click();
    expect(toast.warning).toHaveBeenCalledOnce();
    expect(toast.success).not.toHaveBeenCalled();
    expect(onRefresh).toHaveBeenCalledOnce();
  });

  it("keeps the button when the request is refused", async () => {
    vi.mocked(api.crm.rereadPassports).mockRejectedValue(new Error("403"));
    renderCard([passport({ passport_reread: true })]);
    await click();
    expect(toast.error).toHaveBeenCalledOnce();
    expect(screen.getByRole("button", BUTTON)).toBeEnabled();
  });
});
