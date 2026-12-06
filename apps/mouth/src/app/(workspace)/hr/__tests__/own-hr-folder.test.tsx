import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/logger", () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

import type { HrFolder } from "@/lib/api/hr/hr";
import { tokenFor } from "@/lib/auth/session-test-utils";
import { OwnHrFolder } from "../_components/own-hr-folder";

interface Pending {
  auth: string | undefined;
  path: string;
  resolve: (body: unknown, status?: number) => void;
}
let pending: Pending[];

function mockTransport() {
  pending = [];
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const url = new URL(
      input instanceof Request ? input.url : String(input),
      window.location.origin,
    );
    if (!url.pathname.endsWith("/hr/me/folder"))
      throw new Error(`Unexpected request: ${url.pathname}`);
    const headers = (init as { headers: Record<string, string> }).headers;
    return new Promise<Response>((resolve) => {
      pending.push({
        auth: headers["Authorization"],
        path: url.pathname,
        resolve: (body, status = 200) =>
          resolve(
            new Response(JSON.stringify(body), {
              status,
              headers: { "Content-Type": "application/json" },
            }),
          ),
      });
    });
  });
}

const TITLES = [
  "01 Dokumen Pribadi",
  "02 Kontrak",
  "03 Slip Gaji",
  "04 Lainnya",
];
const KEYS = ["personal", "contract", "payslips", "other"] as const;

// Synthetic data only.
function folder(
  owner: string,
  items: HrFolder["sections"][number]["items"] = [],
  missing = false,
): HrFolder {
  return {
    team_member_id: owner,
    sections: KEYS.map((key, i) => ({
      key,
      title: TITLES[i],
      present: !(missing && key === "other"),
      truncated: false,
      items: key === "payslips" ? items : [],
    })),
  };
}

const slip = (n: number, openable = true) => ({
  id: openable ? `fileAAAAAAAAAA${n}` : null,
  name: `Slip 2026-${String(n).padStart(2, "0")}.pdf`,
  kind: "pdf" as const,
  openable,
});

async function mounted(sub: string) {
  const token = tokenFor(sub); // one token: tokenFor() is time-based
  localStorage.setItem("auth_token", token);
  render(<OwnHrFolder />);
  await waitFor(() => expect(pending).toHaveLength(1));
  return token;
}

beforeEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
  mockTransport();
});
afterEach(() => vi.restoreAllMocks());

describe("Your HR folder (C15)", () => {
  it("lists the four folders and links only openable items to kita's route", async () => {
    const tokenA = await mounted("A");
    expect(pending[0].auth).toBe(`Bearer ${tokenA}`);
    await act(async () =>
      pending[0].resolve(
        folder("A", [
          slip(11),
          { id: null, name: "THR link", kind: "spreadsheet", openable: false },
        ]),
      ),
    );
    for (const t of TITLES) expect(screen.getByText(t)).toBeVisible();
    const link = screen.getByRole("link", { name: /Slip 2026-11\.pdf/ });
    expect(link).toHaveAttribute(
      "href",
      "/api/hr/me/folder/fileAAAAAAAAAA11/file",
    );
    expect(link).toHaveAttribute("target", "_blank");
    expect(link.getAttribute("rel")).toContain("noopener");
    expect(link.getAttribute("rel")).toContain("noreferrer");
    expect(screen.getAllByRole("link")).toHaveLength(1);
    expect(screen.getByText("THR link")).toBeVisible();
    expect(screen.getByText(/ask HR for a copy/)).toBeVisible();
    expect(document.body.innerHTML).not.toMatch(/drive\.google|docs\.google/);
  });

  it("says so when a subfolder is missing", async () => {
    await mounted("A");
    await act(async () => pending[0].resolve(folder("A", [], true)));
    expect(screen.getByText("Not in your folder yet.")).toBeVisible();
  });

  it("drops an answer that names another owner", async () => {
    await mounted("A");
    await act(async () => pending[0].resolve(folder("B", [slip(11)])));
    expect(screen.queryByText(/Slip 2026-11/)).toBeNull();
    expect(screen.queryAllByRole("link")).toHaveLength(0);
    expect(screen.getByText(/could not load your HR folder/)).toBeVisible();
  });

  it("clears at a session switch and drops the late answer of the old identity", async () => {
    await mounted("A");
    await act(async () => pending[0].resolve(folder("A", [slip(11)])));
    expect(screen.getByText(/Slip 2026-11/)).toBeVisible();
    const tokenB = tokenFor("B");
    localStorage.setItem("auth_token", tokenB);
    act(() => {
      window.dispatchEvent(new StorageEvent("storage", { key: "auth_token" }));
    });
    expect(screen.queryByText(/Slip 2026-11/)).toBeNull();
    await waitFor(() => expect(pending).toHaveLength(2));
    expect(pending[1].auth).toBe(`Bearer ${tokenB}`);
    await act(async () => pending[0].resolve(folder("A", [slip(12)])));
    expect(screen.queryByText(/Slip 2026-12/)).toBeNull();
    await act(async () => pending[1].resolve(folder("B", [slip(13)])));
    expect(screen.getByText(/Slip 2026-13/)).toBeVisible();
  });

  describe("B's view stays B's when A's answer arrives last", () => {
    const LATE: [string, unknown, number][] = [
      ["a folder of A's", folder("A", [slip(12)]), 200],
      [
        "a no_folder 404",
        { detail: { code: "no_folder", message: "No HR folder is on file" } },
        404,
      ],
      ["a 500", { detail: { code: "boom", message: "x" } }, 500],
    ];
    it.each(LATE)("%s", async (_name, body, status) => {
      await mounted("A");
      const tokenB = tokenFor("B");
      localStorage.setItem("auth_token", tokenB);
      act(() => {
        window.dispatchEvent(
          new StorageEvent("storage", { key: "auth_token" }),
        );
      });
      await waitFor(() => expect(pending).toHaveLength(2));
      expect(pending[1].auth).toBe(`Bearer ${tokenB}`);
      await act(async () => pending[1].resolve(folder("B", [slip(13)])));
      expect(screen.getByText(/Slip 2026-13/)).toBeVisible();
      await act(async () => pending[0].resolve(body, status));
      expect(screen.getByText(/Slip 2026-13/)).toBeVisible();
      expect(screen.queryByText(/Slip 2026-12/)).toBeNull();
      expect(screen.queryByText(/Loading your folder/)).toBeNull();
      expect(screen.queryByText(/could not load your HR folder/)).toBeNull();
      expect(screen.queryByText(/HR has not set up your folder/)).toBeNull();
      expect(screen.getAllByRole("link")).toHaveLength(1);
    });
  });

  it.each([
    ["another code", { detail: { code: "not_on_file", message: "x" } }],
    ["no detail", { message: "nothing" }],
  ])(
    "a 404 with %s is an error line, never the no_folder text",
    async (_n, body) => {
      await mounted("A");
      await act(async () => pending[0].resolve(body, 404));
      expect(screen.getByText(/could not load your HR folder/)).toBeVisible();
      expect(screen.queryByText(/HR has not set up your folder/)).toBeNull();
    },
  );

  it("shows the no_folder text for the fixed 404 and an error line otherwise", async () => {
    await mounted("A");
    await act(async () =>
      pending[0].resolve(
        {
          detail: {
            code: "no_folder",
            message: "No HR folder is on file for you yet",
          },
        },
        404,
      ),
    );
    expect(screen.getByText(/HR has not set up your folder yet/)).toBeVisible();
  });

  it("shows an error line for a failure", async () => {
    await mounted("A");
    await act(async () =>
      pending[0].resolve(
        { detail: { code: "drive_unavailable", message: "x" } },
        502,
      ),
    );
    expect(screen.getByText(/could not load your HR folder/)).toBeVisible();
  });

  it("shows 8 items and the rest on Show all", async () => {
    await mounted("A");
    const items = Array.from({ length: 10 }, (_, i) => slip(i + 10));
    await act(async () => pending[0].resolve(folder("A", items)));
    expect(screen.getAllByRole("link")).toHaveLength(8);
    fireEvent.click(screen.getByRole("button", { name: "Show all (10)" }));
    expect(screen.getAllByRole("link")).toHaveLength(10);
    expect(screen.queryByRole("button", { name: /Show all/ })).toBeNull();
  });
});
