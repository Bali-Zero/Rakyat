import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { UploadFlow } from "./UploadFlow";
import { CHECKLIST_ITEMS } from "./messages";

function jsonResponse(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

describe("UploadFlow", () => {
  const mockFetch = vi.fn();

  beforeEach(() => {
    global.fetch = mockFetch;
    mockFetch.mockReset();
    URL.createObjectURL = vi.fn(() => "blob:mock");
    URL.revokeObjectURL = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("explains the photo before the picker and offers an honest alternative when payment is offline", () => {
    render(<UploadFlow resultId="result-1" assisted />);
    expect(screen.getByText(/before you take/i)).toBeVisible();
    expect(
      screen.getByRole("link", { name: /continue with the team/i }),
    ).toHaveAttribute("href", "/visa/voa/checkout/result-1");
    expect(
      screen.queryByText(/type your passport details instead/i),
    ).toBeNull();
  });

  it("uses the same local checks for a dropped file without uploading an invalid document", async () => {
    render(<UploadFlow resultId="result-1" />);
    const target = screen.getByTestId("voa-drop");
    fireEvent.drop(target, {
      dataTransfer: {
        files: [new File(["test"], "not-a-photo.txt", { type: "text/plain" })],
      },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent(/JPG/i);
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("renders every checklist item and a file input accepting the allowed image types", () => {
    render(<UploadFlow resultId="result-1" />);

    for (const item of CHECKLIST_ITEMS) {
      expect(screen.getByText(item)).toBeInTheDocument();
    }

    const input = screen.getByLabelText(
      "Upload passport photo",
    ) as HTMLInputElement;
    expect(input.getAttribute("accept")).toContain("image/jpeg");
    // No `capture="environment"` (refuter finding, 2026-08-25): that attribute launches
    // the camera directly and hides the OS's native photo-library option — a customer
    // with an existing scan of their passport must be able to pick it, not just shoot a
    // new photo.
    expect(input.hasAttribute("capture")).toBe(false);
  });

  it("hides the checklist once a photo has moved into review", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse(201, {
        document_id: "doc-checklist",
        processing_state: "READY_FOR_REVIEW",
        review_fields: [
          {
            field_path: "full_name",
            value: "JANE DOE",
            confirmation_required: true,
          },
        ],
      }),
    );

    render(<UploadFlow resultId="result-1" />);
    const input = screen.getByLabelText(
      "Upload passport photo",
    ) as HTMLInputElement;
    const file = new File([new Uint8Array(10)], "passport.jpg", {
      type: "image/jpeg",
    });

    await userEvent.upload(input, file);
    await screen.findByDisplayValue("JANE DOE");

    expect(screen.queryByText(CHECKLIST_ITEMS[0])).not.toBeInTheDocument();
  });

  it("never pre-fills a value into a low-confidence field's input", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse(202, {
        document_id: "doc-1",
        processing_state: "LOW_CONFIDENCE",
        uncertain_fields: [
          { field_path: "passport_number", confirmation_required: true },
        ],
      }),
    );

    render(<UploadFlow resultId="result-1" />);
    const input = screen.getByLabelText(
      "Upload passport photo",
    ) as HTMLInputElement;
    const file = new File([new Uint8Array(10)], "passport.jpg", {
      type: "image/jpeg",
    });

    await userEvent.upload(input, file);

    await waitFor(() =>
      expect(
        screen.getByPlaceholderText("Enter this field"),
      ).toBeInTheDocument(),
    );
    const uncertainInput = screen.getByPlaceholderText(
      "Enter this field",
    ) as HTMLInputElement;
    // Load-bearing: the contract's UncertainReviewField carries no value at all — this
    // input must start genuinely empty, never guess at what OCR read with low confidence.
    expect(uncertainInput.value).toBe("");

    const confirmButton = screen.getByRole("button", {
      name: "Confirm and continue",
    });
    expect(confirmButton).toBeDisabled();
  });

  it("pre-fills a ready field's value from review_fields and calls onConfirmed with edits", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse(201, {
        document_id: "doc-2",
        processing_state: "READY_FOR_REVIEW",
        review_fields: [
          {
            field_path: "full_name",
            value: "JANE DOE",
            confirmation_required: true,
          },
        ],
      }),
    );

    const onConfirmed = vi.fn();
    render(<UploadFlow resultId="result-1" onConfirmed={onConfirmed} />);
    const input = screen.getByLabelText(
      "Upload passport photo",
    ) as HTMLInputElement;
    const file = new File([new Uint8Array(10)], "passport.jpg", {
      type: "image/jpeg",
    });

    await userEvent.upload(input, file);

    const fullNameInput = await screen.findByDisplayValue("JANE DOE");
    await userEvent.clear(fullNameInput);
    await userEvent.type(fullNameInput, "JOHN DOE");

    await userEvent.click(
      screen.getByRole("button", { name: "Confirm and continue" }),
    );

    expect(onConfirmed).toHaveBeenCalledWith({ full_name: "JOHN DOE" });
  });

  it("always shows a manual-entry link to checkout, even before any photo is picked", () => {
    render(<UploadFlow resultId="result-1" />);

    const link = screen.getByRole("link", {
      name: /type your passport details instead/i,
    });
    expect(link).toHaveAttribute("href", "/visa/voa/checkout/result-1");
  });

  it("makes a single manual-entry link prominent when the document store is down", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse(503, {
        code: "PERSISTENCE_POLICY_UNAVAILABLE",
        retryable: true,
        message_key: "garuda_voa.error.persistence_policy_unavailable",
      }),
    );

    render(<UploadFlow resultId="result-1" />);
    const input = screen.getByLabelText(
      "Upload passport photo",
    ) as HTMLInputElement;
    const file = new File([new Uint8Array(10)], "passport.jpg", {
      type: "image/jpeg",
    });

    await userEvent.upload(input, file);
    expect(
      await screen.findByRole("link", {
        name: /type your passport details instead/i,
      }),
    ).toHaveClass("voa-manual-primary");

    await waitFor(() =>
      expect(
        screen.getAllByRole("link", {
          name: /type your passport details instead/i,
        }),
      ).toHaveLength(1),
    );
  });

  it("does not render the manual-entry link twice for an error unrelated to the document store", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse(400, {
        code: "UNSUPPORTED_DOCUMENT_MEDIA_TYPE",
        retryable: false,
        message_key: "garuda_voa.error.unsupported_document_media_type",
      }),
    );

    render(<UploadFlow resultId="result-1" />);
    const input = screen.getByLabelText(
      "Upload passport photo",
    ) as HTMLInputElement;
    const file = new File([new Uint8Array(10)], "passport.jpg", {
      type: "image/jpeg",
    });

    await userEvent.upload(input, file);

    await waitFor(() =>
      expect(
        screen.getAllByRole("link", {
          name: /type your passport details instead/i,
        }),
      ).toHaveLength(1),
    );
  });
});
