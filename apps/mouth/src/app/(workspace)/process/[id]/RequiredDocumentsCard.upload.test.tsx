/**
 * V3, cut c: a staff member puts a file into a pending or rejected slot from the card. The test
 * mocks `@/lib/api` (get / post / patch), not the hook, and keeps the real ApiError. Names and
 * addresses are invented.
 */
import {
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";
import type { RequiredDocument } from "@/lib/types/required-documents";

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
}));
const toastMock = vi.hoisted(() => ({
  fn: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
  dismiss: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: apiMock };
});

vi.mock("sonner", () => ({
  toast: Object.assign(toastMock.fn, {
    success: toastMock.success,
    error: toastMock.error,
    dismiss: toastMock.dismiss,
  }),
}));

import { RequiredDocumentsCard } from "./RequiredDocumentsCard";

const DOCS_URL = "/api/crm/practices/1324/required-documents";
const UPLOAD_URL = "/api/crm/practices/1324/upload-client-document";
const SENTENCE = "Choose a PDF, JPG, PNG or DOCX file up to 3 MB.";
const FALLBACK = "The upload did not go through. Try again.";
const UNREADABLE = "The file could not be read. Choose it again.";

function slot(over: Partial<RequiredDocument> = {}): RequiredDocument {
  return {
    id: 901,
    practice_id: 1324,
    document_type: "passport",
    document_label: "Passport",
    description: null,
    is_required: true,
    uploaded_by_client: false,
    uploaded_file_id: null,
    uploaded_at: null,
    client_notes: null,
    team_member_notes: null,
    status: "pending",
    created_at: "2026-11-28T09:30:00Z",
    updated_at: "2026-11-28T09:30:00Z",
    ...over,
  };
}

const PENDING = slot();
const REJECTED = slot({
  id: 902,
  document_label: "Bank statement",
  status: "rejected",
});
const UPLOADED = slot({
  id: 903,
  document_label: "Photo",
  status: "uploaded",
  uploaded_by_client: true,
});
const VERIFIED = slot({
  id: 904,
  document_label: "Insurance",
  status: "verified",
  uploaded_by_client: true,
});

let documents: RequiredDocument[];
let docsReads: number;

function serve() {
  apiMock.get.mockImplementation(async (url: string) => {
    if (url === DOCS_URL) {
      docsReads += 1;
      return documents;
    }
    return [];
  });
}

const docsCalls = () =>
  apiMock.get.mock.calls.filter((call) => call[0] === DOCS_URL);
const uploadCalls = () =>
  apiMock.post.mock.calls.filter((call) => call[0] === UPLOAD_URL);

async function renderCard(
  props: Partial<React.ComponentProps<typeof RequiredDocumentsCard>> = {},
) {
  const onDocumentsChanged = vi.fn();
  const utils = render(
    <RequiredDocumentsCard
      practiceId={1324}
      onDocumentsChanged={onDocumentsChanged}
      {...props}
    />,
  );
  await screen.findByText("Passport");
  return { ...utils, onDocumentsChanged };
}

const fileInput = (container: HTMLElement) =>
  container.querySelector('input[type="file"]') as HTMLInputElement;
const uploadButtons = () =>
  screen
    .queryAllByRole("button")
    .filter((b) => /^Upload(ing)? /.test(b.getAttribute("aria-label") ?? ""));

function pdf(name = "passport-scan.pdf") {
  return new File(["hello"], name, { type: "application/pdf" });
}

// Choosing a row's button and then a file, as a person does; the chooser itself is not in jsdom.
async function choose(
  container: HTMLElement,
  user: ReturnType<typeof userEvent.setup>,
  label: string,
  file: File,
) {
  await user.click(screen.getByRole("button", { name: `Upload ${label}` }));
  await user.upload(fileInput(container), file);
}

describe("RequiredDocumentsCard staff upload", () => {
  let user: ReturnType<typeof userEvent.setup>;
  beforeEach(() => {
    vi.clearAllMocks();
    user = userEvent.setup({ applyAccept: false });
    documents = [PENDING, REJECTED, UPLOADED, VERIFIED];
    docsReads = 0;
    serve();
    apiMock.post.mockResolvedValue({});
  });
  afterEach(() => {
    vi.restoreAllMocks();
    cleanup();
  });

  it("draws no Upload button and no file input when the prop is absent", async () => {
    const { container } = await renderCard();
    expect(uploadButtons()).toHaveLength(0);
    expect(fileInput(container)).toBeNull();
  });

  it("draws no Upload button and no file input when the prop is false", async () => {
    const { container } = await renderCard({ staffUpload: false });
    expect(uploadButtons()).toHaveLength(0);
    expect(fileInput(container)).toBeNull();
  });

  it("draws an Upload button on a pending and on a rejected row only", async () => {
    await renderCard({ staffUpload: true });
    expect(
      screen.getByRole("button", { name: "Upload Passport" }),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Upload Bank statement" }),
    ).toBeTruthy();
    expect(uploadButtons()).toHaveLength(2);
  });

  it("draws no Upload button on an uploaded row", async () => {
    await renderCard({ staffUpload: true });
    expect(screen.queryByRole("button", { name: "Upload Photo" })).toBeNull();
  });

  it("draws no Upload button on a verified row", async () => {
    await renderCard({ staffUpload: true });
    expect(
      screen.queryByRole("button", { name: "Upload Insurance" }),
    ).toBeNull();
  });

  it("draws no Upload button when the card is read only", async () => {
    const { container } = await renderCard({
      staffUpload: true,
      readOnly: true,
    });
    expect(uploadButtons()).toHaveLength(0);
    expect(fileInput(container)).toBeNull();
  });

  it("shows the word Upload and names the button after its document", async () => {
    await renderCard({ staffUpload: true });
    const button = screen.getByRole("button", { name: "Upload Passport" });
    expect(button.textContent).toBe("Upload");
  });

  it("sends one request with the row id, the file name and the base64 of the file, and no notes", async () => {
    const { container } = await renderCard({ staffUpload: true });
    await choose(container, user, "Bank statement", pdf("statement.pdf"));
    await waitFor(() => expect(uploadCalls()).toHaveLength(1));
    expect(uploadCalls()[0][1]).toEqual({
      required_doc_id: 902,
      file: "aGVsbG8=",
      file_name: "statement.pdf",
    });
    expect("notes" in uploadCalls()[0][1]).toBe(false);
  });

  it("keeps the list drawn and locks every Upload button while the request is open", async () => {
    let finish: (value: unknown) => void = () => {};
    apiMock.post.mockImplementation(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
    const { container } = await renderCard({ staffUpload: true });
    await choose(container, user, "Passport", pdf());
    const busy = (await screen.findByRole("button", {
      name: "Uploading Passport",
    })) as HTMLButtonElement;
    expect(busy.textContent).toBe("Uploading…");
    expect(busy.disabled).toBe(true);
    expect(
      (
        screen.getByRole("button", {
          name: "Upload Bank statement",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    expect(screen.getByText("Passport")).toBeTruthy();
    expect(screen.getByText("Bank statement")).toBeTruthy();
    expect(screen.queryByText("Loading documents...")).toBeNull();
    finish({});
    await waitFor(() =>
      expect(
        (
          screen.getByRole("button", {
            name: "Upload Passport",
          }) as HTMLButtonElement
        ).disabled,
      ).toBe(false),
    );
  });

  it("keeps the list drawn while the list is read again after the upload", async () => {
    const { container, onDocumentsChanged } = await renderCard({
      staffUpload: true,
    });
    // The second read of the list is the one held open.
    let release: (docs: RequiredDocument[]) => void = () => {};
    apiMock.get.mockImplementation(async (url: string) => {
      if (url !== DOCS_URL) return [];
      docsReads += 1;
      return new Promise<RequiredDocument[]>((resolve) => {
        release = resolve;
      });
    });
    await choose(container, user, "Passport", pdf());
    await waitFor(() => expect(docsCalls()).toHaveLength(2));
    expect(screen.getByText("Passport")).toBeTruthy();
    expect(screen.getByText("Bank statement")).toBeTruthy();
    expect(screen.queryByText("Loading documents...")).toBeNull();
    expect(
      (
        screen.getByRole("button", {
          name: "Uploading Passport",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    expect(onDocumentsChanged).not.toHaveBeenCalled();
    release([
      { ...PENDING, status: "uploaded", uploaded_by_client: true },
      REJECTED,
      UPLOADED,
      VERIFIED,
    ]);
    await waitFor(() => expect(onDocumentsChanged).toHaveBeenCalledTimes(1));
    expect(
      screen.queryByRole("button", { name: "Upload Passport" }),
    ).toBeNull();
  });

  it("shows the success toast, reads the list once more and tells the page once", async () => {
    const { container, onDocumentsChanged } = await renderCard({
      staffUpload: true,
    });
    documents = [
      { ...PENDING, status: "uploaded", uploaded_by_client: true },
      REJECTED,
      UPLOADED,
      VERIFIED,
    ];
    await choose(container, user, "Passport", pdf());
    await waitFor(() =>
      expect(toastMock.success).toHaveBeenCalledWith("Passport uploaded."),
    );
    await waitFor(() => expect(onDocumentsChanged).toHaveBeenCalledTimes(1));
    expect(docsCalls()).toHaveLength(2);
    expect(toastMock.error).not.toHaveBeenCalled();
    // The row left the pending state: its button is gone, the other one stays.
    expect(
      screen.queryByRole("button", { name: "Upload Passport" }),
    ).toBeNull();
    expect(
      screen.getByRole("button", { name: "Upload Bank statement" }),
    ).toBeTruthy();
  });

  it("sends nothing and shows the sentence for an empty file", async () => {
    const { container } = await renderCard({ staffUpload: true });
    await choose(
      container,
      user,
      "Passport",
      new File([], "empty.pdf", { type: "application/pdf" }),
    );
    await waitFor(() => expect(toastMock.error).toHaveBeenCalledWith(SENTENCE));
    expect(uploadCalls()).toHaveLength(0);
  });

  it("sends nothing and shows the sentence for a file of 3 MB plus one byte", async () => {
    const { container } = await renderCard({ staffUpload: true });
    await choose(
      container,
      user,
      "Passport",
      new File([new Uint8Array(3 * 1024 * 1024 + 1)], "big.pdf", {
        type: "application/pdf",
      }),
    );
    await waitFor(() => expect(toastMock.error).toHaveBeenCalledWith(SENTENCE));
    expect(uploadCalls()).toHaveLength(0);
  });

  it("sends a file of exactly 3 MB", async () => {
    const { container } = await renderCard({ staffUpload: true });
    await choose(
      container,
      user,
      "Passport",
      new File([new Uint8Array(3 * 1024 * 1024)], "edge.pdf", {
        type: "application/pdf",
      }),
    );
    await waitFor(() => expect(uploadCalls()).toHaveLength(1));
    expect(toastMock.error).not.toHaveBeenCalled();
  });

  it("sends nothing and shows the sentence for a file of a refused type", async () => {
    const { container } = await renderCard({ staffUpload: true });
    await choose(
      container,
      user,
      "Passport",
      new File(["notes"], "notes.txt", { type: "text/plain" }),
    );
    await waitFor(() => expect(toastMock.error).toHaveBeenCalledWith(SENTENCE));
    expect(uploadCalls()).toHaveLength(0);
  });

  it("shows the detail of a refusal, leaves the row as it was and enables the button again", async () => {
    apiMock.post.mockRejectedValue(
      new ApiError("Forbidden", 403, { detail: "Not authorized" }),
    );
    const { container, onDocumentsChanged } = await renderCard({
      staffUpload: true,
    });
    await choose(container, user, "Passport", pdf());
    await waitFor(() =>
      expect(toastMock.error).toHaveBeenCalledWith("Not authorized"),
    );
    const again = screen.getByRole("button", {
      name: "Upload Passport",
    }) as HTMLButtonElement;
    expect(again.disabled).toBe(false);
    expect(
      (
        screen.getByRole("button", {
          name: "Upload Bank statement",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false);
    expect(
      within(again.closest("div.p-3") as HTMLElement).getByText("Pending"),
    ).toBeTruthy();
    expect(docsCalls()).toHaveLength(1);
    expect(onDocumentsChanged).not.toHaveBeenCalled();
    expect(toastMock.success).not.toHaveBeenCalled();
  });

  it("shows the fallback when the failure carries no string detail", async () => {
    apiMock.post.mockRejectedValue(
      new ApiError("Unprocessable", 422, { detail: [{ msg: "bad" }] }),
    );
    const { container } = await renderCard({ staffUpload: true });
    await choose(container, user, "Passport", pdf());
    await waitFor(() => expect(toastMock.error).toHaveBeenCalledWith(FALLBACK));
    expect(
      (
        screen.getByRole("button", {
          name: "Upload Passport",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false);
  });

  it("shows the fallback when the request fails with a plain error", async () => {
    apiMock.post.mockRejectedValue(new Error("network down"));
    const { container } = await renderCard({ staffUpload: true });
    await choose(container, user, "Passport", pdf());
    await waitFor(() => expect(toastMock.error).toHaveBeenCalledWith(FALLBACK));
  });

  it("clears the file input after a failure and sends the same file again when it is chosen again", async () => {
    apiMock.post.mockRejectedValueOnce(
      new ApiError("Forbidden", 403, { detail: "Not authorized" }),
    );
    const { container } = await renderCard({ staffUpload: true });
    const file = pdf();
    await choose(container, user, "Passport", file);
    await waitFor(() => expect(toastMock.error).toHaveBeenCalledTimes(1));
    expect(fileInput(container).files).toHaveLength(0);
    expect(fileInput(container).value).toBe("");
    await choose(container, user, "Passport", file);
    await waitFor(() => expect(uploadCalls()).toHaveLength(2));
  });

  it("clears the file input after a success", async () => {
    const { container } = await renderCard({ staffUpload: true });
    await choose(container, user, "Passport", pdf());
    await waitFor(() => expect(toastMock.success).toHaveBeenCalled());
    expect(fileInput(container).files).toHaveLength(0);
  });

  it("clears the file input after a refused file", async () => {
    const { container } = await renderCard({ staffUpload: true });
    await choose(
      container,
      user,
      "Passport",
      new File(["notes"], "notes.txt", { type: "text/plain" }),
    );
    await waitFor(() => expect(toastMock.error).toHaveBeenCalled());
    expect(fileInput(container).files).toHaveLength(0);
  });

  it("says the file could not be read, sends nothing and enables the buttons again", async () => {
    vi.spyOn(FileReader.prototype, "readAsDataURL").mockImplementation(
      function (this: FileReader) {
        queueMicrotask(() =>
          this.onerror?.(
            new ProgressEvent("error") as ProgressEvent<FileReader>,
          ),
        );
      },
    );
    const { container } = await renderCard({ staffUpload: true });
    await choose(container, user, "Passport", pdf());
    await waitFor(() =>
      expect(toastMock.error).toHaveBeenCalledWith(UNREADABLE),
    );
    expect(uploadCalls()).toHaveLength(0);
    expect(
      (
        screen.getByRole("button", {
          name: "Upload Passport",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false);
    expect(fileInput(container).files).toHaveLength(0);
  });
});
