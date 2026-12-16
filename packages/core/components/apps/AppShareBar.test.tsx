import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, fireEvent, render } from "@testing-library/react";
import { AppShareBar } from "./AppShareBar";

describe("AppShareBar", () => {
  let writeText: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", {
      clipboard: { writeText },
      vibrate: vi.fn(() => true),
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("shows Copied ✓ for 1500 ms and reports a successful copy", async () => {
    vi.useFakeTimers();
    const onShare = vi.fn();
    const { getByRole } = render(
      <AppShareBar
        url="https://example.test/post"
        title="A post"
        onShare={onShare}
      />,
    );

    await act(async () => {
      fireEvent.click(getByRole("button", { name: "Copy link" }));
    });

    expect(getByRole("button", { name: "Copied ✓" })).toBeTruthy();
    expect(onShare).toHaveBeenCalledWith("copy");

    act(() => {
      vi.advanceTimersByTime(1500);
    });

    expect(getByRole("button", { name: "Copy link" })).toBeTruthy();
  });

  it("clears a pending copied timer when unmounted", async () => {
    vi.useFakeTimers();
    const { getByRole, unmount } = render(
      <AppShareBar url="https://example.test/post" title="A post" />,
    );

    await act(async () => {
      fireEvent.click(getByRole("button", { name: "Copy link" }));
    });
    expect(vi.getTimerCount()).toBe(1);

    unmount();

    expect(vi.getTimerCount()).toBe(0);
  });

  it("schedules no timer when unmounted while the copy is pending", async () => {
    vi.useFakeTimers();
    let resolveWrite: () => void = () => {};
    writeText.mockReturnValueOnce(
      new Promise<void>((resolve) => {
        resolveWrite = resolve;
      }),
    );
    const { getByRole, unmount } = render(
      <AppShareBar url="https://example.test/post" title="A post" />,
    );

    fireEvent.click(getByRole("button", { name: "Copy link" }));
    unmount();
    await act(async () => {
      resolveWrite();
    });

    expect(vi.getTimerCount()).toBe(0);
  });

  it("keeps Copied ✓ for 1500 ms after the last copy", async () => {
    vi.useFakeTimers();
    const { getByRole } = render(
      <AppShareBar url="https://example.test/post" title="A post" />,
    );

    await act(async () => {
      fireEvent.click(getByRole("button", { name: "Copy link" }));
    });
    act(() => {
      vi.advanceTimersByTime(500);
    });
    await act(async () => {
      fireEvent.click(getByRole("button", { name: "Copied ✓" }));
    });

    expect(vi.getTimerCount()).toBe(1);

    act(() => {
      vi.advanceTimersByTime(1499);
    });
    expect(getByRole("button", { name: "Copied ✓" })).toBeTruthy();

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(getByRole("button", { name: "Copy link" })).toBeTruthy();
  });

  it("does not show Copied ✓ or schedule a timer when copying is rejected", async () => {
    vi.useFakeTimers();
    writeText.mockRejectedValueOnce(new Error("clipboard denied"));
    const { getByRole, queryByRole } = render(
      <AppShareBar url="https://example.test/post" title="A post" />,
    );

    await act(async () => {
      fireEvent.click(getByRole("button", { name: "Copy link" }));
    });

    expect(queryByRole("button", { name: "Copied ✓" })).toBeNull();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("offers a selectable link with translated instructions when clipboard access fails", async () => {
    writeText.mockRejectedValueOnce(new Error("permission denied"));
    const onShare = vi.fn();
    const { getByRole, findByRole, queryByRole } = render(
      <AppShareBar
        url="https://example.test/start?lang=id"
        title="Cek kelayakan"
        labels={{
          group: "Bagikan",
          copy: "Salin tautan",
          copied: "Tersalin",
          manual: "Salin tautan ini secara manual",
        }}
        onShare={onShare}
      />,
    );
    expect(getByRole("group", { name: "Bagikan" })).toBeTruthy();
    fireEvent.click(getByRole("button", { name: "Salin tautan" }));
    const manual = await findByRole("textbox", {
      name: "Salin tautan ini secara manual",
    });
    expect((manual as HTMLInputElement).value).toBe(
      "https://example.test/start?lang=id",
    );
    expect((manual as HTMLInputElement).readOnly).toBe(true);
    expect(onShare).not.toHaveBeenCalled();
    fireEvent.click(getByRole("button", { name: "Salin tautan" }));
    expect(await findByRole("button", { name: "Tersalin" })).toBeTruthy();
    expect(queryByRole("textbox")).toBeNull();
    expect(onShare).toHaveBeenCalledExactlyOnceWith("copy");
  });

  it("clears the success timer and offers manual copy to callers using default labels", async () => {
    vi.useFakeTimers();
    const { getByRole } = render(
      <AppShareBar url="https://example.test/start" title="Start" />,
    );
    await act(async () => {
      fireEvent.click(getByRole("button", { name: "Copy link" }));
    });
    expect(vi.getTimerCount()).toBe(1);
    writeText.mockRejectedValueOnce(new Error("not available"));
    await act(async () => {
      fireEvent.click(getByRole("button", { name: "Copied ✓" }));
    });
    expect(vi.getTimerCount()).toBe(0);
    expect(getByRole("button", { name: "Copy link" })).toBeTruthy();
    expect(getByRole("textbox", { name: /copy it manually/i })).toBeTruthy();
  });
});
