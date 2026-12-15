/** The review dialog shares its state contract between the cockpit and legacy card. */
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  PracticeDocumentRequest,
  RequiredDocument,
} from "@/lib/types/required-documents";
import { ApiError } from "@/lib/api/error-handler";

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  delete: vi.fn(),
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
const REQUESTS_URL = "/api/crm/practices/1324/document-requests";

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
const UPLOADED = slot({
  id: 903,
  document_label: "Photo",
  status: "uploaded",
  uploaded_by_client: true,
  team_member_notes: "Seen on the phone",
});
const VERIFIED = slot({
  id: 904,
  document_label: "Insurance",
  status: "verified",
  uploaded_by_client: true,
  team_member_notes: "Checked against the original",
});

let documents: RequiredDocument[];
let requests: PracticeDocumentRequest[];

function serve() {
  apiMock.get.mockImplementation(async (url: string) => {
    if (url === DOCS_URL) return documents;
    if (url === REQUESTS_URL) return requests;
    return [];
  });
  apiMock.patch.mockImplementation(async (url: string, body) => {
    const id = Number(url.split("/").pop());
    const document = documents.find((candidate) => candidate.id === id);
    return { ...document, ...body };
  });
}

const rowOf = (label: string) => {
  const cockpitRow = screen
    .queryAllByTestId("document-row")
    .find((row) => within(row).queryByText(label));
  return (cockpitRow ??
    screen.getByText(label).closest('[class*="p-3"]')) as HTMLElement;
};

async function renderCard(cockpit: boolean) {
  render(<RequiredDocumentsCard practiceId={1324} cockpit={cockpit} />);
  await screen.findByText("Passport");
}

async function openUploaded(
  user: ReturnType<typeof userEvent.setup>,
  cockpit: boolean,
) {
  await user.click(
    cockpit
      ? screen.getByRole("button", { name: "Review Photo" })
      : within(rowOf("Photo")).getByRole("button", {
          name: "Review document",
        }),
  );
  await screen.findByRole("heading", { name: "Review Document" });
}

async function openReview(
  user: ReturnType<typeof userEvent.setup>,
  label: string,
) {
  await user.click(
    within(rowOf(label)).getByRole("button", { name: "Review document" }),
  );
  await screen.findByRole("heading", { name: "Review Document" });
}

describe("RequiredDocumentsCard review dialog", () => {
  let user: ReturnType<typeof userEvent.setup>;

  beforeEach(() => {
    vi.clearAllMocks();
    user = userEvent.setup();
    documents = [PENDING, UPLOADED, VERIFIED];
    requests = [];
    serve();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    cleanup();
  });

  for (const cockpit of [true, false]) {
    describe(cockpit ? "the cockpit look" : "the legacy look", () => {
      it("opens an uploaded slot with its status and team note", async () => {
        await renderCard(cockpit);
        await openUploaded(user, cockpit);

        expect(screen.getByRole("combobox")).toHaveTextContent("Uploaded");
        expect(
          screen.getByPlaceholderText("Add notes for the team..."),
        ).toHaveValue("Seen on the phone");
      });

      it("sends nothing and closes when nothing changed", async () => {
        await renderCard(cockpit);
        await openUploaded(user, cockpit);
        await user.click(screen.getByRole("button", { name: "Save Review" }));

        await waitFor(() =>
          expect(
            screen.queryByRole("heading", { name: "Review Document" }),
          ).toBeNull(),
        );
        expect(apiMock.patch).not.toHaveBeenCalled();
      });

      it("sends only the note when only the note changed", async () => {
        await renderCard(cockpit);
        await openUploaded(user, cockpit);
        const notes = screen.getByPlaceholderText("Add notes for the team...");
        await user.clear(notes);
        await user.type(notes, "File is legible");
        await user.click(screen.getByRole("button", { name: "Save Review" }));

        await waitFor(() =>
          expect(apiMock.patch).toHaveBeenCalledWith(`${DOCS_URL}/903`, {
            team_member_notes: "File is legible",
          }),
        );
        expect(apiMock.patch).toHaveBeenCalledTimes(1);
      });

      it("sends only the status when only the status changed", async () => {
        await renderCard(cockpit);
        await openUploaded(user, cockpit);
        fireEvent.keyDown(screen.getByRole("combobox"), { key: "Enter" });
        fireEvent.click(
          await screen.findByRole("option", { name: "Verified" }),
        );
        await user.click(screen.getByRole("button", { name: "Save Review" }));

        await waitFor(() =>
          expect(apiMock.patch).toHaveBeenCalledWith(`${DOCS_URL}/903`, {
            status: "verified",
          }),
        );
        expect(apiMock.patch).toHaveBeenCalledTimes(1);
      });

      it("keeps the dialog open with the person's choices and one error toast when the save fails", async () => {
        apiMock.patch.mockRejectedValueOnce(new Error("offline"));
        await renderCard(cockpit);
        await openUploaded(user, cockpit);
        const notes = screen.getByPlaceholderText("Add notes for the team...");
        await user.clear(notes);
        await user.type(notes, "File is legible");
        await user.click(screen.getByRole("button", { name: "Save Review" }));

        await waitFor(() => expect(toastMock.error).toHaveBeenCalledTimes(1));
        expect(toastMock.error).toHaveBeenCalledWith(
          "The review was not saved. Try again.",
        );
        expect(
          screen.getByRole("heading", { name: "Review Document" }),
        ).toBeTruthy();
        expect(notes).toHaveValue("File is legible");
        expect(screen.getByRole("combobox")).toHaveTextContent("Uploaded");
      });

      it("says the sentence of the API when it sent one", async () => {
        apiMock.patch.mockRejectedValueOnce(
          new ApiError("Conflict", 409, {
            detail: "Zz sentence from the API.",
          }),
        );
        await renderCard(cockpit);
        await openUploaded(user, cockpit);
        fireEvent.keyDown(screen.getByRole("combobox"), { key: "Enter" });
        fireEvent.click(
          await screen.findByRole("option", { name: "Rejected" }),
        );
        await user.click(screen.getByRole("button", { name: "Save Review" }));

        await waitFor(() =>
          expect(toastMock.error).toHaveBeenCalledWith(
            "Zz sentence from the API.",
          ),
        );
        expect(toastMock.error).toHaveBeenCalledTimes(1);
        expect(
          screen.getByRole("heading", { name: "Review Document" }),
        ).toBeTruthy();
      });

      it("gives the focus back to the control that opened the dialog on cancel", async () => {
        await renderCard(cockpit);
        const opener = cockpit
          ? screen.getByRole("button", { name: "Review Photo" })
          : within(rowOf("Photo")).getByRole("button", {
              name: "Review document",
            });
        await user.click(opener);
        await screen.findByRole("heading", { name: "Review Document" });
        await user.click(screen.getByRole("button", { name: "Cancel" }));
        await waitFor(() =>
          expect(
            screen.queryByRole("heading", { name: "Review Document" }),
          ).toBeNull(),
        );
        expect(opener).toHaveFocus();
      });

      it("gives the focus back after a save while the control that opened it is still drawn", async () => {
        // The legacy look swaps its list for a spinner while the save runs, so the
        // control is replaced by a new one: only the cockpit look keeps it drawn.
        if (!cockpit) return;
        await renderCard(cockpit);
        const opener = screen.getByRole("button", { name: "Review Photo" });
        await user.click(opener);
        await screen.findByRole("heading", { name: "Review Document" });
        const notes = screen.getByPlaceholderText("Add notes for the team...");
        await user.clear(notes);
        await user.type(notes, "Checked again");
        await user.click(screen.getByRole("button", { name: "Save Review" }));
        await waitFor(() =>
          expect(
            screen.queryByRole("heading", { name: "Review Document" }),
          ).toBeNull(),
        );
        expect(opener).toHaveFocus();
      });

      it("loads a verified slot's own values after closing the uploaded slot", async () => {
        await renderCard(cockpit);
        await openUploaded(user, cockpit);
        await user.click(screen.getByRole("button", { name: "Cancel" }));
        await waitFor(() =>
          expect(
            screen.queryByRole("heading", { name: "Review Document" }),
          ).toBeNull(),
        );
        await openReview(user, "Insurance");

        expect(screen.getByRole("combobox")).toHaveTextContent("Verified");
        expect(
          screen.getByPlaceholderText("Add notes for the team..."),
        ).toHaveValue("Checked against the original");
      });

      it("discards abandoned edits when reopening the same slot", async () => {
        await renderCard(cockpit);
        await openUploaded(user, cockpit);
        const notes = screen.getByPlaceholderText("Add notes for the team...");
        await user.clear(notes);
        await user.type(notes, "Abandoned edit");
        await user.click(screen.getByRole("button", { name: "Cancel" }));
        await waitFor(() =>
          expect(
            screen.queryByRole("heading", { name: "Review Document" }),
          ).toBeNull(),
        );
        await openUploaded(user, cockpit);

        expect(screen.getByRole("combobox")).toHaveTextContent("Uploaded");
        expect(
          screen.getByPlaceholderText("Add notes for the team..."),
        ).toHaveValue("Seen on the phone");
      });

      it("opens a pending slot not uploaded through the slot, and sends nothing when nothing changed", async () => {
        await renderCard(cockpit);
        await user.click(
          within(rowOf("Passport")).getByRole("button", {
            name: "Update status",
          }),
        );
        await screen.findByRole("heading", { name: "Review Document" });

        expect(screen.getByRole("combobox")).toHaveTextContent("Pending");
        expect(
          screen.getByPlaceholderText("Add notes for the team..."),
        ).toHaveValue("");
        await user.click(screen.getByRole("button", { name: "Save Review" }));
        await waitFor(() =>
          expect(
            screen.queryByRole("heading", { name: "Review Document" }),
          ).toBeNull(),
        );
        expect(apiMock.patch).not.toHaveBeenCalled();
      });
    });
  }
});
