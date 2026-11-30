/**
 * The card also has: the rows of the service card that are not on the practice, one click
 * to add. Both looks. The test mocks `@/lib/api`, not the hook, and keeps the real ApiError.
 */
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";
import type {
  CardDocumentOffer,
  RequiredDocument,
} from "@/lib/types/required-documents";

const apiMock = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
const toastMock = vi.hoisted(() => ({
  success: vi.fn(),
  error: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: apiMock };
});

vi.mock("sonner", () => ({
  toast: Object.assign(vi.fn(), {
    dismiss: vi.fn(),
    success: toastMock.success,
    error: toastMock.error,
  }),
}));

import { RequiredDocumentsCard } from "./RequiredDocumentsCard";

const DOCS_URL = "/api/crm/practices/1324/required-documents";
const OFFERS_URL = "/api/crm/practices/1324/card-documents";

function offer(n: number, over: Partial<CardDocumentOffer> = {}) {
  return {
    document_type: `type_${n}`,
    label: `Offer label ${n}`,
    client_text: `Text for the client ${n}.`,
    condition_text: `only when case ${n} applies`,
    provider: "client",
    ...over,
  } as CardDocumentOffer;
}

function slot(): RequiredDocument {
  return {
    id: 5,
    practice_id: 1324,
    document_type: "passport",
    document_label: "Passport",
    description: "Valid passport copy",
    is_required: true,
    uploaded_by_client: false,
    uploaded_file_id: null,
    uploaded_at: null,
    client_notes: null,
    team_member_notes: null,
    status: "pending",
    created_at: "2026-11-28T09:30:00Z",
    updated_at: "2026-11-28T09:30:00Z",
  };
}

function serve(offers: CardDocumentOffer[] | "fail", available = true) {
  apiMock.get.mockImplementation(async (url: string) => {
    if (url === DOCS_URL) return [slot()];
    if (url === OFFERS_URL) {
      if (offers === "fail") throw new Error("404");
      return { available, documents: offers };
    }
    return [];
  });
}

const reads = (url: string) =>
  apiMock.get.mock.calls.filter(([u]) => u === url).length;

function conflict(code: string) {
  return new ApiError("conflict", 409, { detail: { code, message: code } });
}

const LOOKS: [string, boolean][] = [
  ["cockpit", true],
  ["legacy", false],
];

describe.each(LOOKS)(
  "RequiredDocumentsCard card offers (%s look)",
  (_n, cockpit) => {
    const mount = (props: { readOnly?: boolean } = {}) =>
      render(
        <RequiredDocumentsCard
          practiceId={1324}
          cockpit={cockpit}
          {...props}
        />,
      );

    beforeEach(() => {
      vi.clearAllMocks();
    });
    afterEach(cleanup);

    it("shows the count, the labels, the staff line, the client line and the provider tag", async () => {
      serve([
        offer(1, { provider: "sponsor" }),
        offer(2, { condition_text: null, provider: "us" }),
      ]);
      mount();
      const block = await screen.findByTestId("card-offers");
      expect(
        within(block).getByText("The card also has 2 documents"),
      ).toBeTruthy();
      expect(
        within(block).getByText(
          "Documents of this service that are not on this practice. Add the ones this case needs.",
        ),
      ).toBeTruthy();
      const rows = within(block).getAllByTestId("card-offer");
      expect(rows).toHaveLength(2);
      expect(within(rows[0]).getByText("Offer label 1")).toBeTruthy();
      expect(
        within(rows[0]).getByText("Only when case 1 applies"),
      ).toBeTruthy();
      expect(
        within(rows[0]).getByText("Client reads: Text for the client 1."),
      ).toBeTruthy();
      expect(within(rows[0]).getByText("From the sponsor")).toBeTruthy();
      expect(
        within(rows[1]).getByText("Asked of every applicant"),
      ).toBeTruthy();
      expect(within(rows[1]).getByText("We prepare it")).toBeTruthy();
      expect(
        within(rows[0]).getByRole("button", {
          name: "Add Offer label 1 to this practice",
        }),
      ).toBeTruthy();
    });

    it("words one document in the singular and tags the client provider", async () => {
      serve([offer(1)]);
      mount();
      const block = await screen.findByTestId("card-offers");
      expect(
        within(block).getByText("The card also has 1 document"),
      ).toBeTruthy();
      expect(within(block).getByText("From the client")).toBeTruthy();
    });

    it("is open with 4 offers and closed with 5", async () => {
      serve([1, 2, 3, 4].map((n) => offer(n)));
      mount();
      const four = (await screen.findByTestId(
        "card-offers",
      )) as HTMLDetailsElement;
      expect(four.open).toBe(true);
      cleanup();
      serve([1, 2, 3, 4, 5].map((n) => offer(n)));
      mount();
      const five = (await screen.findByTestId(
        "card-offers",
      )) as HTMLDetailsElement;
      expect(five.open).toBe(false);
    });

    it("shows no block without offers, when the card is not available, or when the read failed", async () => {
      for (const setup of [
        () => serve([]),
        () => serve([offer(1)], false),
        () => serve("fail"),
      ]) {
        apiMock.get.mockReset();
        setup();
        mount();
        await screen.findByText("Passport");
        await waitFor(() => expect(reads(OFFERS_URL)).toBe(1));
        expect(screen.queryByTestId("card-offers")).toBeNull();
        cleanup();
      }
    });

    it("shows no block on a read-only card", async () => {
      serve([offer(1)]);
      mount({ readOnly: true });
      await screen.findByText("Passport");
      await waitFor(() => expect(reads(OFFERS_URL)).toBe(1));
      expect(screen.queryByTestId("card-offers")).toBeNull();
    });

    it("posts the key once, disables every Add while pending, then confirms and reads again", async () => {
      serve([offer(1), offer(2)]);
      let release: (value: RequiredDocument) => void = () => {};
      apiMock.post.mockReturnValue(
        new Promise<RequiredDocument>((resolve) => {
          release = resolve;
        }),
      );
      mount();
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      const second = screen.getByRole("button", {
        name: "Add Offer label 2 to this practice",
      });
      fireEvent.click(first);
      await waitFor(() => expect(first.textContent).toBe("Adding…"));
      expect((first as HTMLButtonElement).disabled).toBe(true);
      expect((second as HTMLButtonElement).disabled).toBe(true);
      fireEvent.click(second);
      fireEvent.click(first);
      expect(apiMock.post).toHaveBeenCalledTimes(1);
      expect(apiMock.post).toHaveBeenCalledWith(OFFERS_URL, {
        document_type: "type_1",
      });
      const docsBefore = reads(DOCS_URL);
      serve([offer(2)]);
      release({ ...slot(), id: 9 });
      await waitFor(() =>
        expect(toastMock.success).toHaveBeenCalledWith("Offer label 1 added."),
      );
      await waitFor(() => expect(reads(DOCS_URL)).toBeGreaterThan(docsBefore));
      await waitFor(() =>
        expect(screen.getAllByTestId("card-offer")).toHaveLength(1),
      );
      expect(screen.queryByText("Offer label 1")).toBeNull();
    });

    const FAILURES: [string, () => Error, string, boolean][] = [
      [
        "already_on_practice",
        () => conflict("already_on_practice"),
        "This document is already on the practice.",
        true,
      ],
      [
        "practice_closed",
        () => conflict("practice_closed"),
        "This practice is closed: no document can be added.",
        false,
      ],
      [
        "no_card",
        () => conflict("no_card"),
        "The card of this service changed. Reload the page.",
        false,
      ],
      [
        "not_on_card",
        () => conflict("not_on_card"),
        "The card of this service changed. Reload the page.",
        false,
      ],
      [
        "403",
        () => new ApiError("forbidden", 403, { detail: "no" }),
        "You cannot add documents to this practice.",
        false,
      ],
      [
        "a network error",
        () => new Error("offline"),
        "The document was not added. Try again.",
        false,
      ],
    ];

    it.each(FAILURES)(
      "words the failure %s and reads again only for already_on_practice",
      async (_name, make, message, rereads) => {
        serve([offer(1)]);
        apiMock.post.mockRejectedValue(make());
        mount();
        const add = await screen.findByRole("button", {
          name: "Add Offer label 1 to this practice",
        });
        const docsBefore = reads(DOCS_URL);
        fireEvent.click(add);
        await waitFor(() =>
          expect(toastMock.error).toHaveBeenCalledWith(message),
        );
        expect(toastMock.success).not.toHaveBeenCalled();
        await waitFor(() =>
          expect(
            (
              screen.getByRole("button", {
                name: "Add Offer label 1 to this practice",
              }) as HTMLButtonElement
            ).disabled,
          ).toBe(false),
        );
        if (rereads) {
          await waitFor(() => expect(reads(DOCS_URL)).toBe(docsBefore + 1));
        } else {
          await new Promise((resolve) => setTimeout(resolve, 20));
          expect(reads(DOCS_URL)).toBe(docsBefore);
        }
      },
    );
  },
);
