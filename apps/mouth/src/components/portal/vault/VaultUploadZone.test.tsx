import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

// Mock useVaultUpload — control its returned state per test.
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

import { VaultUploadZone } from "./VaultUploadZone";

function pick(file: File, practiceId?: number) {
  render(<VaultUploadZone practiceId={practiceId} />);
  const input = screen.getByLabelText(
    "Choose file to upload",
  ) as HTMLInputElement;
  Object.defineProperty(input, "files", { value: [file] });
  fireEvent.change(input);
}

function sized(name: string, size: number, type: string): File {
  return new File([new Uint8Array(size)], name, { type });
}

describe("VaultUploadZone — phone photos above the 4 MB platform cap", () => {
  beforeEach(() => {
    mockUpload.mockReset();
    mockShrink.mockReset();
    mockState = { status: "idle" };
  });

  it("re-encodes a 6 MB photo and uploads the smaller file", async () => {
    const smaller = sized("IMG_0001.jpg", 900 * 1024, "image/jpeg");
    mockShrink.mockResolvedValue(smaller);
    pick(sized("IMG_0001.jpg", 6 * 1024 * 1024, "image/jpeg"), 7);

    await waitFor(() => expect(mockUpload).toHaveBeenCalledTimes(1));
    expect(mockShrink.mock.calls[0][1]).toBe(4 * 1024 * 1024);
    expect(mockUpload.mock.calls[0][0]).toBe(smaller);
    expect(mockUpload.mock.calls[0][1]).toEqual({
      practiceId: 7,
      purpose: "",
      documentType: "other",
    });
  });

  it("falls back to the original when the photo cannot be shrunk (upload() then refuses it by size)", async () => {
    const big = sized("IMG_0002.png", 6 * 1024 * 1024, "image/png");
    mockShrink.mockResolvedValue(null);
    pick(big);

    await waitFor(() => expect(mockUpload).toHaveBeenCalledTimes(1));
    expect(mockUpload.mock.calls[0][0]).toBe(big);
  });

  it("positive control: small files and PDFs are never re-encoded", () => {
    pick(sized("scan.pdf", 6 * 1024 * 1024, "application/pdf"));
    expect(mockShrink).not.toHaveBeenCalled();
    expect(mockUpload).toHaveBeenCalledTimes(1);
  });
});

describe("VaultUploadZone", () => {
  beforeEach(() => {
    mockUpload.mockReset();
    mockReset.mockReset();
    mockRetry.mockReset();
    mockState = { status: "idle" };
    mockCanRetry = false;
  });

  it("toggles drag-over state on drag events", () => {
    render(<VaultUploadZone />);
    const zone = screen.getByTestId("vault-upload-zone");
    expect(zone.getAttribute("data-drag-over")).toBe("false");

    fireEvent.dragOver(zone);
    expect(zone.getAttribute("data-drag-over")).toBe("true");

    fireEvent.dragLeave(zone);
    expect(zone.getAttribute("data-drag-over")).toBe("false");
  });

  it("calls upload() when file input changes", () => {
    render(<VaultUploadZone practiceId={42} />);
    const input = screen.getByLabelText(
      "Choose file to upload",
    ) as HTMLInputElement;
    const file = new File(["x"], "a.pdf", { type: "application/pdf" });
    Object.defineProperty(input, "files", { value: [file] });
    fireEvent.change(input);
    expect(mockUpload).toHaveBeenCalledTimes(1);
    expect(mockUpload.mock.calls[0][0]).toBe(file);
    // FASE 5: purpose is now part of the upload options (empty when untouched).
    expect(mockUpload.mock.calls[0][1]).toEqual({
      practiceId: 42,
      purpose: "",
      documentType: "other",
    });
  });

  it("advertises exactly the formats and cap enforced by the backend", () => {
    render(<VaultUploadZone />);
    const input = screen.getByLabelText(
      "Choose file to upload",
    ) as HTMLInputElement;
    expect(input).toHaveAttribute("accept", ".pdf,.jpg,.jpeg,.png,.docx");
    expect(input).toHaveAttribute("aria-describedby", "vault-upload-formats");
    expect(
      screen.getByText("PDF, JPG, PNG, or DOCX up to 4 MB"),
    ).toBeInTheDocument();
  });

  it("forwards the typed purpose to upload()", () => {
    render(<VaultUploadZone practiceId={42} />);
    const purposeInput = screen.getByLabelText(
      /what is this document for/i,
    ) as HTMLInputElement;
    fireEvent.change(purposeInput, {
      target: { value: "Passport for KITAS renewal" },
    });
    const input = screen.getByLabelText(
      "Choose file to upload",
    ) as HTMLInputElement;
    const file = new File(["x"], "a.pdf", { type: "application/pdf" });
    Object.defineProperty(input, "files", { value: [file] });
    fireEvent.change(input);
    expect(mockUpload.mock.calls[0][1]).toEqual({
      practiceId: 42,
      purpose: "Passport for KITAS renewal",
      documentType: "other",
    });
  });

  it("renders error state when upload state is error", () => {
    mockState = { status: "error", message: "Upload failed (413)" };
    render(<VaultUploadZone />);
    expect(screen.getByRole("alert")).toHaveTextContent(/Upload failed/i);
    expect(
      screen.queryByRole("button", { name: "Retry upload" }),
    ).not.toBeInTheDocument();
  });

  it("retries the retained upload from a retryable error", () => {
    mockState = { status: "error", message: "Network error" };
    mockCanRetry = true;
    render(<VaultUploadZone />);

    fireEvent.click(screen.getByRole("button", { name: "Retry upload" }));

    expect(mockRetry).toHaveBeenCalledTimes(1);
  });

  it("renders done state with uploaded filename", () => {
    mockState = {
      status: "done",
      file: { name: "ok.pdf" },
    };
    render(<VaultUploadZone />);
    expect(screen.getByRole("status")).toHaveTextContent(/Uploaded: ok\.pdf/i);
  });

  it("offers a 48px Take photo camera button and optimizes webp photos", async () => {
    let resolveShrink!: (value: File | null) => void;
    mockShrink.mockReturnValue(
      new Promise<File | null>((resolve) => {
        resolveShrink = resolve;
      }),
    );
    render(<VaultUploadZone practiceId={19} />);
    expect(screen.getByRole("button", { name: "Take photo" }).className).toContain(
      "min-h-12",
    );
    expect(screen.getByRole("button", { name: "Choose file" }).className).toContain(
      "min-h-12",
    );
    const cameraInput = screen.getByLabelText(
      "Take photo to upload",
    ) as HTMLInputElement;
    expect(cameraInput).toHaveAttribute("capture", "environment");
    expect(cameraInput).toHaveAttribute("accept", "image/*");

    const webp = sized("cam.webp", 250 * 1024, "image/webp");
    Object.defineProperty(cameraInput, "files", { value: [webp] });
    fireEvent.change(cameraInput);
    expect(screen.getByRole("status")).toHaveTextContent("Optimizing photo…");

    const jpg = sized("cam.jpg", 120 * 1024, "image/jpeg");
    resolveShrink(jpg);
    await waitFor(() => expect(mockUpload).toHaveBeenCalledTimes(1));
    expect(mockUpload).toHaveBeenCalledWith(jpg, {
      practiceId: 19,
      purpose: "",
      documentType: "other",
    });
  });

  it("cancels stale photo optimization when practiceId changes mid-conversion", async () => {
    let resolveShrink!: (value: File | null) => void;
    mockShrink.mockReturnValue(
      new Promise<File | null>((resolve) => {
        resolveShrink = resolve;
      }),
    );
    const { rerender } = render(<VaultUploadZone practiceId={19} />);
    const cameraInput = screen.getByLabelText(
      "Take photo to upload",
    ) as HTMLInputElement;
    const webp = sized("cam.webp", 250 * 1024, "image/webp");
    Object.defineProperty(cameraInput, "files", { value: [webp] });
    fireEvent.change(cameraInput);

    expect(screen.getByRole("status")).toHaveTextContent("Optimizing photo…");
    expect(screen.getByLabelText(/what is this document\?/i)).toBeDisabled();
    expect(
      screen.getByLabelText(/what is this document for/i),
    ).toBeDisabled();

    rerender(<VaultUploadZone practiceId={20} />);
    resolveShrink(sized("cam.jpg", 120 * 1024, "image/jpeg"));
    await Promise.resolve();
    await Promise.resolve();

    expect(mockUpload).not.toHaveBeenCalled();
    expect(screen.queryByText("Optimizing photo…")).not.toBeInTheDocument();
  });

  it("hides Retry upload while a replacement photo is optimizing", async () => {
    mockState = { status: "error", message: "Network error" };
    mockCanRetry = true;
    let resolveShrink!: (value: File | null) => void;
    mockShrink.mockReturnValue(
      new Promise<File | null>((resolve) => {
        resolveShrink = resolve;
      }),
    );

    render(<VaultUploadZone practiceId={19} />);
    expect(
      screen.getByRole("button", { name: "Retry upload" }),
    ).toBeInTheDocument();

    const cameraInput = screen.getByLabelText(
      "Take photo to upload",
    ) as HTMLInputElement;
    Object.defineProperty(cameraInput, "files", {
      value: [sized("next.webp", 200 * 1024, "image/webp")],
    });
    fireEvent.change(cameraInput);

    expect(screen.getByRole("status")).toHaveTextContent("Optimizing photo…");
    expect(
      screen.queryByRole("button", { name: "Retry upload" }),
    ).not.toBeInTheDocument();

    resolveShrink(sized("next.jpg", 100 * 1024, "image/jpeg"));
    await waitFor(() => expect(mockUpload).toHaveBeenCalledTimes(1));
  });

  it("reflects a reduced MAX_SIZE_MB_LABEL dynamically in the localized format hint", async () => {
    vi.resetModules();
    vi.doMock("@/lib/vault/uploadLimits", async (importOriginal) => {
      const actual =
        await importOriginal<typeof import("@/lib/vault/uploadLimits")>();
      return {
        ...actual,
        MAX_SIZE_MB_LABEL: "2 MB",
      };
    });
    try {
      const { VaultUploadZone: ReducedZone } = await import("./VaultUploadZone");
      render(<ReducedZone />);
      expect(
        screen.getByText("PDF, JPG, PNG, or DOCX up to 2 MB"),
      ).toBeInTheDocument();
    } finally {
      vi.doUnmock("@/lib/vault/uploadLimits");
      vi.resetModules();
    }
  });
});
