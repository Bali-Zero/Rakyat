/** The confidential price and split list. Names and amounts here are invented. */

import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import SplitsPage from "../page";
import { SplitsLink } from "../../_components/SplitsLink";
import {
  accountingApi,
  type SplitAmounts,
  type SplitListResponse,
} from "@/lib/api/workspace/accounting.api";
import { api } from "@/lib/api";

vi.mock("@/lib/logger");
vi.mock("@/lib/api", () => ({ api: { getProfile: vi.fn() } }));
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { getSplits: vi.fn() },
}));

const getSplits = vi.mocked(accountingApi.getSplits);
const getProfile = vi.mocked(api.getProfile);

const amounts = (over: Partial<SplitAmounts> = {}): SplitAmounts => ({
  section: "Visits",
  service: "Service A",
  practice_codes: [],
  price_idr: 100_000,
  cost_idr: 40_000,
  partner_share_idr: 25_000,
  reseller_price_idr: null,
  reseller_partner_share_idr: null,
  note: null,
  margin_idr: 35_000,
  reseller_margin_idr: null,
  ...over,
});

const LISTED: SplitListResponse = {
  versions: ["2031-01-01", "2030-01-01"],
  list: {
    valid_from: "2031-01-01",
    previous_valid_from: "2030-01-01",
    partner_label: "Partner Co",
    reseller_label: "Reseller Co",
    saved_at: "2030-12-31T00:00:00Z",
    rows: [
      {
        ...amounts({ reseller_price_idr: 90_000, reseller_margin_idr: 25_000 }),
        previous: amounts({ partner_share_idr: 50_000, margin_idr: 10_000 }),
      },
      {
        ...amounts({
          section: "Stays",
          service: "Service B",
          partner_share_idr: null,
          margin_idr: null,
          note: "As today",
        }),
        previous: null,
      },
    ],
  },
};

/** The cells of a service, without the non-breaking spaces of an amount. */
const cells = (service: string) =>
  within(screen.getByRole("row", { name: new RegExp(service) }))
    .getAllByRole("cell")
    .map((cell) => cell.textContent?.replace(/\u00a0/g, " "));

beforeEach(() => vi.resetAllMocks());

describe("Prices and splits", () => {
  it("shows price, cost, share and margin for both channels, and what a changed one was", async () => {
    getSplits.mockResolvedValue(LISTED);
    render(<SplitsPage />);
    await screen.findByText("Service A");
    expect(cells("Service A")).toEqual([
      "Rp 100.000",
      "Rp 40.000",
      "Rp 25.000was Rp 50.000",
      "Rp 35.000was Rp 10.000",
      "Rp 90.000",
      "Rp 25.000",
      "Rp 25.000",
    ]);
    expect(screen.getAllByText("To Partner Co")).toHaveLength(2);
    expect(screen.getByText("Through Reseller Co")).toBeInTheDocument();
  });

  it("shows what the partner got through the reseller before, its own share there or the direct one", async () => {
    const before = { partner_share_idr: 50_000, reseller_price_idr: 90_000 };
    const now = amounts({
      reseller_price_idr: 90_000,
      reseller_margin_idr: 25_000,
    });
    getSplits.mockResolvedValue({
      ...LISTED,
      list: {
        ...LISTED.list!,
        rows: [
          { ...now, service: "Same share", previous: amounts(before) },
          {
            ...now,
            service: "Own share",
            previous: amounts({
              ...before,
              reseller_partner_share_idr: 30_000,
            }),
          },
          {
            ...now,
            service: "Set apart",
            reseller_partner_share_idr: 20_000,
            previous: null,
          },
          {
            ...now,
            service: "Unwritten",
            partner_share_idr: null,
            margin_idr: null,
            reseller_margin_idr: null,
            previous: null,
          },
          { ...amounts(), service: "Direct only", previous: null },
        ],
      },
    });
    render(<SplitsPage />);
    await screen.findByText("Same share");
    expect(cells("Same share")[5]).toBe("Rp 25.000was Rp 50.000");
    expect(cells("Own share")[5]).toBe("Rp 25.000was Rp 30.000");
    expect(cells("Set apart")[5]).toBe("Rp 20.000");
    expect(cells("Unwritten")[5]).toBe("Not in the list");
    expect(cells("Direct only")[5]).toBe("—");
  });

  it("says a share is not in the list and never shows it, or its margin, as zero", async () => {
    getSplits.mockResolvedValue(LISTED);
    render(<SplitsPage />);
    await screen.findByText("Service B");
    expect(cells("Service B")).toEqual([
      "Rp 100.000",
      "Rp 40.000",
      "Not in the list",
      "—",
      "—",
      "—",
      "—",
    ]);
    expect(screen.getByText("As today")).toBeInTheDocument();
  });

  it("asks for the list of another date and does not show the old one under it", async () => {
    getSplits
      .mockResolvedValueOnce(LISTED)
      .mockReturnValueOnce(new Promise(() => {}));
    render(<SplitsPage />);
    await screen.findByText("Service A");
    fireEvent.change(screen.getByLabelText("Valid from"), {
      target: { value: "2030-01-01" },
    });
    expect(getSplits).toHaveBeenLastCalledWith("2030-01-01");
    expect(screen.queryByText("Service A")).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Loading");
  });

  it("keeps the list chosen last when the answer for an earlier choice comes late", async () => {
    let late: (list: SplitListResponse) => void = () => {};
    getSplits
      .mockResolvedValueOnce(LISTED)
      .mockReturnValueOnce(new Promise((resolve) => (late = resolve)))
      .mockResolvedValueOnce(LISTED);
    render(<SplitsPage />);
    await screen.findByText("Service A");
    const choose = (value: string) =>
      fireEvent.change(screen.getByLabelText("Valid from"), {
        target: { value },
      });
    choose("2030-01-01");
    choose("2031-01-01");
    await screen.findByText("Service A");
    await act(async () => late({ ...LISTED, list: null }));
    expect(screen.getByText("Service A")).toBeInTheDocument();
  });

  describe("finding a service", () => {
    const NAMES = [
      { service: "C1 Tourism", practice_codes: ["visa_c1_tourism"] },
      {
        service: "Investor KITAS 2 years (extension)",
        practice_codes: ["kitas_investor_2yr_extend"],
      },
      {
        service: "Investor KITAS 2 years (offshore)",
        practice_codes: ["kitas_investor_2yr_offshore"],
      },
      { service: "EPO (Exit Permit Only)", practice_codes: ["other_epo"] },
      { service: "Dependent/Spouse 1 year", practice_codes: [] },
      { service: "TSP (Termination Stay Permit)", practice_codes: [] },
      { service: "Child 1 year (Deposit)", practice_codes: [] },
    ];
    const open = async () => {
      getSplits.mockResolvedValue({
        ...LISTED,
        list: {
          ...LISTED.list!,
          rows: NAMES.map((name) => ({
            ...amounts({ ...name, section: "Permits" }),
            previous: null,
          })),
        },
      });
      render(<SplitsPage />);
      await screen.findByText("C1 Tourism");
    };
    const type = (value: string) =>
      fireEvent.change(screen.getByLabelText("Find a service"), {
        target: { value },
      });
    const shown = () =>
      NAMES.map((name) => name.service).filter((name) =>
        screen.queryByText(name),
      );

    it.each([
      ["", [0, 1, 2, 3, 4, 5, 6]],
      ["   ", [0, 1, 2, 3, 4, 5, 6]],
      ["epo", [3]],
      ["tsp", [5]],
      ["dependentspouse", [4]],
      ["c-1", [0, 6]],
      ["investor 2years", [1, 2]],
      ["permits epo", [3]],
      ["C1tourism", [0]],
      ["2 YEARS investor", [1, 2]],
      ["investor extend", [1]],
      ["(offshore) kitas", [2]],
      ["tour", [0]],
    ])("%j", async (value, rows) => {
      await open();
      type(value);
      expect(shown()).toEqual(rows.map((at) => NAMES[at].service));
    });

    it("says so when nothing answers, and brings the list back when cleared", async () => {
      await open();
      type("yacht");
      expect(screen.getByRole("status")).toHaveTextContent("“yacht”");
      type("investor");
      expect(screen.getByRole("status")).toHaveTextContent("2 of 7 services");
      type("yacht");
      expect(screen.queryByRole("table")).not.toBeInTheDocument();
      type("");
      expect(shown()).toHaveLength(NAMES.length);
      expect(screen.getByRole("status")).toBeEmptyDOMElement();
    });

    it("keeps what was typed when another date is opened", async () => {
      await open();
      type("epo");
      fireEvent.change(screen.getByLabelText("Valid from"), {
        target: { value: "2030-01-01" },
      });
      await screen.findByText("EPO (Exit Permit Only)");
      expect(shown()).toEqual(["EPO (Exit Permit Only)"]);
    });
  });

  it("names the list the struck-through amounts come from, only when there is one", async () => {
    getSplits.mockResolvedValueOnce(LISTED);
    const first = render(<SplitsPage />);
    await screen.findByText("Service A");
    expect(
      [...document.querySelectorAll("s")].map((s) =>
        s.textContent?.replace(/\u00a0/g, " "),
      ),
    ).toEqual(["Rp 50.000", "Rp 10.000"]);
    // jsdom has no layout: without it the hidden "was" widens the page on a phone.
    expect(screen.getByRole("region")).toHaveClass("relative");
    expect(
      await screen.findByText(/Struck through.*1 January 2030/),
    ).toBeInTheDocument();
    first.unmount();
    getSplits.mockResolvedValueOnce({
      ...LISTED,
      list: { ...LISTED.list!, previous_valid_from: null },
    });
    render(<SplitsPage />);
    await screen.findByText("Service A");
    expect(screen.queryByText(/Struck through/)).not.toBeInTheDocument();
  });

  it("tells someone the server refuses that the page is not theirs", async () => {
    getSplits.mockRejectedValue(
      Object.assign(new Error("no"), { statusCode: 403 }),
    );
    render(<SplitsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "only for the owner and the accountant",
    );
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("tells a failed load from a refusal, and an empty system from both", async () => {
    getSplits.mockRejectedValueOnce(new Error("down"));
    const first = render(<SplitsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "could not be loaded",
    );
    first.unmount();
    getSplits.mockResolvedValueOnce({ versions: [], list: null });
    render(<SplitsPage />);
    expect(
      await screen.findByText("No list has been saved yet."),
    ).toBeInTheDocument();
  });
});

describe("the link on Accounting", () => {
  it.each([
    ["zero@balizero.com", true],
    ["asya@balizero.com", true],
    ["subhi@balizero.com", false],
    ["board@example.invalid", false],
  ])("%s: %s", async (email, shown) => {
    getProfile.mockResolvedValue({ email } as Awaited<
      ReturnType<typeof api.getProfile>
    >);
    render(<SplitsLink />);
    if (shown)
      expect(
        await screen.findByRole("link", { name: /Prices and splits/ }),
      ).toHaveAttribute("href", "/accounting/splits");
    else {
      await act(async () => {});
      expect(screen.queryByRole("link")).not.toBeInTheDocument();
    }
  });
});
