import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import {
  BROWSER_ZONES,
  asBrowserIn,
} from "@/app/(workspace)/clients/[id]/components/browserTimeZone.testutil";
import { VaultFileGrid } from "./VaultFileGrid";
import type { VaultFile } from "@/lib/schemas/vault";

function makeFile(overrides: Partial<VaultFile> = {}): VaultFile {
  return {
    id: 1,
    type: "passport",
    name: "file.pdf",
    status: "received",
    expiry_date: null,
    size_kb: 100,
    practice_id: null,
    practice_name: null,
    downloadable: false,
    created_at: "2026-04-18T00:00:00Z",
    ...overrides,
  };
}

describe("VaultFileGrid", () => {
  it("shows empty state when no files", () => {
    render(<VaultFileGrid files={[]} />);
    expect(screen.getByText(/No files in this view/i)).toBeInTheDocument();
  });

  it("renders one <li> per file", () => {
    const files = [
      makeFile({ id: 1, name: "a.pdf" }),
      makeFile({ id: 2, name: "b.pdf" }),
      makeFile({ id: 3, name: "c.pdf" }),
    ];
    render(<VaultFileGrid files={files} />);
    expect(screen.getByText("a.pdf")).toBeInTheDocument();
    expect(screen.getByText("b.pdf")).toBeInTheDocument();
    expect(screen.getByText("c.pdf")).toBeInTheDocument();
  });

  it("omits Download button when file is not downloadable", () => {
    const files = [makeFile({ downloadable: false })];
    render(<VaultFileGrid files={files} onDownload={() => {}} />);
    expect(
      screen.queryByRole("button", { name: /download/i }),
    ).not.toBeInTheDocument();
  });

  it("fires onDownload with file when Download clicked", () => {
    const onDownload = vi.fn();
    const file = makeFile({ id: 42, downloadable: true });
    render(<VaultFileGrid files={[file]} onDownload={onDownload} />);
    fireEvent.click(screen.getByRole("button", { name: /download/i }));
    expect(onDownload).toHaveBeenCalledTimes(1);
    expect(onDownload).toHaveBeenCalledWith(file);
  });

  // FASE 5 — purpose + soft-delete/restore
  it("renders the document purpose when present", () => {
    const file = makeFile({ purpose: "Passport for KITAS renewal" });
    render(<VaultFileGrid files={[file]} />);
    expect(screen.getByText(/Passport for KITAS renewal/)).toBeInTheDocument();
  });

  it("keeps final evidence downloadable without offering client removal", () => {
    const file = makeFile({ can_remove: false, downloadable: true });
    render(
      <VaultFileGrid files={[file]} onDelete={vi.fn()} onDownload={vi.fn()} />,
    );
    expect(screen.queryByRole("button", { name: /Remove/i })).toBeNull();
    expect(screen.getByRole("button", { name: /Download/i })).toBeVisible();
  });

  it("omits Remove button when onDelete is not provided", () => {
    render(<VaultFileGrid files={[makeFile()]} />);
    expect(
      screen.queryByRole("button", { name: /remove/i }),
    ).not.toBeInTheDocument();
  });

  it("fires onDelete and then shows an Undo affordance", async () => {
    const onDelete = vi.fn().mockResolvedValue(true);
    const onRestore = vi.fn().mockResolvedValue(true);
    const file = makeFile({ id: 7, name: "kitas.pdf" });
    render(
      <VaultFileGrid
        files={[file]}
        onDelete={onDelete}
        onRestore={onRestore}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /remove kitas\.pdf/i }));
    expect(onDelete).toHaveBeenCalledWith(file);
    // Undo card appears after the delete resolves
    const undo = await screen.findByRole("button", { name: /undo/i });
    fireEvent.click(undo);
    expect(onRestore).toHaveBeenCalledWith(file);
  });
});

describe("VaultFileGrid — Drive-style tiles and info panel", () => {
  it("every file is a tile with a thumbnail; no details panel until one is opened", () => {
    const files = [
      makeFile({ id: 1, name: "a.pdf" }),
      makeFile({ id: 2, name: "b.png", type: "photo" }),
    ];
    render(<VaultFileGrid files={files} />);
    const tiles = screen.getAllByTestId("vault-tile");
    expect(tiles).toHaveLength(2);
    for (const t of tiles) {
      expect(
        t.querySelector(
          '[data-testid="vault-thumb-icon"], [data-testid="vault-thumb-image"]',
        ),
      ).not.toBeNull();
    }
    expect(screen.queryByTestId("vault-info-panel")).toBeNull();
  });

  it("uses a real picture thumbnail only for small downloadable images", () => {
    render(
      <VaultFileGrid
        files={[
          makeFile({
            id: 5,
            name: "small.jpg",
            downloadable: true,
            size_kb: 300,
          }),
          makeFile({
            id: 6,
            name: "huge.jpg",
            downloadable: true,
            size_kb: 9000,
          }),
          makeFile({ id: 7, name: "doc.pdf", downloadable: true, size_kb: 10 }),
        ]}
      />,
    );
    const imgs = screen.getAllByTestId("vault-thumb-image");
    expect(imgs).toHaveLength(1);
    expect(imgs[0].getAttribute("src")).toBe(
      "/api/portal/documents/5/download",
    );
    expect(imgs[0].getAttribute("loading")).toBe("lazy");
  });

  it("opening a tile shows its details panel with type, size and note; closing hides it", () => {
    const file = makeFile({
      id: 9,
      name: "kitas.pdf",
      type: "nib",
      size_kb: 321,
      practice_name: "KITAS renewal",
      purpose: "for the sponsor",
    });
    render(<VaultFileGrid files={[file]} />);
    fireEvent.click(
      screen.getByRole("button", { name: /details of kitas\.pdf/i }),
    );
    const panel = screen.getByTestId("vault-info-panel");
    const rows = Array.from(panel.querySelectorAll("dt")).map(
      (d) => d.textContent,
    );
    expect(rows).toEqual(
      expect.arrayContaining(["Type", "Service", "Uploaded", "Size", "Status"]),
    );
    expect(panel.querySelector("dd")?.textContent).not.toBe("nib");
    expect(panel.textContent).toContain("321 KB");
    fireEvent.click(screen.getByRole("button", { name: /close details/i }));
    expect(screen.queryByTestId("vault-info-panel")).toBeNull();
  });

  it("closes the panel when the open file leaves the list", () => {
    const a = makeFile({ id: 1, name: "a.pdf" });
    const b = makeFile({ id: 2, name: "b.pdf" });
    const { rerender } = render(<VaultFileGrid files={[a, b]} />);
    fireEvent.click(screen.getByRole("button", { name: /details of a\.pdf/i }));
    expect(screen.getByTestId("vault-info-panel")).toBeTruthy();
    rerender(<VaultFileGrid files={[b]} />);
    expect(screen.queryByTestId("vault-info-panel")).toBeNull();
  });
});

describe("the days of a document in the vault", () => {
  const written = (value: string, timeZone: string) =>
    new Intl.DateTimeFormat(undefined, {
      day: "numeric",
      month: "short",
      year: "numeric",
      timeZone,
    }).format(new Date(value));

  it.each(BROWSER_ZONES)("expires on its own day in %s", (tz) => {
    const file = makeFile({
      expiry_date: "2027-01-01",
      // An upload of midnight UTC is still an instant.
      created_at: "2026-04-18T00:00:00+00:00",
    });
    asBrowserIn(tz, () => {
      render(<VaultFileGrid files={[file]} />);
      fireEvent.click(screen.getByRole("button", { name: /details/i }));
    });
    expect(screen.getByTestId("vault-tile")).toHaveTextContent(
      written("2026-04-18T00:00:00+00:00", tz),
    );
    expect(screen.getByText("Expires").nextElementSibling).toHaveTextContent(
      written("2027-01-01", "UTC"),
    );
    expect(screen.getByText("Uploaded").nextElementSibling).toHaveTextContent(
      written("2026-04-18T00:00:00+00:00", tz),
    );
  });
});
