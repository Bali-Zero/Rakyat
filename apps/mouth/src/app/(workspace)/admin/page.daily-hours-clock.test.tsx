import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const api = vi.hoisted(() => ({
  getTeamStatus: vi.fn(),
  getDailyHours: vi.fn(),
  getWeeklySummary: vi.fn(),
  exportTimesheet: vi.fn(),
  isAdmin: () => true,
}));
const router = vi.hoisted(() => ({
  push: vi.fn(),
  back: vi.fn(),
  replace: vi.fn(),
}));

vi.mock("@/lib/api", () => ({ api }));
vi.mock("@/hooks/useSessionState", () => ({
  useSessionState: () => "authenticated",
}));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));
vi.mock("next/navigation", () => ({
  useRouter: () => router,
}));

import AdminPage from "./page";

// The real GET /api/team/hours wire shape: clock times are bare "HH:MM"
// strings in Bali time, and clock_out is null while a member is still
// clocked in.
const HHMM_HOURS = [
  {
    user_id: "synthetic-user",
    email: "synthetic@example.test",
    date: "2026-11-21",
    clock_in: "08:30",
    clock_out: "17:05",
    hours_worked: 8.5,
  },
];

const OPEN_SHIFT_HOURS = [
  {
    ...HHMM_HOURS[0],
    clock_out: null,
  },
];

const ISO_HOURS = [
  {
    ...HHMM_HOURS[0],
    clock_in: "2026-11-21T01:00:00Z",
    clock_out: "2026-11-21T09:00:00Z",
  },
];

describe("admin daily hours clock times", () => {
  beforeEach(() => {
    api.getTeamStatus.mockReset().mockResolvedValue([]);
    api.getDailyHours.mockReset().mockResolvedValue([]);
    api.getWeeklySummary.mockReset().mockResolvedValue([]);
    api.exportTimesheet.mockReset().mockResolvedValue(new Blob(["csv"]));
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  async function renderDailyTab() {
    render(<AdminPage />);
    await waitFor(() => expect(api.getDailyHours).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByRole("button", { name: /daily hours/i }));
    await screen.findByLabelText("Select date");
    await screen.findByText("synthetic@example.test");
  }

  it("renders the server's HH:MM clock times as sent, never Invalid Date", async () => {
    api.getDailyHours.mockResolvedValue(HHMM_HOURS);

    await renderDailyTab();

    expect(screen.getByText("08:30")).toBeInTheDocument();
    expect(screen.getByText("17:05")).toBeInTheDocument();
    expect(screen.queryByText(/invalid date/i)).not.toBeInTheDocument();
  });

  it("shows a dash for a null clock-out on an open shift", async () => {
    api.getDailyHours.mockResolvedValue(OPEN_SHIFT_HOURS);

    await renderDailyTab();

    expect(screen.getByText("08:30")).toBeInTheDocument();
    expect(screen.getByText("-")).toBeInTheDocument();
    expect(screen.queryByText(/invalid date/i)).not.toBeInTheDocument();
  });

  it("still formats a full ISO timestamp through Date as before", async () => {
    api.getDailyHours.mockResolvedValue(ISO_HOURS);

    await renderDailyTab();

    const expectedIn = new Date("2026-11-21T01:00:00Z").toLocaleTimeString(
      "en-US",
    );
    const expectedOut = new Date("2026-11-21T09:00:00Z").toLocaleTimeString(
      "en-US",
    );
    expect(screen.getByText(expectedIn)).toBeInTheDocument();
    expect(screen.getByText(expectedOut)).toBeInTheDocument();
  });
});
