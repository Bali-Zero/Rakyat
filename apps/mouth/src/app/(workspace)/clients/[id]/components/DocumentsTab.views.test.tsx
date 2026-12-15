import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ClientDocument } from "@/lib/api/crm/crm.types";
import { CLIENT_DOCUMENTS_VIEW_MODE_KEY } from "@/lib/utils/view-mode-storage";
import { safeStorage } from "@/lib/utils/storage";
import { DocumentsTab } from "./DocumentsTab";
import { getDocumentThumbnailUrl } from "./utils";

vi.mock("@/lib/api", () => ({
  api: { crm: { deleteDocument: vi.fn() } },
}));

vi.mock("sonner", () => ({
  toast: Object.assign(vi.fn(), {
    success: vi.fn(),
    error: vi.fn(),
    dismiss: vi.fn(),
  }),
}));

const doc = (
  overrides: Partial<ClientDocument> & { id: number },
): ClientDocument => ({
  client_id: 1,
  document_type: "passport",
  document_category: "personal",
  file_name: `doc-${overrides.id}.pdf`,
  ...overrides,
});

const documents = [
  doc({ id: 1, file_id: "drive-1", file_name: "passport.pdf" }),
  doc({ id: 2, file_name: "no-file.png" }),
];

const renderTab = () =>
  render(
    <DocumentsTab
      clientId={1}
      documents={documents}
      documentsByCategory={{ personal: documents }}
      formatDate={(d) => d}
      onAddClick={vi.fn()}
      onEditClick={vi.fn()}
      onRefresh={vi.fn()}
    />,
  );

const viewButtons = () =>
  within(screen.getByRole("group", { name: "Document views" })).getAllByRole(
    "button",
  );

afterEach(() => {
  safeStorage.removeItem(CLIENT_DOCUMENTS_VIEW_MODE_KEY);
});

describe("getDocumentThumbnailUrl", () => {
  it("points at the thumbnail route of the same file the row opens", () => {
    expect(getDocumentThumbnailUrl({ file_id: "drive-1" })).toBe(
      "/api/documents/thumbnail/drive-1",
    );
  });

  it("is null when the row has no Drive file", () => {
    expect(getDocumentThumbnailUrl({})).toBeNull();
  });
});

describe("DocumentsTab — view switcher", () => {
  it("offers three views and starts on Table", () => {
    renderTab();
    expect(viewButtons()).toHaveLength(3);
    expect(screen.getByRole("button", { name: "Table view" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.queryByTestId("documents-view-list")).toBeNull();
    expect(screen.queryByTestId("documents-view-thumbnails")).toBeNull();
  });

  it("List renders one item per document and keeps every action", () => {
    renderTab();
    fireEvent.click(screen.getByRole("button", { name: "List view" }));
    const list = screen.getByTestId("documents-view-list");
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(
      within(list).getAllByRole("button", { name: /^Edit / }),
    ).toHaveLength(2);
    expect(
      within(list).getAllByRole("button", { name: /^Archive / }),
    ).toHaveLength(2);
    expect(screen.getByRole("button", { name: "List view" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("Thumbnails shows a Drive preview when the file exists and an icon otherwise", () => {
    const { container } = renderTab();
    fireEvent.click(screen.getByRole("button", { name: "Thumbnails view" }));
    const grid = screen.getByTestId("documents-view-thumbnails");
    expect(within(grid).getAllByRole("listitem")).toHaveLength(2);
    const imgs = container.querySelectorAll(
      '[data-testid="document-thumb-image"]',
    );
    expect(imgs).toHaveLength(1);
    expect(imgs[0].getAttribute("src")).toBe(
      "/api/documents/thumbnail/drive-1",
    );
    expect(
      container.querySelectorAll('[data-testid="document-thumb-icon"]'),
    ).toHaveLength(1);
  });

  it("a thumbnail Drive refuses falls back to the icon", () => {
    const { container } = renderTab();
    fireEvent.click(screen.getByRole("button", { name: "Thumbnails view" }));
    const img = container.querySelector('[data-testid="document-thumb-image"]');
    expect(img).not.toBeNull();
    fireEvent.error(img!);
    expect(
      container.querySelectorAll('[data-testid="document-thumb-image"]'),
    ).toHaveLength(0);
    expect(
      container.querySelectorAll('[data-testid="document-thumb-icon"]'),
    ).toHaveLength(2);
  });

  it("remembers the chosen view across mounts", () => {
    const first = renderTab();
    fireEvent.click(screen.getByRole("button", { name: "Thumbnails view" }));
    first.unmount();
    renderTab();
    expect(
      screen.getByRole("button", { name: "Thumbnails view" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("documents-view-thumbnails")).toBeInTheDocument();
  });
});
