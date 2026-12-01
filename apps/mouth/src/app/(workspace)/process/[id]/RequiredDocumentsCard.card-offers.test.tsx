/**
 * The card also has: the rows of the service card that are not on the practice, one click
 * to add. Both looks. The test mocks `@/lib/api`, not the hook, and keeps the real ApiError.
 */
import {
  act,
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

const offersOverride = vi.hoisted(() => ({
  offers: null as unknown[] | null,
}));

vi.mock("@/lib/hooks/useRequiredDocuments", async (importOriginal) => {
  const original =
    await importOriginal<typeof import("@/lib/hooks/useRequiredDocuments")>();
  return {
    ...original,
    useRequiredDocuments: (
      options: Parameters<typeof original.useRequiredDocuments>[0],
    ) => {
      const hook = original.useRequiredDocuments(options);
      return offersOverride.offers
        ? {
            ...hook,
            cardOffers: offersOverride.offers as typeof hook.cardOffers,
          }
        : hook;
    },
  };
});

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

function serve(
  offers: CardDocumentOffer[] | "fail" | unknown[],
  available = true,
  docs: RequiredDocument[] = [slot()],
) {
  apiMock.get.mockImplementation(async (url: string) => {
    if (url === DOCS_URL) return docs;
    if (url === OFFERS_URL) {
      if (offers === "fail") throw new Error("404");
      return { available, documents: offers };
    }
    return [];
  });
}

function deferredAnswer() {
  let resolve!: (value: unknown) => void;
  const promise = new Promise<unknown>((res) => {
    resolve = res;
  });
  return { promise, resolve };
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

    const actEnv = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
    let actWas: boolean | undefined;
    beforeEach(() => {
      vi.clearAllMocks();
      offersOverride.offers = null;
      actWas = actEnv.IS_REACT_ACT_ENVIRONMENT;
    });
    afterEach(() => {
      cleanup();
      actEnv.IS_REACT_ACT_ENVIRONMENT = actWas;
    });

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
          "Documents of this service that are not on this practice. An older practice may already hold one under another name: check the list before adding.",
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
      const created = {
        ...slot(),
        id: 9,
        document_label: "Offer label 1",
      };
      serve([offer(2)], true, [created, slot()]);
      release(created);
      await waitFor(() =>
        expect(toastMock.success).toHaveBeenCalledWith("Offer label 1 added."),
      );
      await waitFor(() => expect(reads(DOCS_URL)).toBe(docsBefore + 1));
      await waitFor(() =>
        expect(screen.getAllByTestId("card-offer")).toHaveLength(1),
      );
      const added = screen.getByText("Offer label 1");
      const passport = screen.getByText("Passport");
      expect(
        added.compareDocumentPosition(passport) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    });

    it.each([
      ["a null entry", [null]],
      ["an entry without a label", [{ ...offer(1), label: undefined }]],
      ["an entry with an empty key", [{ ...offer(1), document_type: "" }]],
      ["an unknown provider", [{ ...offer(1), provider: "bank" }]],
      ["a numeric condition", [{ ...offer(1), condition_text: 7 }]],
      ["one bad entry among good ones", [offer(1), null, offer(2)]],
    ])("shows no block and no crash for %s", async (_name, documents) => {
      serve(documents);
      mount();
      await screen.findByText("Passport");
      await waitFor(() => expect(reads(OFFERS_URL)).toBe(1));
      expect(screen.queryByTestId("card-offers")).toBeNull();
      expect(screen.getByText("Passport")).toBeTruthy();
    });

    it("keeps every Add disabled until the offers read of the add's reload settled", async () => {
      serve([offer(1), offer(2)]);
      apiMock.post.mockResolvedValue({ ...slot(), id: 9 });
      mount();
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      let release: (body: unknown) => void = () => {};
      apiMock.get.mockImplementation((url: string) => {
        if (url === OFFERS_URL)
          return new Promise((resolve) => {
            release = resolve;
          });
        return Promise.resolve(url === DOCS_URL ? [slot()] : []);
      });
      fireEvent.click(first);
      await waitFor(() => expect(reads(OFFERS_URL)).toBe(2));
      await new Promise((resolve) => setTimeout(resolve, 20));
      expect(toastMock.success).not.toHaveBeenCalled();
      expect(
        (first as HTMLButtonElement).disabled &&
          (
            screen.getByRole("button", {
              name: "Add Offer label 2 to this practice",
            }) as HTMLButtonElement
          ).disabled,
      ).toBe(true);
      fireEvent.click(first);
      expect(apiMock.post).toHaveBeenCalledTimes(1);
      release({ available: true, documents: [offer(2)] });
      await waitFor(() => expect(toastMock.success).toHaveBeenCalledTimes(1));
      await waitFor(() =>
        expect(
          screen.queryByRole("button", { name: /Offer label 1/ }),
        ).toBeNull(),
      );
      expect(apiMock.post).toHaveBeenCalledTimes(1);
      expect(reads(OFFERS_URL)).toBe(2);
    });

    it("leaves the focus where the consultant put it", async () => {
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
      first.focus();
      fireEvent.click(first);
      await waitFor(() => expect(first.getAttribute("aria-busy")).toBe("true"));
      const elsewhere = screen.getByRole("button", {
        name: cockpit ? "+ Add a document" : /^add$/i,
      });
      elsewhere.focus();
      expect(document.activeElement).toBe(elsewhere);
      serve([offer(2)]);
      release({ ...slot(), id: 9 });
      await waitFor(() => expect(toastMock.success).toHaveBeenCalledTimes(1));
      await waitFor(() =>
        expect(screen.getAllByTestId("card-offer")).toHaveLength(1),
      );
      expect(document.activeElement).toBe(elsewhere);
    });

    it("hands the focus over only when the add has settled", async () => {
      const three = [1, 2, 3].map((n) => offer(n));
      serve(three);
      let release: (value: RequiredDocument) => void = () => {};
      apiMock.post.mockReturnValue(
        new Promise<RequiredDocument>((resolve) => {
          release = resolve;
        }),
      );
      const view = mount();
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      first.focus();
      fireEvent.click(first);
      await waitFor(() => expect(first.getAttribute("aria-busy")).toBe("true"));
      offersOverride.offers = [offer(2), offer(3)];
      view.rerender(
        <RequiredDocumentsCard practiceId={1324} cockpit={cockpit} />,
      );
      const second = await screen.findByRole("button", {
        name: "Add Offer label 2 to this practice",
      });
      await waitFor(() =>
        expect(
          screen.queryByRole("button", { name: /Offer label 1/ }),
        ).toBeNull(),
      );
      expect((second as HTMLButtonElement).disabled).toBe(true);
      expect(document.activeElement).toBe(document.body);
      serve([offer(2), offer(3)]);
      await act(async () => {
        release({ ...slot(), id: 9 });
      });
      await waitFor(() =>
        expect((second as HTMLButtonElement).disabled).toBe(false),
      );
      await waitFor(() => expect(document.activeElement).toBe(second));
    });

    it("keeps the plan until the row leaves when the offers answer after the add settled", async () => {
      serve([offer(1), offer(2)]);
      apiMock.post.mockResolvedValue({ ...slot(), id: 9 });
      const view = mount();
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      first.focus();
      fireEvent.click(first);
      await waitFor(() => expect(toastMock.success).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(first.textContent).toBe("Add"));
      (document.activeElement as HTMLElement).blur();
      expect(document.activeElement).toBe(document.body);
      offersOverride.offers = [offer(2)];
      view.rerender(
        <RequiredDocumentsCard practiceId={1324} cockpit={cockpit} />,
      );
      const second = await screen.findByRole("button", {
        name: "Add Offer label 2 to this practice",
      });
      await waitFor(() => expect(document.activeElement).toBe(second));
    });

    it("drops the plan when the consultant moved the focus before the row left", async () => {
      serve([offer(1), offer(2)]);
      apiMock.post.mockResolvedValue({ ...slot(), id: 9 });
      const view = mount();
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      first.focus();
      fireEvent.click(first);
      await waitFor(() => expect(toastMock.success).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(first.textContent).toBe("Add"));
      const elsewhere = screen.getByRole("button", {
        name: cockpit ? "+ Add a document" : /^add$/i,
      });
      elsewhere.focus();
      offersOverride.offers = [offer(2)];
      view.rerender(
        <RequiredDocumentsCard practiceId={1324} cockpit={cockpit} />,
      );
      await waitFor(() =>
        expect(screen.getAllByTestId("card-offer")).toHaveLength(1),
      );
      expect(document.activeElement).toBe(elsewhere);
    });

    it("keeps the plan when an effect of an earlier commit runs between the click and its render", async () => {
      const offersRead = deferredAnswer();
      apiMock.get.mockImplementation(async (url: string) => {
        if (url === DOCS_URL) return [slot()];
        if (url === OFFERS_URL) return offersRead.promise;
        return [];
      });
      apiMock.post.mockResolvedValue({ ...slot(), id: 9 });
      mount();
      await screen.findByText("Passport");
      // The offers answer outside act, as a network answer does: the commit
      // shows the rows at once and its passive effect is still waiting.
      actEnv.IS_REACT_ACT_ENVIRONMENT = false;
      const appeared = new Promise<void>((resolve) => {
        const watch = new MutationObserver(() => {
          if (screen.queryByTestId("card-offers")) {
            watch.disconnect();
            resolve();
          }
        });
        watch.observe(document.body, { childList: true, subtree: true });
      });
      offersRead.resolve({ available: true, documents: [offer(1), offer(2)] });
      await appeared;
      actEnv.IS_REACT_ACT_ENVIRONMENT = actWas;
      const last = screen.getByRole("button", {
        name: "Add Offer label 2 to this practice",
      });
      last.focus();
      serve([offer(1)]);
      fireEvent.click(last);
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      await waitFor(() => expect(document.activeElement).toBe(first));
    });

    it("marks the pending button aria-busy and names it Adding with its label", async () => {
      serve([offer(1), offer(2)]);
      apiMock.post.mockReturnValue(new Promise(() => {}));
      mount();
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      expect(first.getAttribute("aria-busy")).toBeNull();
      fireEvent.click(first);
      await waitFor(() => expect(first.getAttribute("aria-busy")).toBe("true"));
      expect(first.getAttribute("aria-label")).toBe(
        "Adding Offer label 1 to this practice",
      );
      expect(first.textContent).toBe("Adding…");
      expect(
        screen
          .getByRole("button", { name: "Add Offer label 2 to this practice" })
          .getAttribute("aria-busy"),
      ).toBeNull();
    });

    it("moves the focus to the next row's Add, then to the add-document button after the last", async () => {
      serve([offer(1), offer(2)]);
      apiMock.post.mockResolvedValue({ ...slot(), id: 9 });
      mount();
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      first.focus();
      serve([offer(2)]);
      fireEvent.click(first);
      const second = await screen.findByRole("button", {
        name: "Add Offer label 2 to this practice",
      });
      await waitFor(() => expect(document.activeElement).toBe(second));
      serve([]);
      fireEvent.click(second);
      await waitFor(() =>
        expect(screen.queryByTestId("card-offers")).toBeNull(),
      );
      const addDocument = screen.getByRole("button", {
        name: cockpit ? "+ Add a document" : /^add$/i,
      });
      await waitFor(() => expect(document.activeElement).toBe(addDocument));
    });

    it("moves the focus to the previous row when the last row of several is added", async () => {
      serve([offer(1), offer(2)]);
      apiMock.post.mockResolvedValue({ ...slot(), id: 9 });
      mount();
      const second = await screen.findByRole("button", {
        name: "Add Offer label 2 to this practice",
      });
      second.focus();
      serve([offer(1)]);
      fireEvent.click(second);
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      await waitFor(() => expect(document.activeElement).toBe(first));
    });

    it("moves the focus to the nearest previous row, not the first, when the last of three is added", async () => {
      serve([offer(1), offer(2), offer(3)]);
      apiMock.post.mockResolvedValue({ ...slot(), id: 9 });
      mount();
      const third = await screen.findByRole("button", {
        name: "Add Offer label 3 to this practice",
      });
      third.focus();
      serve([offer(1), offer(2)]);
      fireEvent.click(third);
      const second = await screen.findByRole("button", {
        name: "Add Offer label 2 to this practice",
      });
      await waitFor(() => expect(document.activeElement).toBe(second));
    });

    it("moves the focus to the third row when the middle of three is added", async () => {
      serve([offer(1), offer(2), offer(3)]);
      apiMock.post.mockResolvedValue({ ...slot(), id: 9 });
      mount();
      const middle = await screen.findByRole("button", {
        name: "Add Offer label 2 to this practice",
      });
      middle.focus();
      serve([offer(1), offer(3)]);
      fireEvent.click(middle);
      const third = await screen.findByRole("button", {
        name: "Add Offer label 3 to this practice",
      });
      await waitFor(() => expect(document.activeElement).toBe(third));
    });

    it("names the pending button Adding while it runs and Add at rest", async () => {
      serve([offer(1)]);
      let release: (value: RequiredDocument) => void = () => {};
      apiMock.post.mockReturnValue(
        new Promise<RequiredDocument>((resolve) => {
          release = resolve;
        }),
      );
      mount();
      fireEvent.click(
        await screen.findByRole("button", {
          name: "Add Offer label 1 to this practice",
        }),
      );
      expect(
        await screen.findByRole("button", {
          name: "Adding Offer label 1 to this practice",
        }),
      ).toBeTruthy();
      serve([]);
      await act(async () => {
        release({ ...slot(), id: 9 });
      });
      await waitFor(() =>
        expect(screen.queryByTestId("card-offers")).toBeNull(),
      );
    });

    it("keeps the add pending until the offers of the stale re-read answered, then hands the focus over", async () => {
      serve([offer(1), offer(2)]);
      apiMock.post.mockRejectedValue(conflict("already_on_practice"));
      mount();
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      first.focus();
      const offersRead = deferredAnswer();
      apiMock.get.mockImplementation(async (url: string) => {
        if (url === DOCS_URL) return [slot()];
        if (url === OFFERS_URL) return offersRead.promise;
        return [];
      });
      const docsBefore = reads(DOCS_URL);
      const offersBefore = reads(OFFERS_URL);
      fireEvent.click(first);
      await waitFor(() => expect(reads(OFFERS_URL)).toBe(offersBefore + 1));
      await waitFor(() => expect(reads(DOCS_URL)).toBe(docsBefore + 1));
      await waitFor(() => expect(toastMock.error).toHaveBeenCalledTimes(1));
      await act(async () => {});
      const pending = screen.getByRole("button", {
        name: "Adding Offer label 1 to this practice",
      });
      expect((pending as HTMLButtonElement).disabled).toBe(true);
      await act(async () => {
        offersRead.resolve({ available: true, documents: [offer(2)] });
      });
      const second = await screen.findByRole("button", {
        name: "Add Offer label 2 to this practice",
      });
      await waitFor(() => expect(document.activeElement).toBe(second));
    });

    it("clears the plan after the hand-off: a later change of the offers does not move the focus", async () => {
      serve([offer(1), offer(2), offer(3)]);
      apiMock.post.mockResolvedValue({ ...slot(), id: 9 });
      const view = mount();
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      first.focus();
      serve([offer(2), offer(3)]);
      fireEvent.click(first);
      const second = await screen.findByRole("button", {
        name: "Add Offer label 2 to this practice",
      });
      await waitFor(() => expect(document.activeElement).toBe(second));
      (document.activeElement as HTMLElement).blur();
      expect(document.activeElement).toBe(document.body);
      offersOverride.offers = [offer(3)];
      view.rerender(
        <RequiredDocumentsCard practiceId={1324} cockpit={cockpit} />,
      );
      await waitFor(() =>
        expect(screen.getAllByTestId("card-offer")).toHaveLength(1),
      );
      expect(document.activeElement).toBe(document.body);
    });

    it("clears the plan when no hand-off happened because the focus was elsewhere", async () => {
      serve([offer(1), offer(2), offer(3)]);
      apiMock.post.mockResolvedValue({ ...slot(), id: 9 });
      const view = mount();
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      first.focus();
      let release: (value: RequiredDocument) => void = () => {};
      apiMock.post.mockReturnValue(
        new Promise<RequiredDocument>((resolve) => {
          release = resolve;
        }),
      );
      fireEvent.click(first);
      await waitFor(() => expect(first.getAttribute("aria-busy")).toBe("true"));
      const elsewhere = screen.getByRole("button", {
        name: cockpit ? "+ Add a document" : /^add$/i,
      });
      elsewhere.focus();
      serve([offer(2), offer(3)]);
      await act(async () => {
        release({ ...slot(), id: 9 });
      });
      await waitFor(() =>
        expect(screen.getAllByTestId("card-offer")).toHaveLength(2),
      );
      expect(document.activeElement).toBe(elsewhere);
      elsewhere.blur();
      expect(document.activeElement).toBe(document.body);
      offersOverride.offers = [offer(3)];
      view.rerender(
        <RequiredDocumentsCard practiceId={1324} cockpit={cockpit} />,
      );
      await waitFor(() =>
        expect(screen.getAllByTestId("card-offer")).toHaveLength(1),
      );
      expect(document.activeElement).toBe(document.body);
    });

    it("keeps the focus plan after already_on_practice and moves to the next row when the re-read removes the row", async () => {
      serve([offer(1), offer(2), offer(3)]);
      apiMock.post.mockRejectedValue(conflict("already_on_practice"));
      mount();
      const first = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      first.focus();
      serve([offer(2), offer(3)]);
      fireEvent.click(first);
      const second = await screen.findByRole("button", {
        name: "Add Offer label 2 to this practice",
      });
      await waitFor(() => expect(document.activeElement).toBe(second));
    });

    it("moves the focus to the add-document button when a stale refusal's re-read empties the block", async () => {
      serve([offer(1)]);
      apiMock.post.mockRejectedValue(conflict("not_on_card"));
      mount();
      const only = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      only.focus();
      serve([]);
      fireEvent.click(only);
      await waitFor(() =>
        expect(screen.queryByTestId("card-offers")).toBeNull(),
      );
      const addDocument = screen.getByRole("button", {
        name: cockpit ? "+ Add a document" : /^add$/i,
      });
      await waitFor(() => expect(document.activeElement).toBe(addDocument));
    });

    const REFUSALS: [string, () => Error][] = [
      ["practice_closed", () => conflict("practice_closed")],
      ["a 403", () => new ApiError("forbidden", 403, { detail: "no" })],
      ["a network error", () => new Error("offline")],
    ];

    describe.each(REFUSALS)("after %s that leaves the row", (_n, make) => {
      const refuse = async () => {
        serve([offer(1), offer(2)]);
        let fail: (reason: unknown) => void = () => {};
        apiMock.post.mockReturnValue(
          new Promise((_resolve, reject) => {
            fail = reject;
          }),
        );
        mount();
        const first = await screen.findByRole("button", {
          name: "Add Offer label 1 to this practice",
        });
        first.focus();
        fireEvent.click(first);
        await waitFor(() =>
          expect(first.getAttribute("aria-busy")).toBe("true"),
        );
        return { first, fail: () => fail(make()) };
      };

      it("puts the focus back on the clicked button when it fell on the body", async () => {
        const { first, fail } = await refuse();
        // jsdom keeps the focus on a disabled button: drop it as a browser would
        const probe = document.createElement("input");
        document.body.appendChild(probe);
        probe.focus();
        probe.remove();
        expect(document.activeElement).toBe(document.body);
        await act(async () => {
          fail();
        });
        await waitFor(() => expect(toastMock.error).toHaveBeenCalledTimes(1));
        await waitFor(() =>
          expect((first as HTMLButtonElement).disabled).toBe(false),
        );
        await waitFor(() => expect(document.activeElement).toBe(first));
      });

      it("leaves the focus where the consultant moved it meanwhile", async () => {
        const { first, fail } = await refuse();
        const elsewhere = screen.getByRole("button", {
          name: cockpit ? "+ Add a document" : /^add$/i,
        });
        elsewhere.focus();
        await act(async () => {
          fail();
        });
        await waitFor(() => expect(toastMock.error).toHaveBeenCalledTimes(1));
        await waitFor(() =>
          expect((first as HTMLButtonElement).disabled).toBe(false),
        );
        expect(document.activeElement).toBe(elsewhere);
      });
    });

    it("keeps what the consultant did by hand when the count crosses four", async () => {
      const five = [1, 2, 3, 4, 5].map((n) => offer(n));
      const four = five.slice(1);
      const toggle = (block: HTMLElement, open: boolean) => {
        (block as HTMLDetailsElement).open = open;
        fireEvent(block, new Event("toggle"));
      };
      const addFirst = async (rest: CardDocumentOffer[]) => {
        serve(rest);
        fireEvent.click(
          screen.getByRole("button", {
            name: "Add Offer label 1 to this practice",
          }),
        );
        await waitFor(() =>
          expect(screen.getAllByTestId("card-offer")).toHaveLength(rest.length),
        );
        return screen.getByTestId("card-offers") as HTMLDetailsElement;
      };
      apiMock.post.mockResolvedValue({ ...slot(), id: 9 });

      serve(five);
      mount();
      let block = await screen.findByTestId("card-offers");
      expect((block as HTMLDetailsElement).open).toBe(false);
      toggle(block, true);
      toggle(block, false);
      expect((await addFirst(four)).open).toBe(false);
      cleanup();

      vi.clearAllMocks();
      apiMock.post.mockResolvedValue({ ...slot(), id: 9 });
      serve(five);
      mount();
      block = await screen.findByTestId("card-offers");
      toggle(block, true);
      expect((await addFirst(four)).open).toBe(true);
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
        true,
      ],
      [
        "no_card",
        () => conflict("no_card"),
        "The card of this service changed. The list is being refreshed.",
        true,
      ],
      [
        "not_on_card",
        () => conflict("not_on_card"),
        "The card of this service changed. The list is being refreshed.",
        true,
      ],
      [
        "404",
        () => new ApiError("gone", 404, { detail: "no" }),
        "This practice is no longer available.",
        false,
      ],
      [
        "403",
        () => new ApiError("forbidden", 403, { detail: "no" }),
        "You cannot add documents to this practice.",
        false,
      ],
      [
        "a 500",
        () => new ApiError("boom", 500, { detail: "server" }),
        "The document was not added. Try again.",
        false,
      ],
      [
        "a 422",
        () => new ApiError("malformed", 422, { detail: "bad key" }),
        "The document was not added. Try again.",
        false,
      ],
      [
        "a 409 with an unknown code",
        () => conflict("something_new"),
        "The document was not added. Try again.",
        false,
      ],
      [
        "a network error",
        () => new Error("offline"),
        "The document was not added. Try again.",
        false,
      ],
    ];

    it("re-reads quietly after already_on_practice: the rows stay and no spinner shows", async () => {
      serve([offer(1)]);
      apiMock.post.mockRejectedValue(conflict("already_on_practice"));
      mount();
      const add = await screen.findByRole("button", {
        name: "Add Offer label 1 to this practice",
      });
      let release: (rows: RequiredDocument[]) => void = () => {};
      apiMock.get.mockImplementation((url: string) => {
        if (url === DOCS_URL)
          return new Promise((resolve) => {
            release = resolve;
          });
        return Promise.resolve(
          url === OFFERS_URL ? { available: true, documents: [offer(1)] } : [],
        );
      });
      const docsBefore = reads(DOCS_URL);
      fireEvent.click(add);
      await waitFor(() => expect(reads(DOCS_URL)).toBe(docsBefore + 1));
      await new Promise((resolve) => setTimeout(resolve, 20));
      expect(document.body.textContent).not.toContain("Loading documents");
      expect(screen.getByText("Passport")).toBeTruthy();
      await act(async () => {
        release([slot()]);
        await new Promise((resolve) => setTimeout(resolve, 10));
      });
    });

    it.each(FAILURES)(
      "words the failure %s and reads again only when the block is stale",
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

describe("RequiredDocumentsCard card offers (legacy look only)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });
  afterEach(cleanup);

  it("lets an unbroken label wrap", async () => {
    serve([offer(1)]);
    render(<RequiredDocumentsCard practiceId={1324} />);
    const label = await screen.findByText("Offer label 1");
    expect(label.parentElement?.className).toContain(
      "[overflow-wrap:anywhere]",
    );
  });
});
