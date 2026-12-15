/**
 * V3, cut d1: the documents card in its cockpit look. The test mocks `@/lib/api`, not the hook,
 * and keeps the real ApiError. Names and addresses are invented.
 */
import {
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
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
const UPLOAD_URL = "/api/crm/practices/1324/upload-client-document";
const CSS_PATH =
  "src/app/(workspace)/process/[id]/RequiredDocumentsCard.module.css";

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

const LONG_LABEL =
  "Colour passport-size photograph on a plain light background, taken in the last six months";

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
const FOUR_STATES = [PENDING, REJECTED, UPLOADED, VERIFIED];
const FOUR_PENDING = [
  PENDING,
  slot({ id: 912, document_label: "Photo" }),
  slot({ id: 913, document_label: "Insurance" }),
  slot({ id: 914, document_label: "Bank statement" }),
];

let documents: RequiredDocument[];
let requests: PracticeDocumentRequest[];

function serve() {
  apiMock.get.mockImplementation(async (url: string) => {
    if (url === DOCS_URL) return documents;
    if (url === REQUESTS_URL) return requests;
    return [];
  });
}

const docsCalls = () =>
  apiMock.get.mock.calls.filter((call) => call[0] === DOCS_URL);
const uploadCalls = () =>
  apiMock.post.mock.calls.filter((call) => call[0] === UPLOAD_URL);

type Props = Partial<React.ComponentProps<typeof RequiredDocumentsCard>>;

async function renderCard(props: Props = {}) {
  const utils = render(
    <RequiredDocumentsCard practiceId={1324} cockpit {...props} />,
  );
  await screen.findAllByTestId("document-row");
  return utils;
}

async function renderEmpty(props: Props = {}) {
  const utils = render(
    <RequiredDocumentsCard practiceId={1324} cockpit {...props} />,
  );
  await waitFor(() => expect(docsCalls()).toHaveLength(1));
  await screen.findByText("No documents asked yet.");
  return utils;
}

const rows = () => screen.getAllByTestId("document-row");
const rowOf = (label: string) =>
  rows().find((row) => within(row).queryByText(label)) as HTMLElement;
const pill = () => screen.queryByTestId("documents-ready-pill");
const PORTAL = /sees these same lines in the portal/;
const fileInput = (container: HTMLElement) =>
  container.querySelector('input[type="file"]') as HTMLInputElement;

function pdf(name = "passport-scan.pdf") {
  return new File(["hello"], name, { type: "application/pdf" });
}

interface CssRule {
  selector: string;
  body: string;
  /** True for a rule written inside an at-rule block such as @container. */
  nested: boolean;
}

// Rules of a stylesheet text; the rules inside an at-rule block are read as rules
// of their own, each with its own selector.
function parseRules(text: string, nested: boolean): CssRule[] {
  const rules: CssRule[] = [];
  let index = 0;
  while (index < text.length) {
    const open = text.indexOf("{", index);
    if (open === -1) break;
    const head = text.slice(index, open).trim();
    let depth = 1;
    let close = open + 1;
    while (close < text.length && depth > 0) {
      if (text[close] === "{") depth += 1;
      if (text[close] === "}") depth -= 1;
      close += 1;
    }
    const inner = text.slice(open + 1, close - 1);
    if (head.startsWith("@")) rules.push(...parseRules(inner, true));
    else rules.push({ selector: head, body: inner, nested });
    index = close;
  }
  return rules;
}

// The stylesheet as the tests read it: comments stripped, rules split.
function stylesheet() {
  const text = readFileSync(CSS_PATH, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  return { text, rules: parseRules(text, false) };
}

const selectorsOf = (rule: CssRule) =>
  rule.selector.split(",").map((part) => part.trim());

describe("RequiredDocumentsCard cockpit look", () => {
  let user: ReturnType<typeof userEvent.setup>;
  beforeEach(() => {
    vi.clearAllMocks();
    user = userEvent.setup({ applyAccept: false });
    documents = FOUR_STATES;
    requests = [];
    serve();
    apiMock.post.mockResolvedValue({});
  });
  afterEach(() => {
    vi.restoreAllMocks();
    cleanup();
  });

  describe("the header", () => {
    it("reads Documents with its subtitle and the client's whole name", async () => {
      await renderCard({ clientName: "I Wayan Example" });
      expect(screen.getByRole("heading", { name: "Documents" })).toBeTruthy();
      expect(
        screen.getByText(
          "What this practice needs, and what we already hold for I Wayan Example",
        ),
      ).toBeTruthy();
    });

    it("reads the subtitle without a name when none is given", async () => {
      await renderCard();
      expect(
        screen.getByText("What this practice needs, and what we already hold"),
      ).toBeTruthy();
    });

    it("lets a client name without spaces wrap instead of scrolling the card sideways", async () => {
      const name = "Abcdefghijklmnopqrstuvwxyzabcdef"; // 32 letters, no space
      await renderCard({ clientName: name });
      expect(
        screen.getByText(
          `What this practice needs, and what we already hold for ${name}`,
        ),
      ).toBeTruthy();
      expect(
        screen.getByText(
          `${name} sees these same lines in the portal, in the client's wording.`,
        ),
      ).toBeTruthy();
      const { rules } = stylesheet();
      const bodyOf = (selector: string) =>
        rules.find((rule) => selectorsOf(rule).includes(selector))?.body;
      expect(bodyOf(".subtitle"), ".subtitle").toMatch(
        /overflow-wrap:\s*anywhere/,
      );
      expect(bodyOf(".portal"), ".portal").toMatch(/overflow-wrap:\s*anywhere/);
      // The header is a flex row: its text cell must be able to shrink.
      expect(bodyOf(".head > div"), ".head > div").toMatch(/min-width:\s*0/);
    });

    it.each([[""], ["   "]])(
      "reads the subtitle and the portal sentence without a name when the name is %j",
      async (blank) => {
        await renderCard({ clientName: blank });
        expect(
          screen.getByText(
            "What this practice needs, and what we already hold",
          ),
        ).toBeTruthy();
        expect(
          screen.getByText(
            "The client sees these same lines in the portal, in the client's wording.",
          ),
        ).toBeTruthy();
      },
    );

    it("carries the test id of the card", async () => {
      await renderCard();
      expect(screen.getByTestId("practice-documents-card")).toBeTruthy();
    });

    it("draws none of the legacy header", async () => {
      await renderCard();
      expect(screen.queryByText("Required Documents")).toBeNull();
      expect(screen.queryByText("Completion")).toBeNull();
      expect(screen.queryByRole("button", { name: "Add" })).toBeNull();
    });
  });

  describe("the ready pill", () => {
    it("reads 0 of 4 ready with the advisory look", async () => {
      documents = FOUR_PENDING;
      await renderCard();
      expect(pill()?.textContent).toBe("0 of 4 ready");
      expect(pill()).toHaveAttribute("data-state", "advisory");
    });

    it("reads 2 of 4 ready when one is uploaded and one verified", async () => {
      documents = [
        PENDING,
        slot({ id: 912, document_label: "Photo" }),
        { ...UPLOADED },
        { ...VERIFIED },
      ];
      await renderCard();
      expect(pill()?.textContent).toBe("2 of 4 ready");
      expect(pill()).toHaveAttribute("data-state", "advisory");
    });

    it("counts a rejected slot as not ready", async () => {
      await renderCard();
      expect(pill()?.textContent).toBe("2 of 4 ready");
    });

    it("reads 4 of 4 ready with the done look", async () => {
      documents = [
        { ...UPLOADED, id: 921 },
        { ...UPLOADED, id: 922, document_label: "Passport" },
        { ...VERIFIED, id: 923 },
        { ...VERIFIED, id: 924, document_label: "Bank statement" },
      ];
      await renderCard();
      expect(pill()?.textContent).toBe("4 of 4 ready");
      expect(pill()).toHaveAttribute("data-state", "done");
    });

    it("does not count an optional slot, neither in the total nor in the ready", async () => {
      documents = [
        PENDING,
        { ...VERIFIED, is_required: false },
        { ...UPLOADED, is_required: false },
      ];
      await renderCard();
      expect(pill()?.textContent).toBe("0 of 1 ready");
    });

    it("counts an uploaded slot and not only the verified ones", async () => {
      documents = [UPLOADED, PENDING];
      await renderCard();
      expect(pill()?.textContent).toBe("1 of 2 ready");
    });

    it("draws no pill when no slot is required", async () => {
      documents = [{ ...PENDING, is_required: false }];
      await renderCard();
      expect(pill()).toBeNull();
    });
  });

  describe("the rows", () => {
    it("draws one row per slot, numbered from 1 in the order of the list", async () => {
      await renderCard();
      expect(rows()).toHaveLength(4);
      const squares = screen.getAllByTestId("document-square");
      expect(squares.map((el) => el.textContent)).toEqual(["1", "2", "3", "4"]);
      expect(
        rows().map(
          (row) => within(row).getByTestId("document-square").textContent,
        ),
      ).toEqual(["1", "2", "3", "4"]);
      expect(rows()[0]).toHaveTextContent("Passport");
      expect(rows()[1]).toHaveTextContent("Bank statement");
      expect(rows()[2]).toHaveTextContent("Photo");
      expect(rows()[3]).toHaveTextContent("Insurance");
    });

    it("follows the list when its order is another", async () => {
      documents = [VERIFIED, PENDING];
      await renderCard();
      expect(rows()[0]).toHaveTextContent("Insurance");
      expect(within(rows()[0]).getByTestId("document-square").textContent).toBe(
        "1",
      );
      expect(rows()[1]).toHaveTextContent("Passport");
    });

    it("draws the label and the description whole, with nothing that truncates", async () => {
      documents = [
        slot({
          document_label: LONG_LABEL,
          description:
            "A long description that says what the photograph must look like, in full, for the client.",
        }),
      ];
      const { container } = await renderCard();
      expect(screen.getByText(LONG_LABEL)).toBeTruthy();
      expect(
        screen.getByText(/A long description that says what/).textContent,
      ).toContain("in full, for the client.");
      const card = screen.getByTestId("practice-documents-card");
      expect(card.innerHTML).not.toMatch(/truncate|text-ellipsis|line-clamp/);
      expect(container.querySelector("[class*='truncate']")).toBeNull();
      const clipping =
        /overflow(-x)?:\s*hidden|max-height|max-width|text-overflow|line-clamp|white-space:\s*nowrap/;
      const textRules = stylesheet().rules.filter((rule) =>
        selectorsOf(rule).some((part) =>
          [".text", ".label", ".description", ".added"].includes(part),
        ),
      );
      expect(textRules.length).toBeGreaterThanOrEqual(4);
      for (const rule of textRules)
        expect(rule.body, rule.selector).not.toMatch(clipping);
    });

    it("says Optional on a slot that is not required, and only there", async () => {
      documents = [PENDING, { ...REJECTED, is_required: false }];
      await renderCard();
      expect(within(rowOf("Passport")).queryByText("Optional")).toBeNull();
      expect(
        within(rowOf("Bank statement")).getByText("Optional"),
      ).toBeTruthy();
      expect(screen.getAllByText("Optional")).toHaveLength(1);
    });

    it("says the four status words, and no Required badge", async () => {
      await renderCard();
      const word = (label: string) =>
        within(rowOf(label)).getByTestId("document-status").textContent;
      expect(word("Passport")).toBe("Missing");
      expect(word("Photo")).toBe("To review");
      expect(word("Insurance")).toBe("Verified");
      expect(word("Bank statement")).toBe("Rejected");
      expect(screen.queryByText("Required")).toBeNull();
    });

    it("carries the state of the slot on the row, the square and the status", async () => {
      await renderCard();
      const states: Record<string, string> = {
        Passport: "pending",
        "Bank statement": "rejected",
        Photo: "uploaded",
        Insurance: "verified",
      };
      for (const [label, state] of Object.entries(states)) {
        const row = rowOf(label);
        expect(row).toHaveAttribute("data-state", state);
        expect(within(row).getByTestId("document-square")).toHaveAttribute(
          "data-state",
          state,
        );
        expect(within(row).getByTestId("document-status")).toHaveAttribute(
          "data-state",
          state,
        );
      }
    });

    it("says nothing in the word Missing for a rejected row", async () => {
      await renderCard();
      expect(rowOf("Bank statement")).not.toHaveTextContent("Missing");
      expect(rowOf("Bank statement")).toHaveTextContent("Rejected");
    });

    it("keeps the request line in the words it has today", async () => {
      requests = [
        {
          id: 1,
          required_document_id: 901,
          state: "added_to_card",
          requested_by: "ruslana@example.test",
          requested_at: "2026-11-28T09:30:00Z",
        },
      ];
      await renderCard();
      await screen.findByText("Added by Ruslana · 28 Nov · now on the card");
    });

    it("draws neither the team's note nor the client's note in a row", async () => {
      documents = [
        slot({
          team_member_notes: "internal remark",
          client_notes: "note from the client",
        }),
      ];
      await renderCard();
      expect(screen.queryByText(/internal remark/)).toBeNull();
      expect(screen.queryByText(/note from the client/)).toBeNull();
    });
  });

  describe("the buttons of a row", () => {
    it("draws Upload on a pending and on a rejected row only, and only with staffUpload", async () => {
      const { unmount } = await renderCard({ staffUpload: true });
      expect(
        screen.getByRole("button", { name: "Upload Passport" }),
      ).toBeTruthy();
      expect(
        screen.getByRole("button", { name: "Upload Bank statement" }),
      ).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Upload Photo" })).toBeNull();
      expect(
        screen.queryByRole("button", { name: "Upload Insurance" }),
      ).toBeNull();
      unmount();
      await renderCard();
      expect(screen.queryByRole("button", { name: /^Upload/ })).toBeNull();
    });

    it("draws no Upload and no file input when read only", async () => {
      const { container } = await renderCard({
        staffUpload: true,
        readOnly: true,
      });
      expect(screen.queryByRole("button", { name: /^Upload/ })).toBeNull();
      expect(fileInput(container)).toBeNull();
    });

    it("draws Review on an uploaded row only, named after its document", async () => {
      await renderCard();
      expect(
        screen.getByRole("button", { name: "Review Photo" }).textContent,
      ).toBe("Review");
      for (const label of ["Passport", "Bank statement", "Insurance"]) {
        expect(
          screen.queryByRole("button", { name: `Review ${label}` }),
        ).toBeNull();
      }
    });

    it("opens the review dialog from Review", async () => {
      await renderCard();
      await user.click(screen.getByRole("button", { name: "Review Photo" }));
      expect(await screen.findByText("Review Document")).toBeTruthy();
    });

    it("draws no Review when read only", async () => {
      await renderCard({ readOnly: true });
      expect(screen.queryByRole("button", { name: "Review Photo" })).toBeNull();
    });

    it("keeps the eye, the bin and the pencil under today's names and conditions", async () => {
      requests = [
        {
          id: 1,
          required_document_id: 901,
          state: "case_only",
          requested_by: "ruslana@example.test",
          requested_at: "2026-11-28T09:30:00Z",
        },
        {
          id: 2,
          required_document_id: 903,
          state: "case_only",
          requested_by: "ruslana@example.test",
          requested_at: "2026-11-28T09:30:00Z",
        },
      ];
      await renderCard();
      await screen.findAllByRole("button", {
        name: "Correct the text for the client",
      });
      // The pencil: a request on a pending slot, not on an uploaded one.
      expect(
        within(rowOf("Passport")).getByRole("button", {
          name: "Correct the text for the client",
        }),
      ).toBeTruthy();
      expect(
        within(rowOf("Photo")).queryByRole("button", {
          name: "Correct the text for the client",
        }),
      ).toBeNull();
      // The eye: Review document when the client's file is there, Update status when not.
      expect(
        within(rowOf("Photo")).getByRole("button", { name: "Review document" }),
      ).toBeTruthy();
      expect(
        within(rowOf("Passport")).getByRole("button", {
          name: "Update status",
        }),
      ).toBeTruthy();
      expect(
        screen.getAllByRole("button", { name: "Delete document" }),
      ).toHaveLength(4);
    });

    it("asks before deleting the document and removes it only from its action", async () => {
      apiMock.delete.mockResolvedValue(undefined);
      await renderCard();

      await user.click(
        within(rowOf("Passport")).getByRole("button", {
          name: "Delete document",
        }),
      );

      expect(toastMock.fn).toHaveBeenCalledWith(
        "Remove this document requirement?",
        expect.objectContaining({
          action: expect.objectContaining({ label: "Remove" }),
        }),
      );
      expect(apiMock.delete).not.toHaveBeenCalled();

      const action = toastMock.fn.mock.calls[0][1].action;
      await action.onClick();

      expect(apiMock.delete).toHaveBeenCalledTimes(1);
      expect(apiMock.delete).toHaveBeenCalledWith(`${DOCS_URL}/901`);
      await waitFor(() => expect(screen.queryByText("Passport")).toBeNull());
      for (const label of ["Bank statement", "Photo", "Insurance"])
        expect(screen.getByText(label)).toBeTruthy();
    });

    it("corrects the client text from the pencil", async () => {
      const description = "The old wording for the client";
      documents = [slot({ description }), ...FOUR_STATES.slice(1)];
      requests = [
        {
          id: 1,
          required_document_id: 901,
          state: "case_only",
          requested_by: "ruslana@example.test",
          requested_at: "2026-11-28T09:30:00Z",
        },
      ];
      const corrected = { ...documents[0], description: "The new client text" };
      apiMock.patch.mockResolvedValue({ document: corrected });
      await renderCard();

      await user.click(
        within(rowOf("Passport")).getByRole("button", {
          name: "Correct the text for the client",
        }),
      );
      const field = await screen.findByLabelText("What the client reads");
      expect(field).toHaveValue(description);
      await user.clear(field);
      await user.type(field, "  The new client text  ");
      await user.click(screen.getByRole("button", { name: "Save text" }));

      await waitFor(() =>
        expect(apiMock.patch).toHaveBeenCalledWith(`${REQUESTS_URL}/1`, {
          client_text: "The new client text",
        }),
      );
      expect(toastMock.success).toHaveBeenCalledWith("Text corrected");
      expect(
        screen.queryByRole("heading", {
          name: "Correct the text for the client",
        }),
      ).toBeNull();
      expect(
        within(rowOf("Passport")).getByText("The new client text"),
      ).toBeTruthy();
    });

    it("draws none of the quiet buttons when read only", async () => {
      await renderCard({ readOnly: true });
      expect(
        screen.queryByRole("button", { name: "Delete document" }),
      ).toBeNull();
      expect(
        screen.queryByRole("button", { name: "Update status" }),
      ).toBeNull();
      expect(
        screen.queryByRole("button", { name: "Review document" }),
      ).toBeNull();
    });

    it("keeps the quiet buttons of a row in one box", async () => {
      await renderCard();
      const row = rowOf("Photo");
      const eye = within(row).getByRole("button", { name: "Review document" });
      const bin = within(row).getByRole("button", { name: "Delete document" });
      expect(eye.parentElement).toBe(bin.parentElement);
    });

    it("opens the review from the eye", async () => {
      await renderCard();
      await user.click(
        within(rowOf("Photo")).getByRole("button", { name: "Review document" }),
      );
      expect(await screen.findByText("Review Document")).toBeTruthy();
    });
  });

  describe("the footer", () => {
    it("opens the add dialog from + Add a document", async () => {
      await renderCard();
      await user.click(
        screen.getByRole("button", { name: "+ Add a document" }),
      );
      expect(await screen.findByText("Ask for a document")).toBeTruthy();
    });

    it("draws no + Add a document when read only", async () => {
      await renderCard({ readOnly: true });
      expect(
        screen.queryByRole("button", { name: "+ Add a document" }),
      ).toBeNull();
    });

    it("says the portal sentence with the client's whole name", async () => {
      await renderCard({ clientName: "I Wayan Example" });
      expect(
        screen.getByText(
          "I Wayan Example sees these same lines in the portal, in the client's wording.",
        ),
      ).toBeTruthy();
    });

    it("says the portal sentence without a name when none is given", async () => {
      await renderCard();
      expect(
        screen.getByText(
          "The client sees these same lines in the portal, in the client's wording.",
        ),
      ).toBeTruthy();
    });

    it("draws no portal sentence on a practice the portal does not list", async () => {
      await renderCard({ portalHidden: true });
      expect(screen.queryByText(PORTAL)).toBeNull();
    });

    it("draws no portal sentence with no slot", async () => {
      documents = [];
      await renderEmpty({ clientName: "Marco Bellini" });
      expect(screen.queryByText(PORTAL)).toBeNull();
    });
  });

  describe("the first load, the empty list and the failed read", () => {
    it("says Loading documents… while the first read is open, then draws the rows", async () => {
      let release: (docs: RequiredDocument[]) => void = () => {};
      apiMock.get.mockImplementation(async (url: string) => {
        if (url === DOCS_URL)
          return new Promise<RequiredDocument[]>((resolve) => {
            release = resolve;
          });
        return [];
      });
      render(<RequiredDocumentsCard practiceId={1324} cockpit />);
      await screen.findByText("Loading documents…");
      expect(screen.queryByText("No documents asked yet.")).toBeNull();
      expect(screen.getByRole("heading", { name: "Documents" })).toBeTruthy();
      release(FOUR_STATES);
      await screen.findAllByTestId("document-row");
      expect(screen.queryByText("Loading documents…")).toBeNull();
    });

    it("says No documents asked yet. after a read that succeeded with no slot", async () => {
      documents = [];
      await renderEmpty();
      expect(
        screen.queryByText("The documents could not be loaded."),
      ).toBeNull();
      expect(pill()).toBeNull();
    });

    it("says the read failed, with no pill and no portal sentence, and never the empty text", async () => {
      apiMock.get.mockImplementation(async (url: string) => {
        if (url === DOCS_URL) throw new Error("down");
        return [];
      });
      render(
        <RequiredDocumentsCard
          practiceId={1324}
          cockpit
          clientName="Marco Bellini"
        />,
      );
      await screen.findByText("The documents could not be loaded.");
      expect(screen.queryByText("No documents asked yet.")).toBeNull();
      expect(pill()).toBeNull();
      expect(screen.queryByText(PORTAL)).toBeNull();
      expect(
        screen.getByRole("button", { name: "+ Add a document" }),
      ).toBeTruthy();
    });

    it("keeps the failed-read text while an add is in flight after a failed first read", async () => {
      let docReads = 0;
      apiMock.get.mockImplementation(async (url: string) => {
        if (url === DOCS_URL) {
          docReads += 1;
          throw new Error("down");
        }
        return [];
      });
      let finish: (value: unknown) => void = () => {};
      apiMock.post.mockImplementation(
        () =>
          new Promise((resolve) => {
            finish = resolve;
          }),
      );
      render(<RequiredDocumentsCard practiceId={1324} cockpit />);
      await screen.findByText("The documents could not be loaded.");
      await user.click(
        screen.getByRole("button", { name: "+ Add a document" }),
      );
      await user.type(
        await screen.findByLabelText("Document"),
        "Marriage certificate",
      );
      await user.type(
        screen.getByLabelText("What the client reads"),
        "Send it",
      );
      await user.type(
        screen.getByLabelText("Why this case needs it"),
        "Needed",
      );
      await user.click(
        screen.getByRole("button", { name: "Ask for document" }),
      );
      await waitFor(() => expect(apiMock.post).toHaveBeenCalled());
      expect(
        screen.getByText("The documents could not be loaded."),
      ).toBeTruthy();
      expect(screen.queryByText("Loading documents…")).toBeNull();
      expect(docReads).toBeGreaterThan(0);
      finish({});
    });

    it("keeps the rows and says the list may be out of date after an upload whose reload fails", async () => {
      documents = FOUR_PENDING;
      const { container } = await renderCard({
        staffUpload: true,
        clientName: "Marco Bellini",
      });
      expect(pill()?.textContent).toBe("0 of 4 ready");
      expect(screen.getByText(PORTAL)).toBeTruthy();
      let reads = 0;
      apiMock.get.mockImplementation(async (url: string) => {
        if (url === DOCS_URL) {
          reads += 1;
          throw new Error("down");
        }
        return [];
      });
      await user.click(screen.getByRole("button", { name: "Upload Passport" }));
      await user.upload(fileInput(container), pdf());
      await screen.findByText("This list may be out of date. Reload the page.");
      expect(reads).toBe(1);
      expect(rows()).toHaveLength(4);
      expect(pill()).toBeNull();
      expect(screen.queryByText(PORTAL)).toBeNull();
      expect(
        screen.queryByText("The documents could not be loaded."),
      ).toBeNull();
      expect(
        screen.getByRole("button", { name: "+ Add a document" }),
      ).toBeTruthy();
    });

    it("draws no out-of-date line when there is no error", async () => {
      await renderCard();
      expect(screen.queryByText(/may be out of date/)).toBeNull();
    });
  });

  describe("an upload from the cockpit look", () => {
    it("sends one request, and the pill and the row's state follow without the first-load text", async () => {
      documents = FOUR_PENDING;
      const { container } = await renderCard({ staffUpload: true });
      expect(pill()?.textContent).toBe("0 of 4 ready");
      expect(rowOf("Passport")).toHaveAttribute("data-state", "pending");
      documents = [
        { ...PENDING, status: "uploaded", uploaded_by_client: true },
        ...FOUR_PENDING.slice(1),
      ];
      await user.click(screen.getByRole("button", { name: "Upload Passport" }));
      await user.upload(fileInput(container), pdf());
      await waitFor(() => expect(uploadCalls()).toHaveLength(1));
      expect(uploadCalls()[0][1]).toEqual({
        required_doc_id: 901,
        file: "aGVsbG8=",
        file_name: "passport-scan.pdf",
      });
      await waitFor(() => expect(pill()?.textContent).toBe("1 of 4 ready"));
      expect(rowOf("Passport")).toHaveAttribute("data-state", "uploaded");
      expect(
        within(rowOf("Passport")).getByTestId("document-status").textContent,
      ).toBe("To review");
      expect(screen.queryByText("Loading documents…")).toBeNull();
      expect(uploadCalls()).toHaveLength(1);
    });
  });

  describe("the stylesheet", () => {
    const OWN: Record<string, RegExp> = {
      pending: /var\(--bz-(copper|copper-text|accent)\)/,
      rejected: /var\(--bz-(copper|copper-text|accent)\)/,
      uploaded: /var\(--state-info\)/,
      verified: /var\(--state-success\)/,
      advisory: /var\(--state-warning\)/,
      done: /var\(--state-success\)/,
    };
    const FOREIGN: Record<string, string[]> = {
      pending: ["--state-info", "--state-success", "--state-warning"],
      rejected: ["--state-info", "--state-success", "--state-warning"],
      uploaded: [
        "--bz-copper",
        "--bz-accent",
        "--state-success",
        "--state-warning",
      ],
      verified: [
        "--bz-copper",
        "--bz-accent",
        "--state-info",
        "--state-warning",
      ],
      advisory: [
        "--bz-copper",
        "--bz-accent",
        "--state-info",
        "--state-success",
      ],
      done: ["--bz-copper", "--bz-accent", "--state-info", "--state-warning"],
    };

    it("lays the quiet buttons out on one line, in every width", () => {
      const boxes = stylesheet().rules.filter((rule) =>
        selectorsOf(rule).includes(".quiet"),
      );
      expect(boxes.some((rule) => !rule.nested)).toBe(true);
      expect(
        boxes
          .filter((rule) => !rule.nested)
          .map((rule) => rule.body)
          .join(""),
      ).toMatch(/display:\s*flex/);
      for (const rule of boxes)
        expect(rule.body, `${rule.selector} nested=${rule.nested}`).not.toMatch(
          /flex-direction:\s*column|flex-wrap:\s*wrap/,
        );
    });

    it("paints the base square with the wash", () => {
      const base = stylesheet().rules.filter(
        (rule) => rule.selector === ".square",
      );
      expect(base).toHaveLength(1);
      expect(base[0].body).toMatch(/background:\s*var\(--bz-wash\)/);
    });

    it("names a state token only in rules selected by [data-state]", () => {
      const baseRules = stylesheet().rules.filter(
        (rule) => !rule.selector.includes("[data-state"),
      );
      for (const rule of baseRules) {
        expect(rule.body, `${rule.selector} names a state token`).not.toMatch(
          /--bz-accent|--bz-copper-text|--state-info|--state-success|--state-warning/,
        );
        // The one copper rule outside a state is the design's copper line at the top
        // of the raised card: decoration of the card, not the colour of a state.
        if (/--bz-copper(?![\w-])/.test(rule.body))
          expect(rule.selector).toBe(".card::before");
      }
    });

    it.each(Object.keys(OWN))(
      "paints the state %s with its own token and no other state's",
      (state) => {
        const pool = stylesheet()
          .rules.filter((rule) =>
            rule.selector.includes(`[data-state="${state}"]`),
          )
          .map((rule) => rule.body)
          .join("\n");
        expect(pool).toMatch(OWN[state]);
        for (const token of FOREIGN[state]) {
          expect(pool, `${state} uses ${token}`).not.toContain(`var(${token}`);
        }
      },
    );

    it("selects the square, the row and the status by [data-state]", () => {
      const { rules } = stylesheet();
      const held = (state: string, part: RegExp) =>
        rules.some(
          (rule) =>
            rule.selector.includes(`[data-state="${state}"]`) &&
            part.test(rule.selector),
        );
      // The uploaded square keeps the neutral wash of the base rule.
      for (const state of ["pending", "rejected", "verified"])
        expect(held(state, /\.square/), `${state} square`).toBe(true);
      for (const state of ["pending", "rejected"])
        expect(held(state, /\.row/), `${state} row`).toBe(true);
      for (const state of ["pending", "rejected", "uploaded", "verified"])
        expect(held(state, /\.status/), `${state} status`).toBe(true);
    });

    it("holds no red, no hex and no colour function, and no named white or black", () => {
      const { text } = stylesheet();
      expect(text).not.toContain("--state-danger");
      expect(text).not.toContain("--bz-red");
      expect(text).not.toMatch(/#[0-9a-fA-F]{3,8}\b/i);
      expect(text).not.toMatch(
        /\b(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/i,
      );
      expect(text).not.toMatch(/(?<![\w-])(white|black)(?![\w-])/i);
    });

    it("keeps every declared font size at or above 11px", () => {
      const sizes = [
        ...stylesheet().text.matchAll(/font-size:\s*(\d+)px/g),
      ].map((match) => Number(match[1]));
      expect(sizes).not.toHaveLength(0);
      expect(Math.min(...sizes)).toBeGreaterThanOrEqual(11);
    });

    it("switches on the card's width with a container query", () => {
      const { text } = stylesheet();
      expect(text).toMatch(/container-type:\s*inline-size/);
      expect(text).toMatch(/@container \(max-width:\s*519px\)/);
    });

    it("draws the uploaded pill marker as the approved triangle", () => {
      const rule = stylesheet().rules.find(
        (candidate) =>
          candidate.selector === '.status[data-state="uploaded"]::before',
      );
      expect(rule).toBeDefined();
      expect(rule?.body).toMatch(
        /clip-path:\s*polygon\(0 0, 100% 50%, 0 100%\)/,
      );
      expect(rule?.body).toMatch(/width:\s*7px/);
      expect(rule?.body).toMatch(/height:\s*8px/);
      expect(rule?.body).toMatch(/border-radius:\s*0/);
      expect(rule?.body).not.toMatch(/background\s*:/);
    });
  });
});

describe("RequiredDocumentsCard legacy look, first load", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    documents = FOUR_STATES;
    requests = [];
    serve();
  });
  afterEach(() => {
    vi.restoreAllMocks();
    cleanup();
  });

  it("shows the spinner and the words Loading documents... while the first read is open", async () => {
    let release: (docs: RequiredDocument[]) => void = () => {};
    apiMock.get.mockImplementation(async (url: string) => {
      if (url === DOCS_URL)
        return new Promise<RequiredDocument[]>((resolve) => {
          release = resolve;
        });
      return [];
    });
    const { container } = render(<RequiredDocumentsCard practiceId={1324} />);
    await screen.findByText("Loading documents...");
    expect(container.querySelector(".animate-spin")).not.toBeNull();
    expect(screen.getByText("Required Documents")).toBeTruthy();
    expect(screen.queryByTestId("practice-documents-card")).toBeNull();
    release(FOUR_STATES);
    await screen.findByText("Passport");
    expect(screen.queryByText("Loading documents...")).toBeNull();
    expect(container.querySelector(".animate-spin")).toBeNull();
  });
});
