/** The review dialog shares its state contract between the cockpit and legacy card. */
import {
  cleanup,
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

      it("saves an untouched uploaded slot without changing its values", async () => {
        await renderCard(cockpit);
        await openUploaded(user, cockpit);
        await user.click(screen.getByRole("button", { name: "Save Review" }));

        await waitFor(() =>
          expect(apiMock.patch).toHaveBeenCalledWith(`${DOCS_URL}/903`, {
            status: "uploaded",
            team_member_notes: "Seen on the phone",
          }),
        );
        expect(apiMock.patch).toHaveBeenCalledTimes(1);
      });

      it("saves a typed note with the slot status", async () => {
        await renderCard(cockpit);
        await openUploaded(user, cockpit);
        const notes = screen.getByPlaceholderText("Add notes for the team...");
        await user.clear(notes);
        await user.type(notes, "File is legible");
        await user.click(screen.getByRole("button", { name: "Save Review" }));

        await waitFor(() =>
          expect(apiMock.patch).toHaveBeenCalledWith(`${DOCS_URL}/903`, {
            status: "uploaded",
            team_member_notes: "File is legible",
          }),
        );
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

      it("opens and saves a pending slot not uploaded through the slot", async () => {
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
          expect(apiMock.patch).toHaveBeenCalledWith(`${DOCS_URL}/901`, {
            status: "pending",
            team_member_notes: "",
          }),
        );
      });
    });
  }
});
