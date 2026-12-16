import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/logger", () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

const nav = vi.hoisted(() => ({
  replace: vi.fn(),
  person: null as string | null,
  view: null as string | null,
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({
    replace: (href: string, options?: { scroll?: boolean }) => {
      nav.replace(href, options);
      const url = new URL(href, "http://localhost");
      nav.person = url.searchParams.get("person");
      nav.view = url.searchParams.get("view");
    },
  }),
  useSearchParams: () => ({
    get: (key: string) =>
      key === "person" ? nav.person : key === "view" ? nav.view : null,
  }),
}));

const capsState = vi.hoisted(() => ({
  value: {
    capabilities: {
      hr_admin: false,
      accounting_admin: false,
      has_employee_record: true,
      people_scope: null as "all" | "scoped" | null,
      hr_edit: false,
      hr_card_write: false,
      hr_payroll_write: false,
    },
    loaded: true,
    failed: false,
  },
}));
vi.mock("@/lib/hr/use-hr-capabilities", () => ({
  useHrCapabilities: () => capsState.value,
}));

import { api } from "@/lib/api";
import type { MyHrOverview } from "@/lib/api/hr/hr";
import { tokenFor } from "@/lib/auth/session-test-utils";
import MyHrPage from "../me/page";

// A pending fetch the test resolves by hand; `auth` records the bearer the
// request really carried.
interface Pending {
  auth: string | undefined;
  resolve: (body: unknown, status?: number) => void;
}
let pendingOverview: Pending[];
let pendingDesk: Pending[];
let pendingPeople: Pending[];
let pendingFolder: Pending[];

function mockTransport() {
  pendingOverview = [];
  pendingDesk = [];
  pendingPeople = [];
  pendingFolder = []; // "Your HR folder" (C15): never answered here, it shows its loading line
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const url = new URL(
      input instanceof Request ? input.url : String(input),
      window.location.origin,
    );
    const bucket = url.pathname.endsWith("/hr/me/overview")
      ? pendingOverview
      : url.pathname.endsWith("/hr/me/delivery-desk")
        ? pendingDesk
        : url.pathname.endsWith("/hr/people")
          ? pendingPeople
          : url.pathname.endsWith("/hr/me/folder")
            ? pendingFolder
            : null;
    if (!bucket) throw new Error(`Unexpected My HR request: ${url.pathname}`);
    const headers = (init as { headers: Record<string, string> }).headers;
    return new Promise<Response>((resolve) => {
      bucket.push({
        auth: headers["Authorization"],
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

const WITA_DAY = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Makassar",
});
const THIS_MONTH = WITA_DAY.format(new Date()).slice(0, 7);

// Synthetic data only: no real person, zero-filled numbers.
function overview(owner: string, name = "Made Contoh"): MyHrOverview {
  return {
    team_member_id: owner,
    card: {
      employee_id: 1,
      full_name: name,
      role: "Staff",
      department: "Ops",
      hire_date: "2024-01-15",
      is_active: true,
      ptkp_status: "TK/0",
      base_salary_idr: 1000,
      npwp: null,
      bpjs_kesehatan_number: null,
      bpjs_ketenagakerjaan_number: null,
      bank_name: "Contoh Bank",
      bank_account: "000000000",
      bank_account_holder: "CONTOH",
      legal_name: name,
      nik: null,
      birth_place: null,
      birth_date: null,
      gender: null,
      address: null,
      religion: null,
      marital_status: null,
      employer_entity: "PT Contoh",
      unit: "Unit Contoh",
      contract: { number: "C-000" },
      documents: {
        ktp: { present: false, file_id: null },
        kk: { present: false, file_id: null },
        npwp: { present: false, file_id: null },
        bpjs_kes: { present: false, file_id: null },
        bpjs_tk: { present: false, file_id: null },
        contract: { present: false, file_id: null },
      },
      end_date: null,
    },
    payslips: [
      {
        id: 31,
        payroll_year: 2026,
        payroll_month: 10,
        net_salary_idr: 1111,
        base_salary_idr: 1000,
        bonus_total_idr: 200,
        allowance_total_idr: 0,
        deduction_total_idr: 89,
        thr_idr: 0,
      },
      {
        id: 30,
        payroll_year: 2026,
        payroll_month: 9,
        net_salary_idr: 1000,
        base_salary_idr: 1000,
        bonus_total_idr: 0,
        allowance_total_idr: 0,
        deduction_total_idr: 0,
        thr_idr: 0,
      },
    ],
    bonuses: [
      {
        id: 5,
        practice_type_code: "VISA",
        awarded_at: new Date().toISOString(),
        status: "approved",
        amount_idr: 500,
      },
    ],
    bonus_totals: { month_total_idr: 500, month_count: 1, year_total_idr: 500 },
    leave: {
      balances: [
        {
          id: 1,
          leave_type_id: 1,
          code: "annual",
          leave_type_name: "Annual leave",
          is_paid: true,
          balance_year: 2026,
          allocated_days: 12,
          carried_over: 0,
          used_days: 2,
          pending_days: 1,
        },
      ],
      requests: [
        {
          id: 9,
          leave_type_name: "Annual leave",
          start_date: "2026-12-01",
          end_date: "2026-12-02",
          total_days: 2,
          status: "pending",
          requested_at: null,
        },
      ],
    },
    attendance: [
      {
        month: THIS_MONTH,
        days_present: 4,
        hours: 32,
        avg_clock_in: "09:10",
        late_incidents: 1,
      },
    ],
  };
}

function deliveryDesk(owner: string, service: string, amount: number) {
  const earned = new Date().toISOString();
  return {
    team_member_id: owner,
    on_payroll: true,
    month: THIS_MONTH + "-01",
    milestones: 1,
    target: null,
    totals: {
      pending: amount,
      approved: 0,
      paid: 0,
      awaiting_rate: 0,
      payroll_locked: 0,
    },
    recent: [
      {
        practice_id: 41,
        service,
        event_kind: "electronic_visa_issued",
        earned_at: earned,
        awarded_at: earned,
        status: "pending",
        amount_idr: amount,
      },
    ],
    next_case: null,
  };
}

const EMPTY = (owner: string): MyHrOverview => ({
  ...overview(owner),
  payslips: [],
  bonuses: [],
  bonus_totals: { month_total_idr: 0, month_count: 0, year_total_idr: 0 },
  leave: { balances: [], requests: [] },
  attendance: [],
});

const settle = () => act(async () => {});
const storageEvent = (key: string) =>
  window.dispatchEvent(new StorageEvent("storage", { key }));
const shown = (name: string) => screen.queryByText(new RegExp(name));

async function loaded(sub: string, body: MyHrOverview) {
  localStorage.setItem("auth_token", tokenFor(sub));
  render(<MyHrPage />);
  await waitFor(() => expect(pendingOverview).toHaveLength(1));
  await act(async () => pendingOverview[0].resolve(body));
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
  localStorage.clear();
  nav.person = null;
  nav.view = null;
  capsState.value = {
    capabilities: {
      hr_admin: false,
      accounting_admin: false,
      has_employee_record: true,
      people_scope: null,
      hr_edit: false,
      hr_card_write: false,
      hr_payroll_write: false,
    },
    loaded: true,
    failed: false,
  };
  mockTransport();
});
afterEach(() => {
  vi.restoreAllMocks();
});

describe("One My HR routing", () => {
  const emptyRoster = (scope: "all" | "scoped") => ({
    viewer_team_member_id: "A",
    scope,
    can_edit: scope === "all",
    people: [],
    pulse: null,
  });

  it("shows the personal page to a member without People scope", async () => {
    localStorage.setItem("auth_token", tokenFor("A"));
    render(<MyHrPage />);

    await waitFor(() => expect(pendingOverview).toHaveLength(1));
    expect(pendingPeople).toHaveLength(0);
  });

  it("shows Me by default and switches an admin with a record to Everyone", async () => {
    capsState.value.capabilities = {
      ...capsState.value.capabilities,
      hr_admin: true,
      people_scope: "all",
      hr_edit: true,
    };
    localStorage.setItem("auth_token", tokenFor("A"));
    const { rerender } = render(<MyHrPage />);

    await waitFor(() => expect(pendingOverview).toHaveLength(1));
    expect(screen.getByRole("button", { name: "Me" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    fireEvent.click(screen.getByRole("button", { name: "Everyone" }));
    expect(nav.replace).toHaveBeenCalledWith("/hr/me?view=people", {
      scroll: false,
    });

    rerender(<MyHrPage />);
    await waitFor(() => expect(pendingPeople).toHaveLength(1));
    await act(async () => pendingPeople[0].resolve(emptyRoster("all")));
    expect(
      screen.getByRole("heading", { level: 1, name: "My HR" }),
    ).toBeVisible();
  });

  it("opens the People console directly when person is in the URL", async () => {
    capsState.value.capabilities = {
      ...capsState.value.capabilities,
      hr_admin: true,
      people_scope: "all",
      hr_edit: true,
    };
    nav.person = "11111111-1111-4111-8111-111111111111";
    localStorage.setItem("auth_token", tokenFor("A"));
    render(<MyHrPage />);

    await waitFor(() => expect(pendingPeople).toHaveLength(1));
    expect(pendingOverview).toHaveLength(0);
  });

  it("shows only the console to a viewer with scope and no employee record", async () => {
    capsState.value.capabilities = {
      ...capsState.value.capabilities,
      people_scope: "all",
      has_employee_record: false,
    };
    localStorage.setItem("auth_token", tokenFor("A"));
    render(<MyHrPage />);

    await waitFor(() => expect(pendingPeople).toHaveLength(1));
    expect(pendingOverview).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "Me" })).toBeNull();
  });

  it("labels the scoped viewer's People switch My team", () => {
    capsState.value.capabilities = {
      ...capsState.value.capabilities,
      people_scope: "scoped",
    };
    render(<MyHrPage />);

    expect(screen.getByRole("button", { name: "My team" })).toBeVisible();
  });

  it("does not fetch the personal overview while capabilities are loading", async () => {
    capsState.value.loaded = false;
    localStorage.setItem("auth_token", tokenFor("A"));
    render(<MyHrPage />);
    await settle();

    expect(pendingOverview).toHaveLength(0);
    expect(pendingPeople).toHaveLength(0);
  });
});

describe("My HR page (/hr/me), off-payroll viewer", () => {
  it("shows no Pay panel, payslip, bonus or first-payslip nag, but keeps Time and Me", async () => {
    const off: MyHrOverview = {
      ...EMPTY("A"),
      card: { ...overview("A").card, on_payroll: false, base_salary_idr: null },
    };
    await loaded("A", off);
    expect(screen.queryByRole("button", { name: /^Pay/ })).toBeNull();
    expect(screen.getByRole("button", { name: /^Time/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Me/ })).toBeInTheDocument();
    expect(shown("payslip")).toBeNull();
    expect(shown("bonus")).toBeNull();
    expect(shown("Take-home")).toBeNull();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain(
      "Made",
    );
  });

  it("an on-payroll viewer still gets the Pay panel", async () => {
    await loaded("A", overview("A"));
    expect(screen.getByRole("button", { name: /^Pay/ })).toBeInTheDocument();
  });
});

describe("My HR page (/hr/me)", () => {
  it("retains a marked snapshot on a temporary failure but clears it if access is refused", async () => {
    await loaded("A", overview("A"));
    act(() => window.dispatchEvent(new Event("focus")));
    await waitFor(() => expect(pendingOverview).toHaveLength(2));
    await act(async () => pendingOverview[1].resolve({}, 503));
    expect(screen.getByText(/Showing the last HR update/)).toBeVisible();
    expect(shown("Made")).not.toBeNull();
    act(() => window.dispatchEvent(new Event("focus")));
    await waitFor(() => expect(pendingOverview).toHaveLength(3));
    await act(async () => pendingOverview[2].resolve({}, 403));
    expect(shown("Made")).toBeNull();
    expect(screen.queryByText(/Showing the last HR update/)).toBeNull();
  });

  it("refreshes the delivery desk and the personal ledger when HR approves in another session", async () => {
    vi.useFakeTimers();
    try {
      localStorage.setItem("auth_token", tokenFor("A"));
      const { unmount } = render(<MyHrPage />);
      const before = overview("A");
      before.bonuses[0].status = "pending";
      await act(async () => pendingOverview[0].resolve(before));
      const desk = deliveryDesk("A", "Synthetic service", 500);
      await act(async () => pendingDesk[0].resolve(desk));
      const bonusRow = () => screen.getByText("VISA").closest("li")!;
      expect(within(bonusRow()).getByText(/pending/i)).toBeInTheDocument();

      const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
      fireEvent(document, new Event("visibilitychange"));
      await act(async () => vi.advanceTimersByTimeAsync(60_000));
      expect(pendingOverview).toHaveLength(1);
      expect(pendingDesk).toHaveLength(1);
      hidden.mockReturnValue(false);
      // Restore visibility; the next timer must also notice changes made in another session.
      fireEvent(document, new Event("visibilitychange"));
      await act(async () => {
        pendingOverview[1].resolve(before);
        pendingDesk[1].resolve(desk);
      });
      await act(async () => vi.advanceTimersByTimeAsync(30_000));
      expect(pendingDesk).toHaveLength(3);
      expect(pendingOverview).toHaveLength(3);
      // Both requests are outstanding: another wake-up must not start duplicate reads.
      fireEvent.focus(window);
      expect(pendingDesk).toHaveLength(3);
      expect(pendingOverview).toHaveLength(3);
      await act(async () => {
        pendingOverview[2].resolve(overview("A"));
        pendingDesk[2].resolve({
          ...desk,
          totals: { ...desk.totals, pending: 0, approved: 500 },
        });
      });
      expect(within(bonusRow()).getByText(/approved/i)).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: /Approved\s*Rp\s+500/ }),
      ).toBeInTheDocument();
      unmount();
      await act(async () => vi.advanceTimersByTimeAsync(60_000));
      expect(pendingDesk).toHaveLength(3);
      expect(pendingOverview).toHaveLength(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows the member's portrait in the header when the card carries one", async () => {
    localStorage.setItem("auth_token", tokenFor("A"));
    render(<MyHrPage />);
    await waitFor(() => expect(pendingOverview).toHaveLength(1));
    const body = overview("A");
    body.card.avatar_url = "/static/team/contoh.jpg";
    await act(async () => pendingOverview[0].resolve(body));
    expect(screen.getByAltText("Made Contoh")).toHaveAttribute(
      "src",
      "/static/team/contoh.jpg",
    );
  });

  it("shows initials, and no image, when the card has no avatar", async () => {
    localStorage.setItem("auth_token", tokenFor("A"));
    render(<MyHrPage />);
    await waitFor(() => expect(pendingOverview).toHaveLength(1));
    const body = overview("A");
    body.card.avatar_url = null;
    await act(async () => pendingOverview[0].resolve(body));
    expect(screen.queryByAltText("Made Contoh")).toBeNull();
    expect(screen.getByRole("img", { name: "Made Contoh" })).toHaveTextContent(
      "MC",
    );
  });

  it("reads the overview with the bearer and renders Pay, Time and Me", async () => {
    const token = tokenFor("A");
    localStorage.setItem("auth_token", token);
    render(<MyHrPage />);
    await waitFor(() => expect(pendingOverview).toHaveLength(1));
    expect(pendingOverview[0].auth).toBe(`Bearer ${token}`);
    await act(async () => pendingOverview[0].resolve(overview("A")));

    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain(
      "Made",
    );
    expect(screen.getByRole("button", { name: /^Pay/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Time/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Me/ })).toBeInTheDocument();
    // Pay panel: take-home of the latest payslip, bonus chip from the server totals.
    expect(screen.getAllByText(/1\.111/).length).toBeGreaterThan(0);
    expect(screen.getByText(/bonuses this month/)).toBeInTheDocument();
    // Detail below: payslip rows link to the existing detail page.
    const link = screen.getByRole("link", { name: /October 2026/ });
    expect(link).toHaveAttribute("href", "/hr/payroll/31");
    expect(
      screen.getByText(/Base Rp\s1\.000 · bonuses Rp\s200 · deductions Rp\s89/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "You can see this, and so can the people authorised to manage HR at Bali Zero.",
      ),
    ).toBeInTheDocument();
    expect(document.querySelector("[data-sentry-block]")).not.toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /^Time/ }));
    expect(screen.getByText(/Request leave/).closest("a")).toHaveAttribute(
      "href",
      "/hr/leave/request",
    );
    expect(screen.getByText(/9 days left/)).toBeInTheDocument();
    expect(screen.getAllByText(/3 on time · 1 late/).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: /^Me/ }));
    expect(screen.getByText("About you")).toBeInTheDocument();
  });

  it("mounts the HR folder panel in the Me view", async () => {
    await loaded("A", overview("A"));
    fireEvent.click(screen.getByRole("button", { name: /^Me/ }));
    expect(screen.getByText("Your HR folder")).toBeVisible();
    await waitFor(() => expect(pendingFolder).toHaveLength(1));
    expect(screen.getByText(/Loading your folder/)).toBeVisible();
  });

  it("A -> B in another tab clears A at once and shows B once B's response is accepted", async () => {
    await loaded("A", overview("A", "Made Contoh"));
    expect(shown("Made")).not.toBeNull();
    const bonusA = deliveryDesk("A", "Synthetic visa A", 123456);
    await waitFor(() => expect(pendingDesk).toHaveLength(1));
    expect(pendingDesk[0].auth).toBe(pendingOverview[0].auth);
    await act(async () => pendingDesk[0].resolve(bonusA));
    expect(
      screen.getByRole("link", { name: "Synthetic visa A" }),
    ).toBeVisible();
    act(() => window.dispatchEvent(new Event("kita:delivery-changed")));
    await waitFor(() => expect(pendingDesk).toHaveLength(2));

    const tokenB = tokenFor("B");
    localStorage.setItem("auth_token", tokenB);
    act(() => storageEvent("auth_token"));
    expect(shown("Made")).toBeNull();
    expect(shown("Synthetic visa A")).toBeNull(); // Both panels clear before B's response.
    expect(screen.queryAllByText(/123\.456/)).toHaveLength(0);
    await waitFor(() => expect(pendingOverview).toHaveLength(3));
    expect(pendingOverview[2].auth).toBe(`Bearer ${tokenB}`);
    await act(async () => {
      pendingOverview[2].resolve(overview("B", "Ketut Contoh"));
      pendingOverview[1].resolve(overview("A", "Made Contoh"));
    });
    expect(shown("Ketut")).not.toBeNull();
    await waitFor(() => expect(pendingDesk).toHaveLength(3));
    expect(pendingDesk[2].auth).toBe(`Bearer ${tokenB}`);
    await act(async () =>
      pendingDesk[2].resolve(deliveryDesk("B", "Synthetic visa B", 654321)),
    );
    await act(async () => pendingDesk[1].resolve(bonusA)); // A's delayed refresh loses the race.
    expect(
      screen.getByRole("link", { name: "Synthetic visa B" }),
    ).toBeVisible();
    expect(shown("Synthetic visa A")).toBeNull();
    expect(screen.queryAllByText(/123\.456/)).toHaveLength(0);
    expect(shown("Made")).toBeNull();
  });

  it("logout clears the page and a late response is dropped", async () => {
    await loaded("A", overview("A"));
    // A reload in flight when the user signs out.
    act(() => storageEvent("auth_token")); // re-binds: fetch #2
    await waitFor(() => expect(pendingOverview).toHaveLength(2));
    act(() => api.clearToken());
    expect(shown("Made")).toBeNull();
    await act(async () => pendingOverview[1].resolve(overview("A")));
    expect(shown("Made")).toBeNull();
    await act(async () =>
      pendingDesk[0].resolve(deliveryDesk("A", "Synthetic visa A", 123456)),
    );
    expect(shown("Synthetic visa A")).toBeNull();
    expect(
      screen.queryByRole("heading", { name: "My delivery bonuses" }),
    ).toBeNull();
    expect(pendingOverview).toHaveLength(2);
    expect(pendingDesk).toHaveLength(1); // neither panel refetched without an identity
  });

  it("a response whose team_member_id differs from the sent sub is not shown", async () => {
    await loaded("A", overview("B", "Ketut Contoh"));
    expect(shown("Ketut")).toBeNull();
    expect(shown("Contoh")).toBeNull();
    expect(screen.getByRole("status").textContent).toMatch(/session changed/i);
  });

  it("a response whose request went out cookie-only (no bearer) is not shown", async () => {
    const real = api.requestWithCredential.bind(api);
    vi.spyOn(api, "requestWithCredential").mockImplementation((e, o, t) => {
      localStorage.removeItem("auth_token"); // another tab logged out, no event yet
      return real(e, o, t);
    });
    localStorage.setItem("auth_token", tokenFor("A"));
    render(<MyHrPage />);
    await waitFor(() => expect(pendingOverview).toHaveLength(1));
    expect(pendingOverview[0].auth).toBeUndefined();
    await act(async () => pendingOverview[0].resolve(overview("A")));
    expect(shown("Made")).toBeNull();
    expect(shown("Contoh")).toBeNull();
  });

  it("with no bearer at all nothing is requested and nothing is shown", async () => {
    render(<MyHrPage />);
    await settle();
    await settle();
    expect(pendingOverview).toHaveLength(0);
    expect(pendingDesk).toHaveLength(0);
    expect(shown("Made")).toBeNull();
  });

  it("empty states: no payslip, no leave balance, no attendance, no bonus", async () => {
    await loaded("A", EMPTY("A"));
    expect(
      screen.getByText(/Your first payslip is on its way/),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Your first payslip will show up here after payday."),
    ).toBeInTheDocument();
    expect(screen.getByText("No bonus yet this month")).toBeInTheDocument();
    expect(screen.getByText(/No bonuses yet this year/)).toBeInTheDocument();
    expect(screen.getByText("No leave balance yet")).toBeInTheDocument();
    expect(screen.getByText("No clock-in this month yet")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Time/ }));
    expect(
      screen.getByText(/You have not asked for any leave yet/),
    ).toBeInTheDocument();
    expect(screen.getByText("No clock-in recorded yet.")).toBeInTheDocument();
  });

  it("an unreadable late record never claims 'never late'", async () => {
    const body = overview("A");
    body.attendance = [{ ...body.attendance[0], late_incidents: null }];
    await loaded("A", body);
    expect(screen.queryByText(/never late/)).toBeNull();
    expect(screen.getByText(/Usually in at 09:10/)).toBeInTheDocument();
  });

  it("a member without an HR record is told so, not shown an error", async () => {
    localStorage.setItem("auth_token", tokenFor("A"));
    render(<MyHrPage />);
    await waitFor(() => expect(pendingOverview).toHaveLength(1));
    await act(async () =>
      pendingOverview[0].resolve({ detail: "no record" }, 404),
    );
    expect(screen.getByText(/No HR record is linked/)).toBeInTheDocument();
  });

  it("shows a legacy paper as exactly 'On file — not yet in the HR folder', no link, no value", async () => {
    const base = overview("A");
    const legacy: MyHrOverview = {
      ...base,
      card: {
        ...base.card,
        documents: {
          ...base.card.documents,
          ktp: { present: true, file_id: null },
        },
      },
    };
    await loaded("A", legacy);
    fireEvent.click(screen.getByRole("button", { name: /^Me/ }));
    expect(
      screen.getByText("ID card (KTP) · On file — not yet in the HR folder"),
    ).toBeInTheDocument();
    expect(document.querySelector('a[href*="drive.google.com"]')).toBeNull();
  });
  it("opens the member's own verified papers through kita, never through Drive", async () => {
    const base = overview("A");
    const verified: MyHrOverview = {
      ...base,
      card: {
        ...base.card,
        documents: {
          ...base.card.documents,
          ktp: { present: true, file_id: "fakeFileIdKtp0000000001" },
          contract: { present: true, file_id: "fakeFileIdContract00001" },
        },
      },
    };
    await loaded("A", verified);
    fireEvent.click(screen.getByRole("button", { name: /^Me/ }));
    const ktp = screen.getByRole("link", { name: /ID card \(KTP\)/ });
    expect(ktp).toHaveAttribute("href", "/api/hr/me/documents/ktp/file");
    expect(ktp).toHaveAttribute("target", "_blank");
    expect(screen.getByRole("link", { name: /^Contract/ })).toHaveAttribute(
      "href",
      "/api/hr/me/documents/contract/file",
    );
    expect(document.querySelector('a[href*="drive.google.com"]')).toBeNull();
    expect(document.body.innerHTML).not.toContain("fakeFileIdKtp0000000001");
    expect(screen.getByText("Family card (KK) · missing")).toBeInTheDocument();
  });
  it("groups bonuses by month and source, and the Pay card shows the month still waiting", async () => {
    const mk = (
      id: number,
      code: string,
      at: string,
      status: string,
      amount: number,
    ) => ({
      id,
      practice_type_code: code,
      awarded_at: at,
      status,
      amount_idr: amount,
    });
    const body: MyHrOverview = {
      ...overview("A"),
      bonuses: [
        mk(1, "editorial_article", "2020-11-10T01:00:00Z", "approved", 5000),
        mk(2, "editorial_article", "2020-11-09T01:00:00Z", "approved", 5000),
        mk(3, "VISA", "2020-11-08T01:00:00Z", "approved", 3000),
        mk(4, "VISA", "2020-10-08T01:00:00Z", "paid", 700),
        mk(5, "VISA", "2020-10-07T01:00:00Z", "rejected", 900),
      ],
      bonus_totals: {
        month_total_idr: 0,
        month_count: 0,
        year_total_idr: 13700,
      },
    };
    await loaded("A", body);
    expect(screen.getByText(/November 2020/)).toBeInTheDocument();
    expect(screen.getByText(/October 2020/)).toBeInTheDocument();
    expect(screen.getByText(/Editorial · 2 · Rp\s10\.000/)).toBeInTheDocument();
    expect(screen.getByText(/Deliveries · 1 · Rp\s3\.000/)).toBeInTheDocument();
    expect(screen.getByText("1 not approved")).toBeInTheDocument();
    expect(screen.getByText("Waiting for the bonus run")).toBeInTheDocument();
    expect(screen.queryByText(/earlier this year/)).toBeNull();
    expect(
      screen.getByRole("link", { name: "Your editorial entries" }),
    ).toHaveAttribute("href", "/hr/editorial");
    expect(screen.getByText(/waiting · November bonuses/)).toBeInTheDocument();
  });

  it("shows only the unpaid part of a partly paid earlier month on the Pay card", async () => {
    const mk = (id: number, at: string, status: string, amount: number) => ({
      id,
      practice_type_code: "VISA",
      awarded_at: at,
      status,
      amount_idr: amount,
    });
    const body: MyHrOverview = {
      ...overview("A"),
      bonuses: [
        mk(1, "2020-11-10T01:00:00Z", "approved", 5000),
        mk(2, "2020-11-09T01:00:00Z", "pending", 2000),
        mk(3, "2020-11-08T01:00:00Z", "paid", 90000),
        mk(4, "2020-10-08T01:00:00Z", "rejected", 1000),
      ],
      bonus_totals: {
        month_total_idr: 0,
        month_count: 0,
        year_total_idr: 97000,
      },
    };
    await loaded("A", body);
    expect(
      screen.getByText(
        /Rp\s5\.000 waiting · November bonuses \(\+Rp\s2\.000 in review\)/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Rp\s97\.000 waiting/)).toBeNull();
    expect(screen.getByText(/October 2020/)).toBeInTheDocument();
    expect(screen.getByText("1 not approved")).toBeInTheDocument();
  });
});
