import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FOCUS } from "@/components/workspace/r19";
import type {
  ClientLeadsTo,
  ClientLeadsToRow,
} from "@/lib/types/client-leads-to";
import {
  ServicesStillNeeded,
  groupServicesByCompany,
  servicesStillNeededShown,
} from "./ServicesStillNeeded";
const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
const row: ClientLeadsToRow = {
  company: null,
  to: { key: "zz", label: "Zz service" },
  reason: "Zz reason",
  earliest: "Zz timing",
  one_per: "person",
  period: null,
  state: "missing",
  from: [{ practice_id: 1, type_name: "Zz type", link_id: 2 }],
  has: [],
  covered_periods: [],
};
const read = (rows: ClientLeadsToRow[] = [row]): ClientLeadsTo => ({
  rows,
  practices: [],
});
describe("groupServicesByCompany", () => {
  it("keeps a company's rows in read order and puts no company last", () => {
    const first = { ...row, company: { id: 1, name: "A" } };
    const last = { ...first, state: "unclear" as const };
    expect(groupServicesByCompany([first, row, last])).toEqual([
      { company: first.company, rows: [first, last] },
      { company: null, rows: [row] },
    ]);
  });
  it("sorts named companies case-insensitively by name and then id", () => {
    const z = { ...row, company: { id: 3, name: "Zed" } };
    const a = { ...row, company: { id: 2, name: "alpha" } };
    const same = { ...row, company: { id: 1, name: "Alpha" } };
    expect(
      groupServicesByCompany([z, a, same]).map((group) => group.company),
    ).toEqual([same.company, a.company, z.company]);
  });
  it("sorts companies by name when ids run in reverse", () => {
    const alpha = { ...row, company: { id: 2, name: "Zz alpha" } };
    const beta = { ...row, company: { id: 1, name: "Zz beta" } };
    expect(
      groupServicesByCompany([beta, alpha]).map((group) => group.company),
    ).toEqual([alpha.company, beta.company]);
  });
  it("keeps two companies with one name as two groups, by id", () => {
    const second = { ...row, company: { id: 2, name: "Zz twin" } };
    const first = { ...row, company: { id: 1, name: "Zz twin" } };
    expect(groupServicesByCompany([second, first])).toEqual([
      { company: first.company, rows: [first] },
      { company: second.company, rows: [second] },
    ]);
  });
  it("groups rows without a company together", () => {
    const other = { ...row, state: "unclear" as const };
    expect(groupServicesByCompany([row, other])).toEqual([
      { company: null, rows: [row, other] },
    ]);
  });
});
describe("ServicesStillNeeded", () => {
  it("uses headings only for drawn rows", () => {
    render(
      <ServicesStillNeeded
        n={1}
        read={read([
          row,
          { ...row, state: "covered", company: { id: 1, name: "Zz company" } },
        ])}
      />,
    );
    expect(screen.queryByRole("heading", { name: "Zz company" })).toBeNull();
    expect(
      screen.queryByRole("heading", { name: "No company recorded" }),
    ).toBeNull();
  });
  it("omits frequency for a non-periodic row with a period", () => {
    render(
      <ServicesStillNeeded n={1} read={read([{ ...row, period: "year" }])} />,
    );
    expect(screen.queryByText(/Every /)).toBeNull();
  });
  it("renders company group headings at level 3", () => {
    render(
      <ServicesStillNeeded
        n={1}
        read={read([{ ...row, company: { id: 1, name: "Zz company" } }, row])}
      />,
    );
    expect(
      screen.getByRole("heading", { level: 3, name: "Zz company" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 3, name: "No company recorded" }),
    ).toBeInTheDocument();
  });
  it("draws no copper anywhere in the section but the shared focus ring", () => {
    const data = read([
      {
        ...row,
        has: [
          {
            practice_id: 3,
            type_name: "Zz existing",
            completed: false,
            company_id: null,
            created_at: "2026-11-12",
          },
        ],
      },
      {
        ...row,
        to: { key: "zz-check", label: "Zz check" },
        state: "unclear",
        company: { id: 4, name: "Zz company" },
      },
      {
        ...row,
        to: { key: "zz-recurring", label: "Zz recurring" },
        state: "periodic",
        one_per: "period",
        period: "year",
      },
    ]);
    data.practices.push({
      id: 9,
      type: { code: null, name: "Zz pending" },
      completed: false,
      company: null,
      unanswered: 1,
      suggested: 0,
    });
    const { container } = render(<ServicesStillNeeded n={1} read={data} />);
    for (const word of ["Not opened", "To check", "Recurring"])
      expect(screen.getByText(word)).toBeInTheDocument();
    expect(screen.getAllByRole("button").length).toBeGreaterThan(0);
    // Copper is a person on this page, never a status. The shared focus ring
    // is the one place it is allowed on a control.
    const elements = Array.from(container.querySelectorAll("*"));
    expect(elements.length).toBeGreaterThan(20);
    for (const element of elements)
      expect(
        (element.getAttribute("class") ?? "").replace(FOCUS, ""),
      ).not.toContain("copper");
  });
  it("gives every button a 44px height where there is no hover", () => {
    const data = read([
      {
        ...row,
        from: [
          { practice_id: 1, type_name: "Zz type", link_id: 2 },
          { practice_id: 5, type_name: "Zz other", link_id: 2 },
        ],
        has: [
          {
            practice_id: 3,
            type_name: "Zz existing",
            completed: false,
            company_id: null,
            created_at: "2026-11-12",
          },
        ],
      },
    ]);
    data.practices.push({
      id: 9,
      type: { code: null, name: "Zz pending" },
      completed: false,
      company: null,
      unanswered: 1,
      suggested: 0,
    });
    render(<ServicesStillNeeded n={1} read={data} />);
    // Already has, two Suggested by, and the practice with a question.
    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(4);
    for (const button of buttons) {
      const classes = button.className.split(/\s+/);
      for (const token of ["inline-flex", "min-h-11", "items-center"]) {
        expect(classes).toContain(`[@media(hover:none)]:${token}`);
        // The height is a finger's: with a pointer the sentence stays tight.
        expect(classes).not.toContain(token);
      }
      // Outside the touch variant, under any other variant or none, no class is one
      // of these heights or displays. A utility outside the two lists is not checked.
      const outside = classes
        .filter((c) => !c.startsWith("[@media(hover:none)]:"))
        .map((c) => c.slice(c.lastIndexOf(":") + 1));
      expect(
        outside.filter((c) =>
          /^(min-h-|h-|size-|py-|pt-|pb-|p-|leading-)|^(inline-flex|flex|inline-block|block|inline-grid|grid|table|contents)$/.test(
            c,
          ),
        ),
      ).toEqual([]);
      // The underline is what says the name can be pressed.
      expect(classes).toContain("underline");
      expect(classes.some((c) => c.endsWith("no-underline"))).toBe(false);
      // A label that wraps on a phone reads from the left, not centred.
      expect(classes).toContain("text-left");
    }
  });
  it("says the sentences of To check on no other row", () => {
    render(
      <ServicesStillNeeded
        n={1}
        read={read([
          { ...row, one_per: "person" },
          {
            ...row,
            to: { key: "zz-case", label: "Zz case" },
            one_per: "case",
          },
          {
            ...row,
            to: { key: "zz-recurring", label: "Zz recurring" },
            state: "periodic",
            one_per: "period",
            period: "year",
          },
        ])}
      />,
    );
    expect(
      screen.queryByText(
        "One per person: check whether someone else still needs it.",
      ),
    ).toBeNull();
    expect(
      screen.queryByText(
        "It exists for another company or with no company recorded: check whether it covers this one.",
      ),
    ).toBeNull();
  });
  it("separates the practices that suggest a row with a comma", () => {
    render(
      <ServicesStillNeeded
        n={1}
        read={read([
          {
            ...row,
            from: [
              row.from[0],
              { practice_id: 3, type_name: "Zz other", link_id: 2 },
            ],
          },
        ])}
      />,
    );
    expect(screen.getByText("Suggested by:").textContent).toBe(
      "Suggested by: Zz type #1, Zz other #3",
    );
  });
  it.each([
    [false, 1, "1 service is already covered by a practice of this client."],
    [false, 2, "2 services are already covered by practices of this client."],
    [true, 1, "1 more is already covered by a practice of this client."],
    [true, 2, "2 more are already covered by practices of this client."],
  ])(
    "uses the covered wording for drawn=%s and count=%s",
    (drawn, count, wording) => {
      const data = read([
        ...(drawn ? [row] : []),
        ...Array.from({ length: count }, (_, i) => ({
          ...row,
          state: "covered" as const,
          to: { key: `zz-covered-${i}`, label: "Zz covered" },
        })),
      ]);
      data.practices.push({
        id: 9,
        type: { code: null, name: "Zz pending" },
        completed: false,
        company: null,
        unanswered: 1,
        suggested: 0,
      });
      render(<ServicesStillNeeded n={1} read={data} />);
      expect(screen.getByText(wording, { exact: true })).toBeInTheDocument();
    },
  );
  it("shows reason and timing when practices share a link", () => {
    render(
      <ServicesStillNeeded
        n={1}
        read={read([
          {
            ...row,
            from: [
              row.from[0],
              { practice_id: 3, type_name: "Zz other", link_id: 2 },
            ],
          },
        ])}
      />,
    );
    expect(screen.getByText("Zz reason")).toBeInTheDocument();
    expect(screen.getByText("Earliest: Zz timing")).toBeInTheDocument();
    expect(
      screen.queryByText("Each practice below suggests it for its own reason."),
    ).toBeNull();
  });
  it("explains different links and retains both source buttons", () => {
    render(
      <ServicesStillNeeded
        n={1}
        read={read([
          {
            ...row,
            from: [
              row.from[0],
              { practice_id: 3, type_name: "Zz other", link_id: 4 },
            ],
          },
        ])}
      />,
    );
    expect(screen.queryByText("Zz reason")).toBeNull();
    expect(screen.queryByText("Earliest: Zz timing")).toBeNull();
    const explanation = screen.getAllByText(
      "Each practice below suggests it for its own reason.",
    );
    expect(explanation).toHaveLength(1);
    const sources = screen.getByText("Suggested by:");
    expect(explanation[0].nextElementSibling).toBe(sources);
    expect(
      within(sources).getByRole("button", { name: "Go to Zz type #1" }),
    ).toBeInTheDocument();
    expect(
      within(sources).getByRole("button", { name: "Go to Zz other #3" }),
    ).toBeInTheDocument();
  });
  it("counts every source: a third practice through another link hides the reason", () => {
    render(
      <ServicesStillNeeded
        n={1}
        read={read([
          {
            ...row,
            from: [
              row.from[0],
              { practice_id: 3, type_name: "Zz other", link_id: 2 },
              { practice_id: 5, type_name: "Zz third", link_id: 4 },
            ],
          },
        ])}
      />,
    );
    expect(screen.queryByText("Zz reason")).toBeNull();
    expect(screen.queryByText("Earliest: Zz timing")).toBeNull();
    expect(
      screen.getAllByText(
        "Each practice below suggests it for its own reason.",
      ),
    ).toHaveLength(1);
  });
  it.each([
    [2, true],
    [4, false],
  ])(
    "shows recurring frequency only when both practices share a link (%s)",
    (linkId, sameLink) => {
      render(
        <ServicesStillNeeded
          n={1}
          read={read([
            {
              ...row,
              state: "periodic",
              period: "year",
              from: [
                row.from[0],
                { practice_id: 3, type_name: "Zz other", link_id: linkId },
              ],
            },
          ])}
        />,
      );
      expect(screen.getByText("Recurring")).toBeInTheDocument();
      expect(screen.queryByText("Every year") !== null).toBe(sameLink);
    },
  );
  it("names and links both practices suggesting a row", () => {
    render(
      <ServicesStillNeeded
        n={1}
        read={read([
          {
            ...row,
            from: [
              { practice_id: 11, type_name: "Zz first", link_id: 12 },
              { practice_id: 21, type_name: "Zz second", link_id: 22 },
            ],
          },
        ])}
      />,
    );
    const sources = screen.getByText("Suggested by:");
    for (const [name, id] of [
      ["Zz first", 11],
      ["Zz second", 21],
    ] as const) {
      const button = within(sources).getByRole("button", {
        name: `Go to ${name} #${id}`,
      });
      expect(button).toHaveTextContent(`${name} #${id}`);
      fireEvent.click(button);
      expect(push).toHaveBeenCalledWith(`/process/${id}`);
    }
    expect(within(sources).getAllByRole("button")).toHaveLength(2);
  });
  it("lists only practices with unanswered questions", () => {
    const data = read([]);
    data.practices.push(
      {
        id: 11,
        type: { code: null, name: "Zz pending" },
        completed: false,
        company: null,
        unanswered: 1,
        suggested: 0,
      },
      {
        id: 21,
        type: { code: null, name: "Zz answered" },
        completed: false,
        company: null,
        unanswered: 0,
        suggested: 0,
      },
    );
    render(<ServicesStillNeeded n={1} read={data} />);
    const section = screen.getByRole("heading", {
      name: "Answers that could change this list",
    }).parentElement;
    if (!section) throw new Error("Answers section missing");
    expect(within(section).getAllByRole("button")).toHaveLength(1);
    expect(
      within(section).getByRole("button", {
        name: "Go to Zz pending #11: 1 question not answered",
      }),
    ).toBeInTheDocument();
    expect(within(section).queryByText(/Zz answered/)).toBeNull();
  });
  it("renders each company once with its rows together", () => {
    const first = {
      ...row,
      company: { id: 1, name: "A" },
      to: { key: "first", label: "First service" },
    };
    const last = {
      ...first,
      state: "unclear" as const,
      to: { key: "last", label: "Last service" },
    };
    render(<ServicesStillNeeded n={1} read={read([first, row, last])} />);
    const company = screen.getAllByRole("heading", { name: "A" });
    const none = screen.getAllByRole("heading", {
      name: "No company recorded",
    });
    expect(company).toHaveLength(1);
    expect(none).toHaveLength(1);
    expect(
      company[0].compareDocumentPosition(none[0]) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    const list = company[0].nextElementSibling;
    expect(list).not.toBeNull();
    if (!list) throw new Error("Company list missing");
    expect(
      within(list as HTMLElement)
        .getAllByRole("listitem")
        .map((item) => item.querySelector(".font-semibold")?.textContent),
    ).toEqual(["First service", "Last service"]);
  });
  it("shows a suggestion, timing and its source navigation", () => {
    render(<ServicesStillNeeded n={2} read={read()} />);
    for (const text of [
      "Zz service",
      "Not opened",
      "Zz reason",
      "Earliest: Zz timing",
      "Suggested by:",
    ])
      expect(screen.getByText(text)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Go to Zz type #1" }));
    expect(push).toHaveBeenCalledWith("/process/1");
    expect(
      screen.queryByRole("heading", { name: "No company recorded" }),
    ).toBeNull();
  });
  it("groups drawn companies, explains unclear rows and links the newest practice", () => {
    const other = {
      ...row,
      state: "unclear" as const,
      company: { id: 4, name: "Zz company" },
      has: [
        {
          practice_id: 5,
          type_name: null,
          completed: false,
          company_id: null,
          created_at: "2026-11-12",
        },
        {
          practice_id: 6,
          type_name: null,
          completed: false,
          company_id: null,
          created_at: "2026-11-01",
        },
      ],
    };
    render(<ServicesStillNeeded n={1} read={read([other, row])} />);
    expect(
      screen.getByRole("heading", { name: "Zz company" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "No company recorded" }),
    ).toBeInTheDocument();
    expect(screen.getByText("To check")).toBeInTheDocument();
    expect(
      screen.getByText(
        "One per person: check whether someone else still needs it.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/opened 12 Nov 2026/)).toHaveTextContent(
      "and 1 more",
    );
    fireEvent.click(screen.getByRole("button", { name: "Go to Practice #5" }));
    expect(push).toHaveBeenCalledWith("/process/5");
  });
  it("shows recurring frequency, empty history, and the other unclear explanation", () => {
    render(
      <ServicesStillNeeded
        n={1}
        read={read([
          { ...row, state: "periodic", period: "quarter" },
          {
            ...row,
            state: "unclear",
            one_per: "case",
            to: { key: "zz-other", label: "Zz other service" },
          },
        ])}
      />,
    );
    for (const text of [
      "Recurring",
      "Every quarter",
      "None opened yet.",
      "It exists for another company or with no company recorded: check whether it covers this one.",
    ])
      expect(screen.getByText(text)).toBeInTheDocument();
  });
  it("counts covered rows and links unanswered questions", () => {
    const data = read([
      { ...row, state: "covered", to: { key: "covered", label: "Zz covered" } },
    ]);
    data.practices.push({
      id: 9,
      type: { code: null, name: null },
      completed: false,
      company: null,
      unanswered: 2,
      suggested: 0,
    });
    render(<ServicesStillNeeded n={1} read={data} />);
    for (const text of [
      "1 service is already covered by a practice of this client.",
      "Answers that could change this list",
      "A service is suggested only once its questions are answered.",
    ])
      expect(screen.getByText(text)).toBeInTheDocument();
    expect(screen.queryByText("Zz covered")).toBeNull();
    fireEvent.click(
      screen.getByRole("button", {
        name: "Go to Practice #9: 2 questions not answered",
      }),
    );
    expect(push).toHaveBeenCalledWith("/process/9");
  });
  it.each([
    ["month", "Every month"],
    ["quarter", "Every quarter"],
    ["year", "Every year"],
  ] as const)("shows the %s recurring interval", (period, label) => {
    render(
      <ServicesStillNeeded
        n={1}
        read={read([{ ...row, state: "periodic", period }])}
      />,
    );
    expect(screen.getByText(label)).toBeInTheDocument();
  });
  it("uses plural covered and singular unanswered wording", () => {
    const data = read([
      row,
      { ...row, state: "covered" },
      { ...row, state: "covered" },
    ]);
    data.practices.push({
      id: 7,
      type: { code: null, name: "Zz type" },
      completed: false,
      company: null,
      unanswered: 1,
      suggested: 0,
    });
    render(<ServicesStillNeeded n={1} read={data} />);
    expect(
      screen.getByText(
        "2 more are already covered by practices of this client.",
      ),
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", {
        name: "Go to Zz type #7: 1 question not answered",
      }),
    );
    expect(push).toHaveBeenCalledWith("/process/7");
  });
  it("shows only for outstanding rows or unanswered questions", () => {
    const covered = read([{ ...row, state: "covered" }]);
    expect(servicesStillNeededShown(read())).toBe(true);
    expect(servicesStillNeededShown(covered)).toBe(false);
    const answered: ClientLeadsTo = {
      ...covered,
      practices: [
        {
          id: 8,
          type: { code: null, name: "Zz answered" },
          completed: true,
          company: null,
          unanswered: 0,
          suggested: 0,
        },
      ],
    };
    expect(servicesStillNeededShown(answered)).toBe(false);
    expect(
      render(<ServicesStillNeeded n={1} read={answered} />).container,
    ).toBeEmptyDOMElement();
    expect(servicesStillNeededShown(read([]))).toBe(false);
    expect(servicesStillNeededShown(null)).toBe(false);
    expect(servicesStillNeededShown(undefined)).toBe(false);
    covered.practices.push({
      id: 9,
      type: { code: null, name: null },
      completed: false,
      company: null,
      unanswered: 1,
      suggested: 0,
    });
    expect(servicesStillNeededShown(covered)).toBe(true);
    const { container } = render(<ServicesStillNeeded n={1} read={read([])} />);
    expect(container).toBeEmptyDOMElement();
  });
});
describe("covered periods of a period row", () => {
  const periodic = (
    over: Partial<ClientLeadsToRow> = {},
  ): ClientLeadsToRow => ({
    ...row,
    one_per: "period",
    period: "year",
    state: "periodic",
    ...over,
  });
  const covered = [
    { period_key: "FY2026", held_by: { practice_id: 12 } },
    { period_key: "FY2027", held_by: { hidden: true as const } },
  ];
  it("S1: draws Covered with a button for a visible holder and plain text for a hidden one", () => {
    push.mockClear();
    render(
      <ServicesStillNeeded
        n={1}
        read={read([periodic({ covered_periods: covered })])}
      />,
    );
    const line = screen.getByText(/^Covered:/);
    expect(line).toHaveTextContent(
      "Covered: FY2026 (#12), FY2027 (another practice)",
    );
    fireEvent.click(screen.getByRole("button", { name: "Go to FY2026 (#12)" }));
    expect(push).toHaveBeenCalledWith("/process/12");
    expect(within(line).getAllByRole("button")).toHaveLength(1);
    expect(screen.queryByText("None opened yet.")).toBeNull();
  });
  it("S2: an empty list draws what it drew, and other states never draw it", () => {
    const { unmount } = render(
      <ServicesStillNeeded n={1} read={read([periodic()])} />,
    );
    expect(screen.getByText("None opened yet.")).toBeTruthy();
    expect(screen.queryByText(/^Covered:/)).toBeNull();
    unmount();
    for (const state of ["missing", "unclear"] as const) {
      render(
        <ServicesStillNeeded
          n={1}
          read={read([periodic({ state, covered_periods: covered })])}
        />,
      );
      expect(screen.queryByText(/^Covered:/)).toBeNull();
      cleanup();
    }
  });
});
