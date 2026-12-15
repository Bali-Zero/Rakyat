/**
 * The Period line of the practice page. The test mocks `@/lib/api` (the HTTP calls of the
 * contract) and `sonner`, keeps the real ApiError, and fakes only `Date`. Names are invented.
 */
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  patch: vi.fn(),
  delete: vi.fn(),
}));
const toastMock = vi.hoisted(() => ({
  base: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
}));

vi.mock("@/lib/api", () => ({ api: apiMock }));
vi.mock("sonner", () => ({
  toast: Object.assign(toastMock.base, {
    dismiss: vi.fn(),
    success: toastMock.success,
    error: toastMock.error,
  }),
}));

import { PracticePeriodLine } from "./PracticePeriodLine";
import styles from "./PracticePeriodLine.module.css";

const URL = "/api/crm/practices/10/periods";
// 2026-11-30T16:30Z is 00:30 on 1 December in Bali.
const CREATED = "2026-11-30T16:30:00Z";
const NOW = "2026-12-09T05:00:00Z";

const MONTHLY = { key: "monthly_tax", label: "Monthly tax", unit: "month" };
const LKPM = {
  key: "investment_report",
  label: "Investment activity report (LKPM)",
  unit: "quarter",
};
const ANNUAL = {
  key: "annual_company_tax",
  label: "Annual company tax",
  unit: "year",
};

const claim = (
  id: number,
  duty: { key: string; label: string; unit: string },
  period: string,
  over: Record<string, unknown> = {},
) => ({
  id,
  company_id: 7,
  company_name: "Example One Ltd",
  duty_key: duty.key,
  duty_label: duty.label,
  unit: duty.unit,
  period_key: period,
  live: true,
  discharged_on: null,
  discharge_references: null,
  released_at: null,
  ...over,
});
const readOf = (claims: unknown[], duties: unknown[]) => ({ claims, duties });
const MONTH_NOV = claim(41, MONTHLY, "2026-11");
const MONTH_READ = readOf([MONTH_NOV], [MONTHLY]);
const UNSET_READ = readOf([], [MONTHLY]);
const BUNDLE = readOf(
  [
    claim(41, MONTHLY, "2026-11"),
    claim(42, LKPM, "2026-Q4"),
    claim(43, ANNUAL, "FY2026"),
  ],
  [ANNUAL, LKPM, MONTHLY],
);
const ROUNDS = readOf(
  [claim(51, LKPM, "2026-Q3"), claim(52, LKPM, "2026-Q1")],
  [LKPM],
);

const conflict = (code: string, message = `message of ${code}`, more = {}) =>
  new ApiError("Conflict", 409, { detail: { code, message, ...more } });

const line = () => screen.queryByTestId("practice-period-line");
const text = () => screen.getByTestId("practice-period-line").textContent;
const button = (name: string | RegExp) =>
  screen.getByRole("button", { name }) as HTMLButtonElement;
const noButton = (name: string | RegExp) =>
  expect(screen.queryByRole("button", { name })).toBeNull();
const field = (label: string) =>
  screen.getByLabelText(label) as HTMLSelectElement;
const settled = () => act(async () => {});

function mount(
  props: {
    status?: string;
    canEdit?: boolean;
    cockpit?: boolean;
    strict?: boolean;
    createdAt?: string;
  } = {},
) {
  const element = (
    <PracticePeriodLine
      practiceId={10}
      status={props.status ?? "on_process"}
      createdAt={props.createdAt ?? CREATED}
      canEdit={props.canEdit ?? true}
      cockpit={props.cockpit ?? false}
    />
  );
  return render(props.strict ? <StrictMode>{element}</StrictMode> : element);
}

async function shown(read: unknown, props?: Parameters<typeof mount>[0]) {
  apiMock.get.mockResolvedValue(read);
  const view = mount(props);
  await screen.findByTestId("practice-period-line");
  return view;
}

function noWrites() {
  expect(apiMock.put).not.toHaveBeenCalled();
  expect(apiMock.delete).not.toHaveBeenCalled();
  expect(apiMock.patch).not.toHaveBeenCalled();
}

beforeEach(() => {
  vi.clearAllMocks();
  apiMock.get.mockReset();
  apiMock.put.mockReset();
  apiMock.patch.mockReset();
  apiMock.delete.mockReset();
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(NOW));
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("what the line draws", () => {
  it("reads the periods of the practice and draws nothing while in flight", async () => {
    apiMock.get.mockReturnValue(new Promise(() => {}));
    mount();
    await settled();
    expect(line()).toBeNull();
    expect(apiMock.get).toHaveBeenCalledTimes(1);
    expect(apiMock.get).toHaveBeenCalledWith(URL);
    noWrites();
  });

  it.each([
    [
      "the read fails",
      () => apiMock.get.mockRejectedValue(new Error("offline")),
    ],
    [
      "the body is not the shape",
      () => apiMock.get.mockResolvedValue({ x: 1 }),
    ],
    ["the body is null", () => apiMock.get.mockResolvedValue(null)],
    [
      "a claim lacks a field",
      () => apiMock.get.mockResolvedValue(readOf([{ id: 1 }], [MONTHLY])),
    ],
  ])("draws nothing when %s", async (_name, arrange) => {
    arrange();
    mount();
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(1));
    await settled();
    expect(line()).toBeNull();
    noWrites();
  });

  it.each([
    ["no duty and no claim", readOf([], []), {}],
    ["a duty, no claim, no right to edit", UNSET_READ, { canEdit: false }],
    [
      "a duty, no claim, a completed practice",
      UNSET_READ,
      { status: "completed" },
    ],
    [
      "a duty, no claim, a cancelled practice",
      UNSET_READ,
      { status: "cancelled" },
    ],
  ])("draws nothing for %s", async (_name, read, props) => {
    apiMock.get.mockResolvedValue(read);
    mount(props);
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(1));
    await settled();
    expect(line()).toBeNull();
  });

  it("keeps what is drawn when a later read fails", async () => {
    await shown(MONTH_READ);
    apiMock.delete.mockRejectedValue(conflict("practice_closed"));
    apiMock.get.mockRejectedValue(new Error("offline"));
    await userEvent.click(button(/^Release/));
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(2));
    await settled();
    expect(text()).toContain("Monthly tax · November 2026 · Example One Ltd");
  });
});

describe("one monthly claim", () => {
  it.each([false, true])("is one line of words (strict %s)", async (strict) => {
    await shown(MONTH_READ, { strict });
    expect(text()).toContain(
      "Period: Monthly tax · November 2026 · Example One Ltd",
    );
    expect(screen.getByTestId("practice-period-line").dataset.state).toBe(
      "set",
    );
    expect(button("Release Monthly tax · November 2026")).toBeTruthy();
    noButton(/Mark filed|Edit filing|Set period|Add/);
  });

  it.each([
    ["completed", { status: "completed" }],
    ["cancelled", { status: "cancelled" }],
    ["not editable", { canEdit: false }],
  ])("has no Release when %s", async (_name, props) => {
    await shown(MONTH_READ, props);
    noButton(/Release/);
  });

  it("does not draw released claims, and offers Set period when only released ones remain", async () => {
    await shown(
      readOf(
        [
          claim(40, MONTHLY, "2026-10", {
            live: false,
            released_at: "2026-12-01T00:00:00Z",
          }),
        ],
        [MONTHLY],
      ),
    );
    expect(text()).toContain("Period: not set");
    expect(text()).not.toContain("October");
    expect(screen.getByTestId("practice-period-line").dataset.state).toBe(
      "unset",
    );
    expect(button("Set period")).toBeTruthy();
  });

  it("applies the cockpit class", async () => {
    await shown(MONTH_READ, { cockpit: true });
    expect(screen.getByTestId("practice-period-line").className).toContain(
      styles.cockpit,
    );
    cleanup();
    await shown(MONTH_READ);
    expect(screen.getByTestId("practice-period-line").className).not.toContain(
      styles.cockpit,
    );
  });
});

describe("Set period", () => {
  it("suggests the creation month in Bali, sends exactly the duty and period, and draws the answer", async () => {
    await shown(UNSET_READ, { strict: true });
    await userEvent.click(button("Set period"));
    const period = field("Period");
    expect(period.value).toBe("2026-12");
    expect(screen.queryByLabelText("Duty")).toBeNull();
    expect(document.activeElement).toBe(period);
    apiMock.put.mockResolvedValue(
      readOf([claim(60, MONTHLY, "2026-12")], [MONTHLY]),
    );
    await userEvent.click(button("Save"));
    await waitFor(() => expect(apiMock.put).toHaveBeenCalledTimes(1));
    expect(apiMock.put).toHaveBeenCalledWith(URL, {
      duty_key: "monthly_tax",
      period_key: "2026-12",
    });
    await waitFor(() =>
      expect(text()).toContain("Monthly tax · December 2026 · Example One Ltd"),
    );
    expect(toastMock.success).toHaveBeenCalledWith("Period set", {
      description: "Monthly tax · December 2026 · Example One Ltd",
    });
    expect(screen.queryByLabelText("Period")).toBeNull();
    expect(document.activeElement).toBe(button(/^Release/));
  });

  it("keeps an older creation month among the options", async () => {
    await shown(UNSET_READ, { createdAt: "2025-06-10T03:00:00+08:00" });
    await userEvent.click(button("Set period"));
    expect(field("Period").value).toBe("2025-06");
  });

  it("gives no suggestion for a creation time without a zone", async () => {
    await shown(UNSET_READ, { createdAt: "2026-11-30T16:30:00" });
    await userEvent.click(button("Set period"));
    expect(field("Period").value).toBe("");
    expect(button("Save").disabled).toBe(true);
  });

  it.each([
    ["quarter", readOf([], [LKPM])],
    ["year", readOf([], [ANNUAL])],
  ])(
    "starts a %s duty on Choose a period with Save disabled",
    async (_unit, read) => {
      await shown(read);
      await userEvent.click(button("Set period"));
      expect(field("Period").value).toBe("");
      expect(button("Save").disabled).toBe(true);
    },
  );

  it("closes on Cancel and on Escape, back to the button that opened it", async () => {
    await shown(UNSET_READ);
    await userEvent.click(button("Set period"));
    await userEvent.click(button("Cancel"));
    expect(screen.queryByLabelText("Period")).toBeNull();
    expect(document.activeElement).toBe(button("Set period"));
    await userEvent.click(button("Set period"));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByLabelText("Period")).toBeNull();
    noWrites();
  });
});

describe("refusals of Set period", () => {
  async function save(error: unknown) {
    await shown(UNSET_READ);
    await userEvent.click(button("Set period"));
    apiMock.put.mockRejectedValue(error);
    await userEvent.click(button("Save"));
    await waitFor(() => expect(apiMock.put).toHaveBeenCalled());
    return screen.findByRole("alert");
  }

  it("names the holder with a link", async () => {
    const alert = await save(
      conflict(
        "period_already_claimed",
        "Another practice already holds this period.",
        {
          holder: { practice_id: 77 },
        },
      ),
    );
    expect(alert.textContent).toContain(
      "Another practice already holds this period.",
    );
    const link = within(alert).getByRole("link", {
      name: "Held by practice #77",
    });
    expect(link.getAttribute("href")).toBe("/process/77");
    expect(field("Period").value).toBe("2026-12");
    expect(apiMock.get).toHaveBeenCalledTimes(1);
  });

  it("shows no number and no link when the holder is hidden", async () => {
    const alert = await save(
      conflict(
        "period_already_claimed",
        "Another practice already holds this period.",
      ),
    );
    expect(within(alert).queryByRole("link")).toBeNull();
    expect(alert.textContent).not.toMatch(/#|undefined/);
  });

  it("points to the subject line when the company is missing", async () => {
    const alert = await save(
      conflict("company_required", "Say which company this period is for."),
    );
    expect(alert.textContent).toContain(
      "Say which company this period is for.",
    );
    expect(alert.textContent).toContain(
      "Choose the company this practice is about in the line above, then save again.",
    );
    expect(field("Period")).toBeTruthy();
  });

  it.each([
    "practice_closed",
    "period_unit_mismatch",
    "duty_not_found",
    "type_not_claimer",
    "company_mismatch",
  ])("says the message of %s and reads again", async (code) => {
    const alert = await save(conflict(code));
    expect(alert.textContent).toBe(`message of ${code}`);
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(2));
  });

  it("says the string of a 404 and reads again", async () => {
    const alert = await save(
      new ApiError("Not found", 404, { detail: "Practice not found" }),
    );
    expect(alert.textContent).toBe("Practice not found");
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(2));
  });

  it("says the string of a 403 and does not read again", async () => {
    const msg =
      "You don't have permission to change the periods of this practice";
    const alert = await save(new ApiError("Forbidden", 403, { detail: msg }));
    expect(alert.textContent).toBe(msg);
    expect(apiMock.get).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["a 422", new ApiError("Unprocessable", 422, { detail: [{ msg: "x" }] })],
    ["a 500", new ApiError("Server", 500, { detail: "Internal server error" })],
    ["a network error", new Error("offline")],
  ])("says the generic sentence for %s", async (_name, error) => {
    const alert = await save(error);
    expect(alert.textContent).toBe("The period was not saved. Try again.");
    expect(apiMock.get).toHaveBeenCalledTimes(1);
  });

  it("says the generic sentence and reads again when the 200 fails the parser", async () => {
    await shown(UNSET_READ);
    await userEvent.click(button("Set period"));
    apiMock.put.mockResolvedValue({ x: 1 });
    await userEvent.click(button("Save"));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "The period was not saved. Try again.",
    );
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(2));
  });
});

describe("a Cancel right after a refusal committed", () => {
  it("gives the focus back to Set period when Cancel lands before the effects of the refusal ran", async () => {
    await shown(UNSET_READ);
    await userEvent.click(button("Set period"));
    apiMock.put.mockRejectedValue(conflict("period_not_allowed"));
    // Outside act the commit and its passive effects are separate tasks; a
    // mutation observer runs between them, which is where the person's click lands.
    const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
    const before = env.IS_REACT_ACT_ENVIRONMENT;
    env.IS_REACT_ACT_ENVIRONMENT = false;
    try {
      await new Promise<void>((done) => {
        const watch = new MutationObserver(() => {
          if (screen.queryByRole("alert") === null) return;
          watch.disconnect();
          fireEvent.click(button("Cancel"));
          done();
        });
        watch.observe(document.body, { childList: true, subtree: true });
        fireEvent.click(button("Save"));
      });
      await new Promise((r) => setTimeout(r, 50));
    } finally {
      env.IS_REACT_ACT_ENVIRONMENT = before;
    }
    expect(screen.queryByLabelText("Period")).toBeNull();
    expect(document.activeElement).toBe(button("Set period"));
  });
});

describe("the focus after a refusal, from where the person has gone", () => {
  it("does not keep the focus request of a refused Save once the person let go of Save", async () => {
    await shown(UNSET_READ);
    await userEvent.click(button("Set period"));
    apiMock.put.mockRejectedValue(conflict("period_not_allowed"));
    await userEvent.click(button("Save"));
    await screen.findByRole("alert");
    await settled();
    expect(document.activeElement).toBe(button("Save"));
    act(() => button("Save").blur());
    const period = field("Period");
    const other = [...period.options]
      .map((o) => o.value)
      .find((v) => v !== "" && v !== period.value)!;
    fireEvent.change(period, { target: { value: other } });
    await settled();
    expect(document.activeElement).toBe(document.body);
  });

  it("does not move it when the person went to another control of the editor, nor on a later render", async () => {
    await shown(UNSET_READ);
    await userEvent.click(button("Set period"));
    apiMock.put.mockRejectedValue(conflict("period_not_allowed"));
    const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
    const before = env.IS_REACT_ACT_ENVIRONMENT;
    env.IS_REACT_ACT_ENVIRONMENT = false;
    try {
      await new Promise<void>((done) => {
        const watch = new MutationObserver(() => {
          if (screen.queryByRole("alert") === null) return;
          watch.disconnect();
          // The refusal is committed, its effects have not run: the person tabs to Cancel.
          button("Cancel").focus();
          done();
        });
        watch.observe(document.body, { childList: true, subtree: true });
        fireEvent.click(button("Save"));
      });
      await new Promise((r) => setTimeout(r, 50));
    } finally {
      env.IS_REACT_ACT_ENVIRONMENT = before;
    }
    expect(document.activeElement).toBe(button("Cancel"));
    act(() => button("Cancel").blur());
    const period = field("Period");
    const other = [...period.options]
      .map((o) => o.value)
      .find((v) => v !== "" && v !== period.value)!;
    fireEvent.change(period, { target: { value: other } });
    await settled();
    expect(document.activeElement).toBe(document.body);
  });
});

describe("the focus after an accepted write, from where the person has gone", () => {
  it("does not hold the target when the focus rests outside the editor", async () => {
    const view = await shown(UNSET_READ);
    await userEvent.click(button("Set period"));
    let release: (v: unknown) => void = () => {};
    apiMock.put.mockReturnValue(new Promise((r) => (release = r)));
    await userEvent.click(button("Save"));
    await waitFor(() => expect(apiMock.put).toHaveBeenCalledTimes(1));
    // The person goes to a control outside the editor while the write runs.
    const outside = document.createElement("input");
    document.body.appendChild(outside);
    outside.focus();
    await act(async () => release(MONTH_READ));
    await settled();
    expect(screen.queryByLabelText("Period")).toBeNull();
    expect(document.activeElement).toBe(outside);
    act(() => outside.blur());
    outside.remove();
    view.rerender(
      <PracticePeriodLine
        practiceId={10}
        status="on_process"
        createdAt={CREATED}
        canEdit
        cockpit={false}
      />,
    );
    await settled();
    expect(document.activeElement).toBe(document.body);
  });
});

describe("a bundled practice", () => {
  it("lists the month under Period and the other duties under Also covers", async () => {
    await shown(BUNDLE);
    const rows = text() ?? "";
    expect(rows).toContain(
      "Period: Monthly tax · November 2026 · Example One Ltd",
    );
    expect(rows).toContain("Also covers: ");
    expect(rows).toContain(
      "Investment activity report (LKPM) · 2026-Q4 · Example One Ltd",
    );
    expect(rows).toContain("Annual company tax · FY2026 · Example One Ltd");
  });

  it("offers the other duties on Add, resets the period on a change, and sends the chosen duty", async () => {
    await shown(BUNDLE);
    await userEvent.click(button("Add"));
    const duty = field("Duty");
    const names = within(duty)
      .getAllByRole("option")
      .map((o) => o.textContent);
    expect(names).toEqual([
      "Annual company tax",
      "Investment activity report (LKPM)",
    ]);
    expect(names).not.toContain("Monthly tax");
    await userEvent.selectOptions(duty, "annual_company_tax");
    await userEvent.selectOptions(field("Period"), "FY2027");
    await userEvent.selectOptions(duty, "investment_report");
    expect(field("Period").value).toBe("");
    await userEvent.selectOptions(field("Period"), "2027-Q1");
    apiMock.put.mockResolvedValue(
      readOf([...BUNDLE.claims, claim(70, LKPM, "2027-Q1")], BUNDLE.duties),
    );
    await userEvent.click(button("Save"));
    await waitFor(() =>
      expect(apiMock.put).toHaveBeenCalledWith(URL, {
        duty_key: "investment_report",
        period_key: "2027-Q1",
      }),
    );
    await waitFor(() => expect(text()).toContain("2027-Q1"));
  });

  it("leaves held keys out of the options", async () => {
    await shown(BUNDLE);
    await userEvent.click(button("Add"));
    await userEvent.selectOptions(field("Duty"), "annual_company_tax");
    expect(
      within(field("Period")).queryByRole("option", { name: "FY2026" }),
    ).toBeNull();
  });

  it("offers Mark filed on the quarterly claim and none on the month or the year", async () => {
    await shown(BUNDLE);
    expect(
      button("Mark filed Investment activity report (LKPM) · 2026-Q4"),
    ).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /^Mark filed/ })).toHaveLength(
      1,
    );
  });
});

describe("the rounds of a yearly LKPM practice", () => {
  it("lists the rounds in period order, each with Mark filed", async () => {
    await shown(ROUNDS);
    const items = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(items[0]).toContain("2026-Q1");
    expect(items[1]).toContain("2026-Q3");
    expect(screen.getAllByRole("button", { name: /^Mark filed/ })).toHaveLength(
      2,
    );
    expect(
      screen.getByTestId("practice-period-line").textContent,
    ).not.toContain("not set");
  });

  it("offers Add a round without the held quarters", async () => {
    await shown(ROUNDS);
    await userEvent.click(button("Add a round"));
    const options = within(field("Period"))
      .getAllByRole("option")
      .map((o) => o.textContent);
    expect(options).not.toContain("2026-Q1");
    expect(options).not.toContain("2026-Q3");
    expect(options).toContain("2026-Q4");
    await userEvent.selectOptions(field("Period"), "2026-Q4");
    apiMock.put.mockResolvedValue(
      readOf([...ROUNDS.claims, claim(53, LKPM, "2026-Q4")], [LKPM]),
    );
    await userEvent.click(button("Save"));
    await waitFor(() =>
      expect(apiMock.put).toHaveBeenCalledWith(URL, {
        duty_key: "investment_report",
        period_key: "2026-Q4",
      }),
    );
  });

  it("refuses a round another practice holds, with the holder link", async () => {
    await shown(ROUNDS);
    await userEvent.click(button("Add a round"));
    await userEvent.selectOptions(field("Period"), "2026-Q4");
    apiMock.put.mockRejectedValue(
      conflict(
        "period_already_claimed",
        "Another practice already holds this period.",
        {
          holder: { practice_id: 77 },
        },
      ),
    );
    await userEvent.click(button("Save"));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByRole("link").getAttribute("href")).toBe(
      "/process/77",
    );
  });
});

describe("Mark filed", () => {
  const open = async (read = ROUNDS, props = {}) => {
    await shown(read, props);
    await userEvent.click(
      button("Mark filed Investment activity report (LKPM) · 2026-Q1"),
    );
  };

  it("defaults the date to today in Bali, with that day as the maximum", async () => {
    vi.setSystemTime(new Date("2026-12-09T23:30:00Z"));
    await open();
    const day = field("Date filed") as unknown as HTMLInputElement;
    expect(day.value).toBe("2026-12-10");
    expect(day.max).toBe("2026-12-10");
    expect(day.required).toBe(true);
    expect(document.activeElement).toBe(day);
    expect(field("Receipts (optional)")).toBeTruthy();
    expect(screen.getByText(/One per line/)).toBeTruthy();
  });

  it("sends the date and the trimmed non-blank receipts", async () => {
    await open();
    await userEvent.clear(field("Date filed"));
    await userEvent.type(field("Date filed"), "2026-10-20");
    await userEvent.type(
      field("Receipts (optional)"),
      "  ZZ-TEST-1 {Enter}{Enter}ZZ-TEST-2",
    );
    const filed = claim(52, LKPM, "2026-Q1", {
      discharged_on: "2026-10-20",
      discharge_references: ["ZZ-TEST-1", "ZZ-TEST-2"],
    });
    apiMock.patch.mockResolvedValue(
      readOf([claim(51, LKPM, "2026-Q3"), filed], [LKPM]),
    );
    await userEvent.click(button("Save"));
    await waitFor(() =>
      expect(apiMock.patch).toHaveBeenCalledWith(`${URL}/52`, {
        discharged_on: "2026-10-20",
        discharge_references: ["ZZ-TEST-1", "ZZ-TEST-2"],
      }),
    );
    await waitFor(() =>
      expect(text()).toContain("filed 20 Oct 2026 · 2 receipts"),
    );
    expect(toastMock.success).toHaveBeenCalledWith("Filing recorded");
    expect(screen.getByTestId("practice-period-line").dataset.state).toBe(
      "filed",
    );
    expect(
      button("Edit filing Investment activity report (LKPM) · 2026-Q1"),
    ).toBeTruthy();
  });

  it("leaves the key out when every line is blank", async () => {
    await open();
    await userEvent.type(field("Receipts (optional)"), "   {Enter}  ");
    apiMock.patch.mockResolvedValue(ROUNDS);
    await userEvent.click(button("Save"));
    await waitFor(() => expect(apiMock.patch).toHaveBeenCalledTimes(1));
    const body = apiMock.patch.mock.calls[0][1] as Record<string, unknown>;
    expect(body).toEqual({ discharged_on: "2026-12-09" });
    expect("discharge_references" in body).toBe(false);
  });

  it.each([
    ["21 lines", Array.from({ length: 21 }, (_, i) => `R${i}`).join("\n")],
    ["an 81-character line", "x".repeat(81)],
  ])(
    "disables Save with the limit sentence for %s",
    async (_name, receipts) => {
      await open();
      const box = field("Receipts (optional)");
      await userEvent.click(box);
      await userEvent.paste(receipts);
      expect(button("Save").disabled).toBe(true);
      expect(
        screen.getByText(/Up to 20 receipts, 80 characters each\./),
      ).toBeTruthy();
      expect(box.getAttribute("aria-describedby")).toBeTruthy();
    },
  );

  it("accepts 20 lines of 80 characters", async () => {
    await open();
    await userEvent.click(field("Receipts (optional)"));
    await userEvent.paste(
      Array.from({ length: 20 }, () => "y".repeat(80)).join("\n"),
    );
    expect(button("Save").disabled).toBe(false);
  });

  it("disables Save for no date", async () => {
    await open();
    await userEvent.clear(field("Date filed"));
    expect(button("Save").disabled).toBe(true);
  });

  it("opens Edit filing prefilled", async () => {
    const filed = claim(51, LKPM, "2026-Q3", {
      discharged_on: "2026-10-20",
      discharge_references: ["ZZ-TEST-1"],
    });
    await shown(readOf([filed], [LKPM]));
    expect(text()).toContain("filed 20 Oct 2026 · 1 receipt");
    await userEvent.click(button(/^Edit filing/));
    expect((field("Date filed") as unknown as HTMLInputElement).value).toBe(
      "2026-10-20",
    );
    expect(
      (field("Receipts (optional)") as unknown as HTMLTextAreaElement).value,
    ).toBe("ZZ-TEST-1");
  });

  it.each([
    ["practice_cancelled", "practice_cancelled"],
    ["claim_released", "claim_released"],
  ])("says the message of %s in the editor and reads again", async (code) => {
    await open();
    apiMock.patch.mockRejectedValue(conflict(code));
    await userEvent.click(button("Save"));
    expect((await screen.findByRole("alert")).textContent).toBe(
      `message of ${code}`,
    );
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(2));
  });

  it("says the generic sentence for a failed filing", async () => {
    await open();
    apiMock.patch.mockRejectedValue(new Error("offline"));
    await userEvent.click(button("Save"));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "The filing was not saved. Try again.",
    );
  });

  it("is offered on a completed practice, with no other control", async () => {
    await shown(ROUNDS, { status: "completed" });
    expect(screen.getAllByRole("button", { name: /^Mark filed/ })).toHaveLength(
      2,
    );
    noButton(/Set period|^Add|Release/);
  });
});

describe("a cancelled practice", () => {
  it("draws the claims with the note and no control", async () => {
    await shown(BUNDLE, { status: "cancelled" });
    expect(text()).toContain(
      "Cancelled: another practice can take these periods",
    );
    expect(text()).toContain("Monthly tax · November 2026");
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });
});

describe("Release", () => {
  it("sends one DELETE, draws the answer and says so", async () => {
    await shown(BUNDLE);
    apiMock.delete.mockResolvedValue(
      readOf(BUNDLE.claims.slice(1), BUNDLE.duties),
    );
    await userEvent.click(button("Release Monthly tax · November 2026"));
    await waitFor(() =>
      expect(apiMock.delete).toHaveBeenCalledWith(`${URL}/41`),
    );
    await waitFor(() => expect(text()).toContain("Period: not set"));
    expect(toastMock.success).toHaveBeenCalledWith("Period released");
    expect(button("Set period")).toBeTruthy();
  });

  it("sends one request for two fast clicks", async () => {
    await shown(MONTH_READ);
    let finish!: (v: unknown) => void;
    apiMock.delete.mockReturnValue(new Promise((r) => (finish = r)));
    const release = button(/^Release/);
    await act(async () => {
      release.click();
      release.click();
    });
    expect(apiMock.delete).toHaveBeenCalledTimes(1);
    await act(async () => finish(UNSET_READ));
  });

  it("toasts the refusal and reads again on practice_closed", async () => {
    await shown(MONTH_READ);
    apiMock.delete.mockRejectedValue(conflict("practice_closed"));
    await userEvent.click(button(/^Release/));
    await waitFor(() =>
      expect(toastMock.error).toHaveBeenCalledWith(
        "message of practice_closed",
      ),
    );
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(2));
  });

  it("toasts the generic sentence for a failure", async () => {
    await shown(MONTH_READ);
    apiMock.delete.mockRejectedValue(new Error("offline"));
    await userEvent.click(button(/^Release/));
    await waitFor(() =>
      expect(toastMock.error).toHaveBeenCalledWith(
        "The period was not released. Try again.",
      ),
    );
    expect(document.activeElement).toBe(button(/^Release/));
  });
});

describe("a claim on a duty the type no longer covers", () => {
  it("says so and still offers Release when open", async () => {
    await shown(readOf([claim(80, ANNUAL, "FY2025")], [MONTHLY]));
    expect(text()).toContain("Annual company tax · FY2025 · Example One Ltd");
    expect(text()).toContain("This service no longer covers this duty");
    expect(button("Release Annual company tax · FY2025")).toBeTruthy();
  });
});

describe("lifetime and races", () => {
  it("sets no state and says nothing after an unmount during a write", async () => {
    const { unmount } = await shown(MONTH_READ);
    let finish!: (v: unknown) => void;
    apiMock.delete.mockReturnValue(new Promise((r) => (finish = r)));
    await userEvent.click(button(/^Release/));
    unmount();
    await act(async () => finish(UNSET_READ));
    expect(toastMock.success).not.toHaveBeenCalled();
    expect(toastMock.error).not.toHaveBeenCalled();
  });

  it("does not let a read that answers after a write overwrite it", async () => {
    await shown(MONTH_READ);
    let late!: (v: unknown) => void;
    apiMock.delete.mockRejectedValue(conflict("practice_closed"));
    apiMock.get.mockReturnValue(new Promise((r) => (late = r)));
    await userEvent.click(button(/^Release/));
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(2));
    apiMock.delete.mockResolvedValue(UNSET_READ);
    await userEvent.click(button(/^Release/));
    await waitFor(() => expect(text()).toContain("Period: not set"));
    await act(async () => late(MONTH_READ));
    expect(text()).toContain("Period: not set");
  });
});
describe("Mark filed: no date after today", () => {
  const open = async () => {
    await shown(ROUNDS);
    await userEvent.click(
      button("Mark filed Investment activity report (LKPM) · 2026-Q1"),
    );
  };

  it("disables Save for tomorrow in Bali and sends nothing; today is allowed", async () => {
    await open();
    // 2026-12-09T05:00Z is 13:00 on 9 December in Bali.
    await userEvent.clear(field("Date filed"));
    await userEvent.type(field("Date filed"), "2026-12-10");
    expect(button("Save")).toBeDisabled();
    await userEvent.click(button("Save"));
    expect(apiMock.patch).not.toHaveBeenCalled();
    await userEvent.clear(field("Date filed"));
    await userEvent.type(field("Date filed"), "2026-12-09");
    expect(button("Save")).toBeEnabled();
  });
});

describe("a malformed filing day", () => {
  it("draws nothing and throws nothing", async () => {
    apiMock.get.mockResolvedValue(
      readOf(
        [claim(52, LKPM, "2026-Q1", { discharged_on: "31/10/2026" })],
        [LKPM],
      ),
    );
    mount();
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(1));
    await settled();
    expect(line()).toBeNull();
  });
});
