import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import type { PortalMatter } from "@/lib/api/portal";
import type { PracticeBatonProps } from "@/components/portal/PracticeBaton";
const { profile, matters, documents, propose } = vi.hoisted(() => ({
  propose: vi.fn(),
  profile: vi.fn(),
  matters: vi.fn(),
  documents: vi.fn(),
}));
vi.mock("next/dynamic", () => ({ default: () => () => null }));
vi.mock("@/components/portal", () => ({
  ProcessStepper: () => <div>Timeline</div>,
}));
vi.mock("@/components/portal/PracticeBaton", async () => {
  const actual = await vi.importActual<
    typeof import("@/components/portal/PracticeBaton")
  >("@/components/portal/PracticeBaton");
  return {
    ...actual,
    PracticeBaton: ({
      baton,
      compact,
      statusLabel,
      nextActionLabel,
    }: PracticeBatonProps) => (
      <div
        data-testid="baton"
        data-baton={baton ?? "derived"}
        data-compact={Boolean(compact)}
      >
        {statusLabel}
        {nextActionLabel}
      </div>
    ),
  };
});
vi.mock("@/hooks/usePortalProcessTimeline", () => ({
  usePortalProcessTimeline: () => ({ data: undefined, isLoading: false }),
}));
vi.mock("@/components/ui/dialog", () => ({
  Dialog: ({ open, children }: { open: boolean; children: React.ReactNode }) =>
    open ? <div>{children}</div> : null,
  DialogContent: ({ children }: { children: React.ReactNode }) => (
    <div role="dialog">{children}</div>
  ),
  DialogHeader: ({ children }: { children: React.ReactNode }) => (
    <>{children}</>
  ),
  DialogTitle: ({ children }: { children: React.ReactNode }) => (
    <h2>{children}</h2>
  ),
}));
vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn() }),
}));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn(), debug: vi.fn() },
}));
// A browser west of UTC: the page's formatter runs in a fixed western zone unless the page names one.
vi.mock("@/lib/format/usePortalDateFormat", () => ({
  usePortalDateFormat: () => ({
    formatDate: (value: string, options?: Intl.DateTimeFormatOptions) =>
      new Intl.DateTimeFormat("en-US", {
        ...options,
        timeZone: options?.timeZone ?? "America/Los_Angeles",
      }).format(new Date(value)),
  }),
}));
vi.mock("@/lib/api", () => ({
  api: {
    portal: {
      getProfile: profile,
      listMatters: matters,
      getMyRequiredDocuments: documents,
      proposeEntryDay: propose,
    },
    crm: { uploadClientDocument: vi.fn() },
  },
}));

const base: PortalMatter = {
  id: 1,
  title: "Zz Visit Visa",
  status: "completed",
  type: "visa",
  progress: 100,
  pending_docs: [],
  next_deadline: null,
  next_step: "Completed",
};
type Stay = NonNullable<PortalMatter["stay"]>;
const noDay: Stay = {
  entry_date: null,
  entry_confirmed: null,
  stay_days: 60,
  end_of_stay: null,
  extension: null,
};
const proposed: Stay = {
  entry_date: "2026-12-12",
  entry_confirmed: false,
  stay_days: 60,
  end_of_stay: "2027-02-09",
  extension: null,
};
const confirmed: Stay = { ...proposed, entry_confirmed: true };

async function show(stay: Stay) {
  matters.mockResolvedValue({ matters: [{ ...base, stay }] });
  const { default: Page } = await import("./page");
  render(<Page />);
  await screen.findByText("Zz Visit Visa");
}
const input = () => screen.getByLabelText("Entry day in Indonesia");

beforeEach(() => {
  vi.clearAllMocks();
  cleanup();
  profile.mockResolvedValue({ id: 1, fullName: "Zz Client" });
  documents.mockResolvedValue([]);
});

describe("the client tells us the entry day", () => {
  it("shows the form with no day, empty, with the first wording", async () => {
    await show(noDay);

    expect((input() as HTMLInputElement).type).toBe("date");
    expect((input() as HTMLInputElement).value).toBe("");
    expect(
      screen.getByRole("button", { name: "Tell us the entry day" }),
    ).toBeTruthy();
  });

  it("shows the form with a proposed day, prefilled, with the change wording", async () => {
    await show(proposed);

    expect((input() as HTMLInputElement).value).toBe("2026-12-12");
    expect(
      screen.getByRole("button", { name: "Change the entry day" }),
    ).toBeTruthy();
    expect(screen.queryByText("Tell us the entry day")).toBeNull();
  });

  it("draws no form for a confirmed day", async () => {
    await show(confirmed);

    expect(screen.queryByLabelText("Entry day in Indonesia")).toBeNull();
    expect(screen.queryByRole("button", { name: /entry day/ })).toBeNull();
  });

  it("posts exactly the input string for this practice, then refreshes the list and shows the new line", async () => {
    await show(noDay);
    propose.mockResolvedValue({ stay: proposed });
    matters.mockResolvedValue({ matters: [{ ...base, stay: proposed }] });
    const listed = matters.mock.calls.length;

    fireEvent.change(input(), { target: { value: "2026-12-12" } });
    fireEvent.click(
      screen.getByRole("button", { name: "Tell us the entry day" }),
    );

    await screen.findByText(
      "Entry day: Dec 12, 2026 (as you told us; not yet confirmed)",
    );
    expect(propose).toHaveBeenCalledTimes(1);
    expect(propose).toHaveBeenCalledWith(1, "2026-12-12");
    expect(matters.mock.calls.length).toBe(listed + 1);
    expect(
      screen.getByRole("button", { name: "Change the entry day" }),
    ).toBeTruthy();
  });

  it("shows the detail of a refusal in an alert and keeps the form", async () => {
    await show(noDay);
    propose.mockRejectedValue(new Error("The entry day is already confirmed"));
    const listed = matters.mock.calls.length;

    fireEvent.change(input(), { target: { value: "2026-12-12" } });
    fireEvent.click(
      screen.getByRole("button", { name: "Tell us the entry day" }),
    );

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("The entry day is already confirmed");
    expect(matters.mock.calls.length).toBe(listed);
    expect(
      (
        screen.getByRole("button", {
          name: "Tell us the entry day",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false);
  });

  it("prevents the browser's own submit", async () => {
    await show(noDay);
    propose.mockResolvedValue({ stay: proposed });
    matters.mockResolvedValue({ matters: [{ ...base, stay: proposed }] });
    fireEvent.change(input(), { target: { value: "2026-12-12" } });
    const form = input().closest("form") as HTMLFormElement;

    expect(fireEvent.submit(form)).toBe(false);
    await screen.findByText(/not yet confirmed/);
  });

  it("removes the alert of a failed try when the next one succeeds", async () => {
    await show(noDay);
    propose.mockRejectedValueOnce(
      new Error("The entry day is already confirmed"),
    );
    fireEvent.change(input(), { target: { value: "2026-12-12" } });
    const button = screen.getByRole("button", {
      name: "Tell us the entry day",
    });
    fireEvent.click(button);
    await screen.findByRole("alert");

    propose.mockResolvedValueOnce({ stay: proposed });
    matters.mockResolvedValue({ matters: [{ ...base, stay: proposed }] });
    fireEvent.click(button);

    await screen.findByText(/not yet confirmed/);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the button disabled while the input is empty", async () => {
    await show(noDay);

    const button = screen.getByRole("button", {
      name: "Tell us the entry day",
    }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    fireEvent.change(input(), { target: { value: "2026-12-12" } });
    expect(button.disabled).toBe(false);
    fireEvent.change(input(), { target: { value: "" } });
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    expect(propose).not.toHaveBeenCalled();
  });

  it("disables the button while sending", async () => {
    await show(noDay);
    let release: (v: unknown) => void = () => {};
    propose.mockReturnValue(new Promise((resolve) => (release = resolve)));
    matters.mockResolvedValue({ matters: [{ ...base, stay: proposed }] });

    fireEvent.change(input(), { target: { value: "2026-12-12" } });
    const button = screen.getByRole("button", {
      name: "Tell us the entry day",
    }) as HTMLButtonElement;
    fireEvent.click(button);

    await waitFor(() => expect(button.disabled).toBe(true));
    release({ stay: proposed });
    await screen.findByText(/not yet confirmed/);
  });
});
