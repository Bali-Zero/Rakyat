import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mockUpload = vi.fn();
const mockReset = vi.fn();
const mockRetry = vi.fn();
let mockState: { status: string; [k: string]: unknown } = { status: "idle" };
let mockCanRetry = false;

vi.mock("@/hooks/useVaultUpload", () => ({
  useVaultUpload: () => ({
    state: mockState,
    upload: mockUpload,
    reset: mockReset,
    retry: mockRetry,
    canRetry: mockCanRetry,
  }),
}));

const mockShrink = vi.fn();
vi.mock("@/lib/vault/shrinkImage", async (importOriginal) => {
  const actual =
    await importOriginal<typeof import("@/lib/vault/shrinkImage")>();
  return {
    ...actual,
    shrinkImage: (...args: unknown[]) => mockShrink(...args),
  };
});

import { QuickUploadSheet } from "./QuickUploadSheet";

function renderSheet(props?: Partial<React.ComponentProps<typeof QuickUploadSheet>>) {
  const queryClient = new QueryClient();
  const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");
  const onClose = vi.fn();
  const onUploaded = vi.fn();
  const utils = render(
    <QueryClientProvider client={queryClient}>
      <QuickUploadSheet
        open={true}
        practiceId={1791}
        documentType="passport"
        documentLabel="Passport copy"
        onClose={onClose}
        onUploaded={onUploaded}
        {...props}
      />
    </QueryClientProvider>,
  );
  return { ...utils, invalidateSpy, onClose, onUploaded };
}

describe("QuickUploadSheet", () => {
  beforeEach(() => {
    mockUpload.mockReset();
    mockReset.mockReset();
    mockRetry.mockReset();
    mockShrink.mockReset();
    mockState = { status: "idle" };
    mockCanRetry = false;
  });

  it("renders accessible dialog with camera + file buttons and vault fallback", () => {
    renderSheet();
    const dialog = screen.getByRole("dialog", { name: "Passport copy" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(screen.getByRole("button", { name: "Take photo" }).className).toContain(
      "min-h-12",
    );
    expect(
      screen.getByRole("button", { name: "Choose file or PDF" }).className,
    ).toContain("min-h-12");
    expect(screen.getByLabelText("Take photo")).toHaveAttribute(
      "capture",
      "environment",
    );
    expect(
      screen.getByRole("link", { name: "Open full Vault" }),
    ).toHaveAttribute("href", "/portal/vault?practice=1791&type=passport");
  });

  it("shows Optimizing photo while shrinking webp/oversized photos and uploads the result", async () => {
    let resolveShrink!: (value: File | null) => void;
    mockShrink.mockReturnValue(
      new Promise<File | null>((resolve) => {
        resolveShrink = resolve;
      }),
    );

    renderSheet();
    const input = screen.getByLabelText("Take photo") as HTMLInputElement;
    const raw = new File([new Uint8Array(128)], "passport.webp", {
      type: "image/webp",
    });
    Object.defineProperty(input, "files", { value: [raw] });
    fireEvent.change(input);

    expect(screen.getByRole("status")).toHaveTextContent("Optimizing photo…");

    const shrunk = new File([new Uint8Array(64)], "passport.jpg", {
      type: "image/jpeg",
    });
    resolveShrink(shrunk);

    await waitFor(() => expect(mockUpload).toHaveBeenCalledTimes(1));
    expect(mockUpload).toHaveBeenCalledWith(shrunk, {
      practiceId: 1791,
      documentType: "passport",
    });
  });

  it("shows Document received and invalidates portal queries on completion", async () => {
    mockState = {
      status: "done",
      file: { id: 1, name: "passport.jpg" },
    };
    const { invalidateSpy, onUploaded } = renderSheet();

    expect(screen.getByRole("status")).toHaveTextContent(
      "Document received ✓ — passport.jpg",
    );
    await waitFor(() => expect(onUploaded).toHaveBeenCalledTimes(1));
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: ["portal", "dashboard"],
    });
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: ["portal", "matters"],
    });
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: ["portal", "documents"],
    });
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: ["portal", "timeline"],
    });
  });

  it("closes on Escape when idle, and stays open on Escape while uploading", () => {
    const { onClose, unmount } = renderSheet();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
    unmount();

    mockState = { status: "uploading", progress: 45 };
    const busy = renderSheet();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(busy.onClose).not.toHaveBeenCalled();

    const vaultLink = screen.getByRole("link", { name: "Open full Vault" });
    expect(vaultLink).toHaveAttribute("aria-disabled", "true");
    const clickEvent = new MouseEvent("click", {
      bubbles: true,
      cancelable: true,
    });
    vaultLink.dispatchEvent(clickEvent);
    expect(clickEvent.defaultPrevented).toBe(true);
    expect(busy.onClose).not.toHaveBeenCalled();
  });

  it("moves focus into the dialog on open and restores it on close", () => {
    const trigger = document.createElement("button");
    trigger.textContent = "Trigger";
    document.body.appendChild(trigger);
    trigger.focus();

    const { unmount } = renderSheet();
    expect(
      screen.getByRole("button", { name: "Close upload sheet" }),
    ).toHaveFocus();

    unmount();
    expect(trigger).toHaveFocus();
    trigger.remove();
  });
});
