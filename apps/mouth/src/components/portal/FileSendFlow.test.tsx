import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  act,
} from "@testing-library/react";
import React from "react";
import { MAX_SIZE_BYTES } from "@/lib/vault/uploadLimits";

type MockState =
  | { status: "idle" }
  | { status: "uploading"; progress: number }
  | { status: "done"; file: unknown }
  | { status: "error"; message: string; httpStatus?: number };

const hook = vi.hoisted(() => ({
  state: { status: "idle" } as MockState,
  upload: vi.fn(),
  reset: vi.fn(),
  retry: vi.fn(),
  canRetry: true,
}));

const listMatters = vi.hoisted(() => vi.fn());
const getDocuments = vi.hoisted(() => vi.fn());

vi.mock("@/hooks/useVaultUpload", () => ({
  useVaultUpload: () => ({
    state: hook.state,
    upload: hook.upload,
    reset: hook.reset,
    retry: hook.retry,
    canRetry: hook.canRetry,
  }),
}));

vi.mock("@/lib/api", () => ({
  api: { portal: { listMatters, getDocuments } },
}));

import FileSendFlow, { isAmbiguousFailure, uploadPhase } from "./FileSendFlow";

function pickFile(file: File) {
  fireEvent.change(screen.getByTestId("chat-attach-input"), {
    target: { files: [file] },
  });
}

const pdf = () =>
  new File(["%PDF"], "passport.pdf", { type: "application/pdf" });

beforeEach(() => {
  hook.state = { status: "idle" };
  hook.upload.mockReset();
  hook.reset.mockReset();
  hook.retry.mockReset();
  hook.canRetry = true;
  listMatters.mockReset();
  listMatters.mockResolvedValue({
    matters: [{ id: 7, status: "on_process", title: "Current service" }],
  });
  getDocuments.mockReset();
  getDocuments.mockResolvedValue([]);
});

describe("FileSendFlow", () => {
  it("stays closed until a file is picked", async () => {
    render(<FileSendFlow practiceId={7} onSubmitMessage={vi.fn()} />);
    expect(screen.queryByTestId("file-send-flow")).toBeNull();
    await act(async () => {
      pickFile(pdf());
    });
    expect(screen.getByTestId("file-send-flow")).toBeTruthy();
    expect(screen.getByText("passport.pdf")).toBeTruthy();
  });

  it("with an active thread: skips the service step, uploads with the thread id, posts one bubble, closes", async () => {
    const onSubmit = vi.fn();
    const { rerender } = render(
      <FileSendFlow practiceId={7} onSubmitMessage={onSubmit} />,
    );
    await act(async () => {
      pickFile(pdf());
    });

    expect(screen.getByTestId("step-indicator").textContent).toContain("1 / 2");
    fireEvent.click(screen.getByRole("button", { name: /Passport/ }));
    expect(screen.getByTestId("step-note")).toBeTruthy();
    expect(screen.queryByTestId("step-matter")).toBeNull();
    expect(listMatters).toHaveBeenCalledTimes(1);

    fireEvent.change(screen.getByPlaceholderText(/Passport for KITAS/), {
      target: { value: "  for KITAS  " },
    });
    fireEvent.click(screen.getByTestId("flow-next"));

    expect(hook.upload).toHaveBeenCalledTimes(1);
    expect(hook.upload).toHaveBeenCalledWith(expect.any(File), {
      documentType: "passport",
      practiceId: 7,
      purpose: "for KITAS",
    });
    expect(onSubmit).not.toHaveBeenCalled();

    hook.state = { status: "done", file: {} };
    rerender(<FileSendFlow practiceId={7} onSubmitMessage={onSubmit} />);

    await waitFor(() =>
      expect(screen.queryByTestId("file-send-flow")).toBeNull(),
    );
    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith(
      "📎 Passport: passport.pdf\nfor KITAS\n(Saved to Vault)",
      7,
    );
    expect(hook.reset).toHaveBeenCalled();
  });

  it("without a thread and several services: asks which service and uploads with that one", async () => {
    listMatters.mockResolvedValue({
      matters: [
        { id: 11, title: "KITAS renewal" },
        { id: 12, title: "PT PMA setup" },
      ],
    });
    render(<FileSendFlow onSubmitMessage={vi.fn()} />);
    await act(async () => {
      pickFile(pdf());
    });
    await screen.findByText(/1 \/ 3/);

    fireEvent.click(screen.getByRole("button", { name: /Bank Statement/ }));
    expect(screen.getByTestId("step-matter")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "PT PMA setup" }));
    expect(screen.getByTestId("step-note")).toBeTruthy();
    fireEvent.click(screen.getByTestId("flow-next"));

    expect(hook.upload).toHaveBeenCalledWith(expect.any(File), {
      documentType: "bank_statement",
      practiceId: 12,
      purpose: null,
    });
  });

  it("without a thread and one service: picks it and skips the service step", async () => {
    listMatters.mockResolvedValue({
      matters: [{ id: 11, title: "KITAS renewal" }],
    });
    render(<FileSendFlow onSubmitMessage={vi.fn()} />);
    await act(async () => {
      pickFile(pdf());
    });
    await waitFor(() => expect(listMatters).toHaveBeenCalled());

    fireEvent.click(screen.getByRole("button", { name: /Photo/ }));
    expect(screen.getByTestId("step-note")).toBeTruthy();
    fireEvent.click(screen.getByTestId("flow-next"));
    await waitFor(() =>
      expect(hook.upload).toHaveBeenCalledWith(expect.any(File), {
        documentType: "photo",
        practiceId: 11,
        purpose: null,
      }),
    );
  });

  it("blocks a non-image file over the size limit", async () => {
    render(<FileSendFlow practiceId={7} onSubmitMessage={vi.fn()} />);
    const big = new File(["x"], "big.pdf", { type: "application/pdf" });
    Object.defineProperty(big, "size", { value: MAX_SIZE_BYTES + 1 });
    await act(async () => {
      pickFile(big);
    });

    expect(screen.getByText(/File too large/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Passport/ }));
    expect(screen.getByTestId("step-type")).toBeTruthy();
    expect(
      (screen.getByTestId("flow-next") as HTMLButtonElement).disabled,
    ).toBe(true);
    expect(hook.upload).not.toHaveBeenCalled();
  });

  it("lets an oversize image through (the hook shrinks it)", async () => {
    render(<FileSendFlow practiceId={7} onSubmitMessage={vi.fn()} />);
    const img = new File(["x"], "scan.jpg", { type: "image/jpeg" });
    Object.defineProperty(img, "size", { value: MAX_SIZE_BYTES + 1 });
    await act(async () => {
      pickFile(img);
    });
    expect(screen.queryByText(/File too large/)).toBeNull();
  });

  it("'Other' stays on the type step; Next is disabled until a type is chosen", async () => {
    render(<FileSendFlow practiceId={7} onSubmitMessage={vi.fn()} />);
    await act(async () => {
      pickFile(pdf());
    });
    expect(
      (screen.getByTestId("flow-next") as HTMLButtonElement).disabled,
    ).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: /Other/ }));
    expect(screen.getByTestId("step-type")).toBeTruthy();
    expect(
      (screen.getByTestId("flow-next") as HTMLButtonElement).disabled,
    ).toBe(false);
  });

  it("shows the upload error with Retry and does not post a bubble", async () => {
    const onSubmit = vi.fn();
    const { rerender } = render(
      <FileSendFlow practiceId={7} onSubmitMessage={onSubmit} />,
    );
    await act(async () => {
      pickFile(pdf());
    });
    fireEvent.click(screen.getByRole("button", { name: /Passport/ }));
    fireEvent.click(screen.getByTestId("flow-next"));

    hook.state = { status: "error", message: "Network error" };
    rerender(<FileSendFlow practiceId={7} onSubmitMessage={onSubmit} />);

    expect(screen.getByTestId("upload-error").textContent).toBe(
      "Network error",
    );
    fireEvent.click(screen.getByTestId("flow-retry"));
    expect(hook.retry).toHaveBeenCalledTimes(1);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("Escape closes the flow before sending", async () => {
    render(<FileSendFlow practiceId={7} onSubmitMessage={vi.fn()} />);
    await act(async () => {
      pickFile(pdf());
    });
    fireEvent.keyDown(screen.getByTestId("file-send-flow"), { key: "Escape" });
    expect(screen.queryByTestId("file-send-flow")).toBeNull();
    expect(hook.upload).not.toHaveBeenCalled();
  });

  it("upload phases: preparing, uploading with a number, then saving after the bytes are out", () => {
    expect(uploadPhase("idle", 0)).toBe("preparing");
    expect(uploadPhase("validating", 0)).toBe("preparing");
    expect(uploadPhase("uploading", 42)).toBe("uploading");
    expect(uploadPhase("uploading", 100)).toBe("saving");
    expect(uploadPhase("done", 100)).toBe("done");
    expect(uploadPhase("error", 30)).toBe("error");
  });

  it("shows a progress bar with a value while uploading, and a moving step once the server is saving", async () => {
    const { rerender } = render(
      <FileSendFlow practiceId={7} onSubmitMessage={vi.fn()} />,
    );
    await act(async () => {
      pickFile(pdf());
    });
    fireEvent.click(screen.getByRole("button", { name: /Passport/ }));
    fireEvent.click(screen.getByTestId("flow-next"));

    hook.state = { status: "uploading", progress: 40 };
    rerender(<FileSendFlow practiceId={7} onSubmitMessage={vi.fn()} />);
    const bar = screen.getByRole("progressbar");
    expect(bar.getAttribute("aria-valuenow")).toBe("40");
    expect(screen.getByTestId("upload-progress").dataset.phase).toBe(
      "uploading",
    );
    expect(screen.getByTestId("upload-bytes")).toBeTruthy();

    hook.state = { status: "uploading", progress: 100 };
    rerender(<FileSendFlow practiceId={7} onSubmitMessage={vi.fn()} />);
    expect(screen.getByTestId("upload-progress").dataset.phase).toBe("saving");
    expect(
      screen.getByRole("progressbar").getAttribute("aria-valuenow"),
    ).toBeNull();
    const steps = screen.getByTestId("upload-steps").querySelectorAll("li");
    expect(Array.from(steps).map((li) => li.dataset.state)).toEqual([
      "done",
      "done",
      "active",
    ]);
    // Still working: the flow cannot be closed mid-save.
    expect(
      (screen.getByRole("button", { name: "Close" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
  });

  it("shows elapsed seconds when the upload takes a while", async () => {
    vi.useFakeTimers();
    try {
      const { rerender } = render(
        <FileSendFlow practiceId={7} onSubmitMessage={vi.fn()} />,
      );
      await act(async () => {
        pickFile(pdf());
      });
      fireEvent.click(screen.getByRole("button", { name: /Passport/ }));
      fireEvent.click(screen.getByTestId("flow-next"));
      hook.state = { status: "uploading", progress: 100 };
      rerender(<FileSendFlow practiceId={7} onSubmitMessage={vi.fn()} />);
      expect(screen.queryByTestId("upload-elapsed")).toBeNull();
      act(() => {
        vi.advanceTimersByTime(4000);
      });
      expect(screen.getByTestId("upload-elapsed")).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("treats only unanswered, 5xx, 409 and unreadable 2xx errors as maybe-saved", () => {
    const err = (httpStatus?: number) => ({
      status: "error" as const,
      message: "x",
      httpStatus,
    });
    expect(isAmbiguousFailure(err(undefined))).toBe(true);
    expect(isAmbiguousFailure(err(502))).toBe(true);
    expect(isAmbiguousFailure(err(409))).toBe(true);
    expect(isAmbiguousFailure(err(200))).toBe(true);
    expect(isAmbiguousFailure(err(415))).toBe(false);
    expect(isAmbiguousFailure(err(413))).toBe(false);
  });

  it("posts the bubble when the upload answer is lost but the Vault has the file", async () => {
    const onSubmit = vi.fn();
    const { rerender } = render(
      <FileSendFlow practiceId={7} onSubmitMessage={onSubmit} />,
    );
    await act(async () => {
      pickFile(pdf());
    });
    fireEvent.click(screen.getByRole("button", { name: /Passport/ }));
    fireEvent.click(screen.getByTestId("flow-next"));

    getDocuments.mockResolvedValue([
      {
        id: 1,
        name: "old.pdf",
        type: "passport",
        uploadDate: "2020-01-01T00:00:00Z",
      },
      {
        id: 2,
        name: "passport.pdf",
        type: "passport",
        uploadDate: new Date().toISOString(),
      },
    ]);
    hook.state = {
      status: "error",
      message: "Upload failed (504)",
      httpStatus: 504,
    };
    rerender(<FileSendFlow practiceId={7} onSubmitMessage={onSubmit} />);

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(getDocuments).toHaveBeenCalledWith("passport");
    expect(onSubmit.mock.calls[0][0]).toContain("passport.pdf");
    await waitFor(() =>
      expect(screen.queryByTestId("file-send-flow")).toBeNull(),
    );
  });

  it("does not look in the Vault on a real refusal", async () => {
    const onSubmit = vi.fn();
    const { rerender } = render(
      <FileSendFlow practiceId={7} onSubmitMessage={onSubmit} />,
    );
    await act(async () => {
      pickFile(pdf());
    });
    fireEvent.click(screen.getByRole("button", { name: /Passport/ }));
    fireEvent.click(screen.getByTestId("flow-next"));
    hook.state = { status: "error", message: "Unsupported", httpStatus: 415 };
    rerender(<FileSendFlow practiceId={7} onSubmitMessage={onSubmit} />);
    expect(getDocuments).not.toHaveBeenCalled();
    expect(onSubmit).not.toHaveBeenCalled();
  });
});

describe("attachment destinations", () => {
  const closed = {
    id: 19,
    title: "Finished visa",
    status: "on_process",
    voa_stage: "delivered",
  };
  const active = { id: 23, title: "Current visa", status: "waiting_documents" };

  it.each(["delivered", "rejected", "refunded", "completed"])(
    "keeps general chat usable with only a %s case",
    async (stage) => {
      const matter =
        stage === "completed"
          ? { id: 19, status: "completed" }
          : { ...closed, voa_stage: stage };
      listMatters.mockResolvedValue({ matters: [matter] });
      render(<FileSendFlow onSubmitMessage={vi.fn()} />);
      await act(async () => {
        pickFile(pdf());
      });
      fireEvent.click(screen.getByRole("button", { name: /Photo/ }));
      fireEvent.click(screen.getByTestId("flow-next"));
      expect(hook.upload).toHaveBeenCalledWith(
        expect.any(File),
        expect.objectContaining({ practiceId: null }),
      );
    },
  );

  it("never auto-selects a previous case when reopening the picker", async () => {
    listMatters
      .mockResolvedValueOnce({ matters: [active] })
      .mockResolvedValueOnce({ matters: [closed] });
    render(<FileSendFlow onSubmitMessage={vi.fn()} />);
    await act(async () => {
      pickFile(pdf());
    });
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await act(async () => {
      pickFile(pdf());
    });
    fireEvent.click(screen.getByRole("button", { name: /Photo/ }));
    fireEvent.click(screen.getByTestId("flow-next"));
    expect(hook.upload).toHaveBeenCalledWith(
      expect.any(File),
      expect.objectContaining({ practiceId: null }),
    );
  });

  it("picks the sole active service even when an older visa is still listed", async () => {
    listMatters.mockResolvedValue({ matters: [closed, active] });
    render(<FileSendFlow onSubmitMessage={vi.fn()} />);
    await act(async () => {
      pickFile(pdf());
    });
    fireEvent.click(screen.getByRole("button", { name: /Photo/ }));
    expect(screen.getByTestId("step-note")).toBeTruthy();
    fireEvent.click(screen.getByTestId("flow-next"));
    expect(hook.upload).toHaveBeenCalledWith(
      expect.any(File),
      expect.objectContaining({ practiceId: 23 }),
    );
  });

  it("offers only active destinations when a choice is required", async () => {
    listMatters.mockResolvedValue({
      matters: [
        closed,
        active,
        { ...active, id: 24, title: "New application" },
      ],
    });
    render(<FileSendFlow onSubmitMessage={vi.fn()} />);
    await act(async () => {
      pickFile(pdf());
    });
    fireEvent.click(screen.getByRole("button", { name: /Photo/ }));
    expect(screen.getByTestId("step-matter")).toBeTruthy();
    expect(screen.queryByText("Finished visa")).toBeNull();
    expect(screen.getByText("New application")).toBeTruthy();
    expect(screen.getByText("Current visa")).toBeTruthy();
    expect(hook.upload).not.toHaveBeenCalled();
  });

  it.each([[closed, active], [active]])(
    "never reroutes a closed or missing thread",
    async (...matters) => {
      listMatters.mockResolvedValue({ matters });
      render(<FileSendFlow practiceId={19} onSubmitMessage={vi.fn()} />);
      await act(async () => {
        pickFile(pdf());
      });
      expect(screen.getByRole("alert").textContent).toMatch(
        /“All” in Messages/,
      );
      expect(screen.queryByTestId("step-type")).toBeNull();
      expect(hook.upload).not.toHaveBeenCalled();
    },
  );

  it("waits for the service list and retries without losing the file", async () => {
    let fail!: (reason: Error) => void;
    listMatters
      .mockReturnValueOnce(
        new Promise((_, reject) => {
          fail = reject;
        }),
      )
      .mockResolvedValueOnce({ matters: [active] });
    render(<FileSendFlow onSubmitMessage={vi.fn()} />);
    pickFile(pdf());
    expect(screen.getByRole("status").textContent).toMatch(/Checking/);
    fireEvent.keyDown(screen.getByTestId("file-send-flow"), { key: "Enter" });
    expect(hook.upload).not.toHaveBeenCalled();
    await act(async () => {
      fail(new Error("Offline"));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    });
    expect(screen.getByText("passport.pdf")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Photo/ }));
    fireEvent.click(screen.getByTestId("flow-next"));
    expect(hook.upload).toHaveBeenCalledWith(
      expect.any(File),
      expect.objectContaining({ practiceId: 23 }),
    );
  });
});

it("recovers from a stuck lookup and ignores the late answer", async () => {
  vi.useFakeTimers();
  try {
    let finish!: (value: unknown) => void;
    listMatters
      .mockReturnValueOnce(
        new Promise((resolve) => {
          finish = resolve;
        }),
      )
      .mockResolvedValueOnce({ matters: [{ id: 8, status: "on_process" }] });
    render(<FileSendFlow onSubmitMessage={vi.fn()} />);
    pickFile(pdf());
    await act(async () => {
      vi.advanceTimersByTime(3500);
    });
    expect(hook.upload).not.toHaveBeenCalled();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    });
    await act(async () => {
      finish({ matters: [{ id: 9, status: "on_process" }] });
    });
    fireEvent.click(screen.getByRole("button", { name: /Photo/ }));
    fireEvent.click(screen.getByTestId("flow-next"));
    expect(hook.upload).toHaveBeenCalledWith(
      expect.any(File),
      expect.objectContaining({ practiceId: 8 }),
    );
  } finally {
    vi.useRealTimers();
  }
});

it("keeps a selected file in its original conversation", async () => {
  const bubble = vi.fn();
  const { rerender } = render(
    <FileSendFlow practiceId={7} onSubmitMessage={bubble} />,
  );
  await act(async () => {
    pickFile(pdf());
  });
  fireEvent.click(screen.getByRole("button", { name: /Photo/ }));
  rerender(<FileSendFlow practiceId={8} onSubmitMessage={bubble} />);
  expect(screen.getByRole("alert").textContent).toMatch(/conversation changed/);
  fireEvent.keyDown(screen.getByTestId("file-send-flow"), { key: "Enter" });
  expect(hook.upload).not.toHaveBeenCalled();
  expect(bubble).not.toHaveBeenCalled();
});
