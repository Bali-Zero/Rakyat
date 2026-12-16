import { Suspense } from "react";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// The real owner gate runs here: only the profile read and the data are faked.
const mocks = vi.hoisted(() => ({
  getProfile: vi.fn(),
  replace: vi.fn(),
  api: {
    getOverview: vi.fn(),
    listWeeks: vi.fn(),
    getVisaTypes: vi.fn(),
    getSyncStatus: vi.fn(),
    getWeekDetail: vi.fn(),
    triggerSync: vi.fn(),
  },
}));

vi.mock("@/lib/api", () => ({ api: { getProfile: mocks.getProfile } }));
vi.mock("@/lib/api/hr/owner-cashout", () => mocks.api);
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: mocks.replace }),
}));
vi.mock("next/dynamic", () => ({ default: () => () => null }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import OwnerCashoutPage from "./page";
import WeekPage from "./[weekId]/page";

const week = {
  id: 4,
  week_start: "2026-02-23",
  total_practices: 3,
  total_income_idr: 9_000_000,
  total_margin_bz_idr: 2_500_000,
  total_margin_bs_idr: 700_000,
};
const overview = {
  total_weeks: 1,
  kpi: {
    margin_bz_total_idr: 8_100_000,
    margin_bz_last_week_idr: 2_500_000,
    margin_bs_total_idr: 700_000,
    practices_total: 3,
    practices_last_week: 3,
  },
  trend: [],
};
const detail = {
  week,
  rows_bz: [],
  rows_bs: [],
  subtotals_by_process: [],
};

const pages = {
  overview: () => <OwnerCashoutPage />,
  week: () => (
    <Suspense fallback={null}>
      <WeekPage params={Promise.resolve({ weekId: "4" })} />
    </Suspense>
  ),
};

async function open(page: keyof typeof pages) {
  let view!: ReturnType<typeof render>;
  await act(async () => {
    view = render(pages[page]());
  });
  return view;
}

const dataCalls = () => Object.values(mocks.api).flatMap((fn) => fn.mock.calls);

beforeEach(() => {
  vi.clearAllMocks();
  mocks.getProfile.mockResolvedValue({ email: "zero@balizero.com" });
  mocks.api.getOverview.mockResolvedValue(overview);
  mocks.api.listWeeks.mockResolvedValue({ weeks: [week] });
  mocks.api.getVisaTypes.mockResolvedValue({ top: [] });
  mocks.api.getSyncStatus.mockResolvedValue({ last_sync: null });
  mocks.api.getWeekDetail.mockResolvedValue(detail);
  mocks.api.triggerSync.mockResolvedValue({ status: "started" });
});
afterEach(() => vi.useRealTimers());

describe.each(["overview", "week"] as const)(
  "owner cashout %s page gate",
  (page) => {
    it.each([
      [
        "anyone but the owner",
        () => Promise.resolve({ email: "staff.a@example.test" }),
      ],
      ["a failed role check", () => Promise.reject(new Error("401"))],
    ])("shows and asks for nothing for %s", async (_who, profile) => {
      mocks.getProfile.mockImplementation(profile);
      const { container } = await open(page);
      expect(mocks.replace).toHaveBeenCalledWith("/hr");
      expect(container).toBeEmptyDOMElement();
      expect(dataCalls()).toEqual([]);
    });

    it("shows and asks for nothing while the role is being checked", async () => {
      mocks.getProfile.mockReturnValue(new Promise(() => {}));
      const { container } = await open(page);
      expect(container).toBeEmptyDOMElement();
      expect(dataCalls()).toEqual([]);
    });
  },
);

describe("owner cashout for the owner", () => {
  it("shows the totals and links each week", async () => {
    await open("overview");
    expect(screen.getByText(/8\.100\.000/)).toBeInTheDocument();
    expect(screen.getByText("Last sync: never")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /23 Feb 2026/ })).toHaveAttribute(
      "href",
      "/hr/owner-cashout/4",
    );
  });

  it("shows the week named in the URL", async () => {
    await open("week");
    expect(mocks.api.getWeekDetail).toHaveBeenCalledWith(4);
    expect(
      screen.getByRole("heading", { name: "Week of 23 February 2026" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/9\.000\.000/)).toBeInTheDocument();
  });

  it.each([
    ["overview", "getVisaTypes"],
    ["week", "getWeekDetail"],
  ] as const)(
    "says so when the %s page cannot load, with no figures",
    async (page, call) => {
      mocks.api[call].mockRejectedValue(new Error("Sheet unreachable"));
      await open(page);
      expect(screen.getByText("Sheet unreachable")).toBeInTheDocument();
      expect(screen.queryByText(/Rp/)).toBeNull();
    },
  );

  it("reloads ten seconds after a sync, holding the button until then", async () => {
    await open("overview");
    vi.useFakeTimers();
    const button = screen.getByRole("button", { name: /Refresh/ });
    await act(async () => {
      fireEvent.click(button);
    });
    expect(button).toBeDisabled();
    act(() => vi.advanceTimersByTime(9_999));
    expect(mocks.api.getOverview).toHaveBeenCalledTimes(1);
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(mocks.api.getOverview).toHaveBeenCalledTimes(2);
    expect(button).toBeEnabled();
  });

  it("frees the button when the sync cannot start", async () => {
    mocks.api.triggerSync.mockRejectedValue(new Error("busy"));
    await open("overview");
    fireEvent.click(screen.getByRole("button", { name: /Refresh/ }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Refresh/ })).toBeEnabled(),
    );
    expect(mocks.api.triggerSync).toHaveBeenCalledTimes(1);
  });
});
