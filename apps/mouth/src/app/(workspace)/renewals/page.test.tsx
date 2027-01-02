import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Renewal } from "@/lib/api/crm/crm.types";
import { isRenewals } from "@/lib/api/crm/renewals";
import * as layout from "./layout";
import RenewalsPage from "./page";

const { crm, session } = vi.hoisted(() => ({
  session: { sub: "u-1" as string | null },
  crm: { getRenewals: vi.fn(), updateDocument: vi.fn() },
}));

vi.mock("@/lib/api", () => ({ api: { crm } }));
vi.mock("@/lib/auth/session-identity", () => ({
  useSessionIdentity: () => session.sub && { sub: session.sub, epoch: 0 },
}));

const row = (over: Partial<Renewal> = {}): Renewal => ({
  client_id: 1,
  client_name: "Anna Example",
  relative_id: null,
  relative_name: null,
  owner: "synthetic-owner",
  owner_name: "Staff One",
  action: "contact",
  date: "2027-02-14",
  days_left: 43,
  old_date: null,
  permit: "KITAS",
  document_id: 7,
  case: null,
  message: { subject: "Your visa expires", body: "Dear Anna,\n\nHello." },
  suggested_date: null,
  ...over,
});

const undated = { date: null, days_left: null, message: null };

function mount() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <RenewalsPage />
    </QueryClientProvider>,
  );
}

function show(rows: Renewal[], today = "2027-01-02") {
  crm.getRenewals.mockResolvedValue({ today, window_days: 90, rows });
  return mount();
}

describe("Renewals", () => {
  beforeEach(() => {
    session.sub = "u-1";
    crm.getRenewals.mockReset();
    crm.updateDocument.mockReset();
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: vi.fn().mockResolvedValue(undefined) },
      configurable: true,
    });
  });

  it("forces dynamic rendering so no static shell is served without a session", () => {
    expect(layout.dynamic).toBe("force-dynamic");
  });

  it("groups expiring, passed (older folded), and to-fix rows with nearest date first", async () => {
    show([
      row({ client_id: 1, client_name: "Later Example", days_left: 50 }),
      row({ client_id: 2, client_name: "Sooner Example", days_left: 10 }),
      row({
        client_id: 3,
        client_name: "Case Example",
        action: "follow_case",
        days_left: 20,
        case: { id: 10, status: "on_process", name: "C1 Extension" },
        message: null,
      }),
      row({
        client_id: 4,
        client_name: "Recent Passed",
        action: "confirm",
        date: "2026-12-20",
        days_left: -13,
        message: null,
      }),
      row({
        client_id: 5,
        client_name: "Old Passed",
        action: "confirm",
        date: "2026-08-01",
        days_left: -154,
        message: null,
      }),
      row({
        client_id: 6,
        client_name: "Misfiled Example",
        action: "check_document",
        ...undated,
      }),
    ]);

    const expiring = await screen.findByRole("heading", { name: /Expiring/ });
    expect(expiring).toHaveTextContent("(3)");
    const items = within(expiring.parentElement!).getAllByRole("listitem");
    expect(items.map((el) => el.textContent)).toEqual([
      expect.stringContaining("Sooner Example"),
      expect.stringContaining("Case Example"),
      expect.stringContaining("Later Example"),
    ]);

    const passed = screen.getByRole("heading", { name: /Date passed/ });
    expect(passed).toHaveTextContent("(2)");
    expect(screen.getByText("Recent Passed")).toBeVisible();
    expect(screen.getByText("Older (1)")).toBeVisible();
    expect(screen.getByText("Old Passed")).not.toBeVisible();

    const toFix = screen.getByRole("heading", { name: /To fix/ });
    expect(toFix).toHaveTextContent("(1)");
    expect(screen.getByText("Misfiled Example")).toBeVisible();
  });

  it("shows a relative under their family client name", async () => {
    show([
      row({
        client_id: 1,
        client_name: "Parent Example",
        relative_id: 9,
        relative_name: "Child Example",
        document_id: null,
      }),
    ]);
    expect(await screen.findByRole("link", { name: "Child Example" })).toBeVisible();
    expect(screen.getByText(/Family of Parent Example/)).toBeVisible();
    expect(screen.getByText(/from the family record/)).toBeVisible();
  });

  it("filters by owner (including unassigned) and search name", async () => {
    show([
      row({ client_id: 1, client_name: "Alpha Example" }),
      row({
        client_id: 2,
        client_name: "Beta Example",
        owner: null,
        owner_name: null,
      }),
    ]);
    await screen.findByText("Alpha Example");
    fireEvent.change(screen.getByRole("combobox", { name: "Owner" }), {
      target: { value: "" },
    });
    expect(screen.queryByText("Alpha Example")).toBeNull();
    expect(screen.getByText("Beta Example")).toBeVisible();

    fireEvent.change(screen.getByRole("combobox", { name: "Owner" }), {
      target: { value: "everyone" },
    });
    fireEvent.change(
      screen.getByRole("searchbox", { name: "Search by client name" }),
      { target: { value: "alpha" } },
    );
    expect(screen.getByText("Alpha Example")).toBeVisible();
    expect(screen.queryByText("Beta Example")).toBeNull();
  });

  it("opens a copy-only draft with zero send buttons", async () => {
    show([row()]);
    fireEvent.click(
      await screen.findByRole("button", { name: "Write to the client" }),
    );
    expect(screen.getByText("Your visa expires")).toBeVisible();
    expect(screen.getByText(/Dear Anna,/)).toBeVisible();
    expect(screen.queryByRole("button", { name: /send/i })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(await screen.findByText("Copied. Nothing was sent.")).toBeVisible();
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(
      "Your visa expires\n\nDear Anna,\n\nHello.",
    );
  });

  it("shows visit visas without arrival stamp as unconfirmed and folds >90d into Older", async () => {
    show(
      [
        row({
          client_id: 10,
          client_name: "Visit Future",
          action: "file_stamp",
          permit: "Visit visa",
          old_date: "2027-01-20",
          ...undated,
        }),
        row({
          client_id: 11,
          client_name: "Visit Recent Past",
          action: "file_stamp",
          permit: "Visit visa",
          old_date: "2026-12-10",
          ...undated,
        }),
        row({
          client_id: 12,
          client_name: "Visit Old Past",
          action: "file_stamp",
          permit: "Visit visa",
          old_date: "2026-08-01",
          ...undated,
        }),
        row({
          client_id: 13,
          client_name: "Entry Evisa",
          action: "file_stamp",
          permit: "KITAS",
          old_date: "2027-02-01",
          ...undated,
        }),
      ],
      "2027-01-02",
    );

    const toFix = await screen.findByRole("heading", { name: /To fix/ });
    expect(toFix).toHaveTextContent("(4)");
    expect(
      screen.getByText(
        "Date on visa 20 January 2027 — confirm arrival stamp (not a confirmed expiry)",
      ),
    ).toBeVisible();
    expect(
      screen.getAllByRole("link", { name: "Confirm arrival stamp" }),
    ).toHaveLength(3);
    expect(screen.getByText("Last day to enter 1 February 2027")).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Add the arrival stamp" }),
    ).toHaveAttribute("href", "/clients/13?tab=visas");
    expect(screen.queryByRole("button", { name: "Write to the client" })).toBeNull();
    expect(screen.getByText("Older (1)")).toBeVisible();
    expect(screen.getByText("Visit Old Past")).not.toBeVisible();
  });

  it("saves a filename-suggested date only when explicitly confirmed and handles failures", async () => {
    crm.updateDocument
      .mockRejectedValueOnce(new Error("boom"))
      .mockResolvedValueOnce({ success: true });
    show([
      row({
        client_id: 20,
        client_name: "Date Example",
        action: "find_date",
        document_id: 55,
        suggested_date: "2028-02-22",
        ...undated,
      }),
    ]);

    const btn = await screen.findByRole("button", {
      name: "Confirm 22 February 2028",
    });
    expect(crm.updateDocument).not.toHaveBeenCalled();
    fireEvent.click(btn);
    expect(
      await screen.findByText("The date was not saved. Try again."),
    ).toBeVisible();
    fireEvent.click(btn);
    expect(await screen.findByText("Saved.")).toBeVisible();
    expect(crm.updateDocument).toHaveBeenCalledWith(20, 55, {
      expiry_date: "2028-02-22",
    });
  });

  it("asks to check the name before a day is typed on a paper with no suggested date", async () => {
    crm.updateDocument.mockResolvedValueOnce({ success: true });
    show([
      row({
        client_id: 21,
        client_name: "Doubt Example",
        action: "find_date",
        document_id: 56,
        suggested_date: null,
        ...undated,
      }),
    ]);

    expect(
      await screen.findByText(/Check the name on the paper first/),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Confirm/ })).toBeNull();
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Expiry date"), {
      target: { value: "2027-06-01" },
    });
    fireEvent.click(save);
    expect(await screen.findByText("Saved.")).toBeVisible();
    expect(crm.updateDocument).toHaveBeenCalledWith(21, 56, {
      expiry_date: "2027-06-01",
    });
  });

  it("rejects malformed responses and resets state when operator session changes", async () => {
    for (const bad of [
      row({ message: null }),
      row({ action: "follow_case" }),
      row({ action: "file_stamp", date: "2027-02-01", days_left: 30, message: null }),
      row({ action: "confirm", date: null }),
      row({ action: "other" as Renewal["action"] }),
      row({ date: "soon" }),
      row({ date: "2027-02-31" }),
      row({ date: "2027-13-01" }),
      row({ date: "2027-00-10" }),
      row({ old_date: "2027-02-29" }),
    ]) {
      expect(isRenewals({ today: "2027-01-02", window_days: 90, rows: [bad] })).toBe(
        false,
      );
    }
    expect(
      isRenewals({ today: "2027-02-29", window_days: 90, rows: [] }),
    ).toBe(false);
    expect(
      isRenewals({ today: "2028-02-29", window_days: 90, rows: [] }),
    ).toBe(true);

    crm.getRenewals.mockRejectedValueOnce(new Error("bad shape"));
    const view = mount();
    expect(await screen.findByText("The renewals did not load.")).toBeVisible();

    session.sub = "u-2";
    crm.getRenewals.mockReturnValue(new Promise(() => {}));
    view.rerender(
      <QueryClientProvider client={new QueryClient()}>
        <RenewalsPage />
      </QueryClientProvider>,
    );
    expect(screen.queryByText("The renewals did not load.")).toBeNull();
    expect(screen.getByText("Loading the renewals…")).toBeVisible();
  });
});
