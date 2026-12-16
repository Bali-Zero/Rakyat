/**
 * V8b: the sentence of a Custom practice, which has no service card. Names are invented.
 */
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  delete: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: apiMock };
});

vi.mock("sonner", () => ({
  toast: Object.assign(vi.fn(), {
    success: vi.fn(),
    error: vi.fn(),
    dismiss: vi.fn(),
  }),
}));

import { RequiredDocumentsCard } from "./RequiredDocumentsCard";

const SENTENCE =
  "No card for this service: the list below is what you asked for.";
const DOCS_URL = "/api/crm/practices/1324/required-documents";

type Props = Partial<React.ComponentProps<typeof RequiredDocumentsCard>>;

async function draw(props: Props) {
  render(<RequiredDocumentsCard practiceId={1324} {...props} />);
  await waitFor(() =>
    expect(
      apiMock.get.mock.calls.filter((call) => call[0] === DOCS_URL),
    ).toHaveLength(1),
  );
  await screen.findByText(/No documents asked yet|Required Documents/);
}

describe("the documents card of a practice with no card", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMock.get.mockResolvedValue([]);
  });
  afterEach(cleanup);

  it("cockpit: the sentence replaces the subtitle, with and without a client name", async () => {
    await draw({ cockpit: true, noCard: true, clientName: "I Wayan Example" });
    expect(screen.getByText(SENTENCE)).toBeTruthy();
    expect(screen.queryByText(/What this practice needs/)).toBeNull();
    expect(screen.getAllByText(SENTENCE)).toHaveLength(1);
    cleanup();
    apiMock.get.mockClear();
    await draw({ cockpit: true, noCard: true });
    expect(screen.getByText(SENTENCE)).toBeTruthy();
    expect(screen.queryByText(/What this practice needs/)).toBeNull();
    expect(screen.getAllByText(SENTENCE)).toHaveLength(1);
  });

  it("cockpit: without noCard the subtitle of today stays and the sentence is absent", async () => {
    await draw({ cockpit: true, clientName: "I Wayan Example" });
    expect(
      screen.getByText(
        "What this practice needs, and what we already hold for I Wayan Example",
      ),
    ).toBeTruthy();
    expect(screen.queryByText(SENTENCE)).toBeNull();
  });

  it("old look: the sentence goes on its own line under the title", async () => {
    await draw({ noCard: true });
    const line = screen.getByTestId("no-card-sentence");
    expect(line).toHaveTextContent(SENTENCE);
    expect(line.tagName).toBe("P");
    const title = screen.getByText("Required Documents");
    expect(title.contains(line)).toBe(false);
    expect(line.textContent).not.toContain("Required Documents");
  });

  it("old look: without noCard there is no sentence", async () => {
    await draw({});
    expect(screen.queryByTestId("no-card-sentence")).toBeNull();
    expect(screen.queryByText(SENTENCE)).toBeNull();
  });
});
