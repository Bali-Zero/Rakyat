import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  CrmApi,
  type ClientUploadsToCheck,
  type ReuseProposalsToConfirm,
} from "@/lib/api/crm/crm.api";
import type { ApiClientBase } from "@/lib/api/client";
import { ClientUploadAlerts } from "./ClientUploadAlerts";

const state = vi.hoisted(() => ({
  data: undefined as ClientUploadsToCheck | undefined,
  isError: false,
  isFetching: false,
  refetch: vi.fn(),
}));
vi.mock("@/hooks/useClientUploadsToCheck", () => ({
  useClientUploadsToCheck: () => state,
}));
const proposalsState = vi.hoisted(() => ({
  data: undefined as ReuseProposalsToConfirm | undefined,
  isError: false,
  isFetching: false,
  refetch: vi.fn(),
}));
vi.mock("@/hooks/useReuseProposalsToConfirm", () => ({
  useReuseProposalsToConfirm: () => proposalsState,
}));
const proposalsAnswer: ReuseProposalsToConfirm = {
  total_proposals: 3,
  practices: [
    {
      practice_id: 21,
      client_id: 7,
      client_name: "Zz Gamma",
      service: "Zz Receiving",
      proposals: [
        {
          slot_id: 5,
          document_type: "zz_passport",
          label: "Zz Passport",
          from_practice_id: 20,
          source: "case",
          from_service: "Zz Source",
        },
        {
          slot_id: 6,
          document_type: "zz_photo",
          label: "Zz Photo",
          from_practice_id: 20,
          source: "case",
          from_service: null,
        },
        {
          slot_id: 7,
          document_type: "zz_form",
          label: "Zz Form",
          from_practice_id: 20,
          source: "case",
          from_service: null,
        },
      ],
    },
  ],
};
const answer: ClientUploadsToCheck = {
  total_slots: 3,
  practices: [
    {
      practice_id: 12,
      client_id: 34,
      client_name: "Zz Alpha",
      service: "Zz Visit",
      slots: [
        { slot_id: 1, label: "Zz Passport", uploaded_at: null },
        { slot_id: 2, label: "Zz Photo", uploaded_at: null },
        { slot_id: 3, label: "Zz Form", uploaded_at: null },
      ],
      latest_uploaded_at: "2026-12-04T11:30:00Z",
    },
    {
      practice_id: 13,
      client_id: 35,
      client_name: "Zz Beta",
      service: null,
      slots: [],
      latest_uploaded_at: null,
    },
  ],
};
beforeEach(() => {
  state.data = undefined;
  state.isError = false;
  state.isFetching = false;
  state.refetch.mockReset();
  proposalsState.data = undefined;
  proposalsState.isError = false;
  proposalsState.isFetching = false;
  proposalsState.refetch.mockReset();
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-04T12:00:00Z"));
});
afterEach(() => vi.useRealTimers());
describe("client upload alerts", () => {
  it("hides before an answer and for zero", () => {
    const { container, rerender } = render(<ClientUploadAlerts />);
    expect(container).toBeEmptyDOMElement();
    state.data = { practices: [], total_slots: 0 };
    rerender(<ClientUploadAlerts />);
    expect(container).toBeEmptyDOMElement();
  });
  it("shows counts and singular accessible name", () => {
    state.data = answer;
    const { rerender } = render(<ClientUploadAlerts />);
    expect(
      screen.getByRole("button", { name: "3 client papers to check" }),
    ).toHaveTextContent("3 to check");
    state.data = { ...answer, total_slots: 1 };
    rerender(<ClientUploadAlerts />);
    expect(
      screen.getByRole("button", { name: "1 client paper to check" }),
    ).toHaveTextContent("1 to check");
  });
  it("draws the warm pulsing pill only when there is something to check", () => {
    state.data = answer;
    const { rerender } = render(<ClientUploadAlerts />);
    const warm = screen.getByRole("button", {
      name: "3 client papers to check",
    });
    expect(warm).toHaveClass(
      "border-[var(--bz-copper-text)]",
      "bg-[var(--bz-accent-warm)]",
      "text-[var(--bz-on-warm)]",
    );
    expect(warm.querySelector("svg")).toHaveClass(
      "motion-safe:animate-pulse",
      "motion-reduce:animate-none",
    );
    state.data = undefined;
    state.isError = true;
    rerender(<ClientUploadAlerts />);
    const neutral = screen.getByRole("button", {
      name: "Client uploads unavailable",
    });
    expect(neutral).not.toHaveClass("bg-[var(--bz-accent-warm)]");
    expect(neutral).toHaveClass(
      "border-[var(--bz-border)]",
      "text-[var(--tx-secondary)]",
    );
    expect(neutral).not.toHaveClass(
      "border-[var(--bz-copper-text)]",
      "text-[var(--bz-on-warm)]",
    );
    expect(neutral.querySelector("svg")).not.toHaveClass(
      "motion-safe:animate-pulse",
    );
  });
  it("opens practice links with details and no overflow for equal counts", () => {
    state.data = answer;
    render(<ClientUploadAlerts />);
    fireEvent.click(
      screen.getByRole("button", { name: "3 client papers to check" }),
    );
    expect(
      screen.getByRole("heading", { name: "Papers from clients" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "A paper leaves this list once you verify or reject it.",
      ),
    ).toBeInTheDocument();
    expect(document.getElementById("client-uploads-to-check")).toHaveClass(
      "fixed",
      "inset-x-3",
      "sm:absolute",
      "sm:inset-x-auto",
    );
    const first = screen.getByRole("link", { name: /Zz Alpha/ });
    expect(first).toHaveAttribute("href", "/process/12");
    expect(first).toHaveTextContent("Zz Visit · Zz Passport, Zz Photo +1 more");
    expect(first).toHaveTextContent("30 min ago →");
    const second = screen.getByRole("link", { name: /Zz Beta/ });
    expect(second).toHaveAttribute("href", "/process/13");
    expect(second).not.toHaveTextContent("·");
    expect(second).toHaveTextContent("Zz Beta");
    expect(second).toHaveTextContent("→");
    expect(second).not.toHaveTextContent("ago");
    expect(second.textContent).toBe("Zz Beta→");
    expect(
      screen.queryByText("Showing the 10 practices with the newest papers."),
    ).not.toBeInTheDocument();
  });
  it.each([
    ["2026-12-04T11:59:30Z", "just now"],
    ["2026-12-04T10:00:00Z", "2 h ago"],
    ["2026-12-02T12:00:00Z", "2 d ago"],
    ["2026-12-03T12:00:01Z", "23 h ago"],
    ["2026-12-03T12:00:00Z", "1 d ago"],
    ["2026-12-02T13:00:00Z", "1 d ago"],
    ["2026-12-04T11:30:00+00:00", "30 min ago"],
    ["2026-12-04T11:59:01Z", "just now"],
    ["2026-12-04T11:59:00Z", "1 min ago"],
    ["2026-12-04T11:00:01Z", "59 min ago"],
    ["2026-12-04T11:00:00Z", "1 h ago"],
  ])("formats relative time %s", (date, expected) => {
    state.data = {
      ...answer,
      practices: [{ ...answer.practices[0], latest_uploaded_at: date }],
    };
    render(<ClientUploadAlerts />);
    fireEvent.click(
      screen.getByRole("button", { name: "3 client papers to check" }),
    );
    expect(screen.getByRole("link")).toHaveTextContent(expected);
  });
  it("shows overflow", () => {
    state.data = { ...answer, total_slots: 4 };
    render(<ClientUploadAlerts />);
    fireEvent.click(
      screen.getByRole("button", { name: "4 client papers to check" }),
    );
    expect(
      screen.getByText("Showing the 10 practices with the newest papers."),
    ).toBeInTheDocument();
  });
  it("shows a neutral error and retries", () => {
    state.isError = true;
    const { rerender } = render(<ClientUploadAlerts />);
    const trigger = screen.getByRole("button", {
      name: "Client uploads unavailable",
    });
    expect(trigger).toHaveTextContent("Uploads unavailable");
    expect(trigger.className).not.toContain("--bz-accent-warm");
    fireEvent.click(trigger);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Cannot check client uploads.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(state.refetch).toHaveBeenCalledOnce();
    state.isFetching = true;
    rerender(<ClientUploadAlerts />);
    expect(screen.getByRole("button", { name: "Retry" })).toBeDisabled();
  });
  it("keeps a warm count on failed refresh", () => {
    state.data = answer;
    state.isError = true;
    render(<ClientUploadAlerts />);
    const trigger = screen.getByRole("button", {
      name: "3 client papers to check",
    });
    expect(trigger.className).toContain("--bz-accent-warm");
    fireEvent.click(trigger);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Uploads may be out of date.",
    );
  });
  it("rides the count on the icon below xl and shows the words from xl", () => {
    state.data = { ...answer, total_slots: 120 };
    render(<ClientUploadAlerts />);
    const trigger = screen.getByRole("button", {
      name: "120 client papers to check",
    });
    expect(trigger).toHaveClass("relative", "px-1.5", "xl:px-3");
    expect(trigger.parentElement).toHaveClass("relative", "shrink-0");
    expect(trigger.parentElement).not.toHaveClass("hidden");
    const badge = trigger.querySelector('span.absolute[aria-hidden="true"]');
    expect(badge).toHaveTextContent(/^99\+$/);
    expect(badge).toHaveClass("absolute", "xl:hidden");
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent(/^120 to check$/);
    expect(status.className).toBe("sr-only");
    expect(status.className).not.toContain("not-sr-only");
    const words = within(trigger)
      .getAllByText(/^120 to check$/)
      .filter((node) => node !== status);
    expect(words).toHaveLength(1);
    expect(words[0]).toHaveAttribute("aria-hidden", "true");
    expect(words[0].className).toBe("hidden xl:inline");
    expect(screen.getByText("client papers")).toHaveClass(
      "hidden",
      "2xl:inline",
    );
  });
  it.each([
    [1, "1"],
    [99, "99"],
    [100, "99+"],
  ])("puts %i on the badge as %s", (total, badge) => {
    state.data = { ...answer, total_slots: total };
    render(<ClientUploadAlerts />);
    const trigger = screen.getByRole("button", { name: /to check$/ });
    expect(
      trigger.querySelector('span.absolute[aria-hidden="true"]'),
    ).toHaveTextContent(new RegExp(`^${badge.replace("+", "\\+")}$`));
    expect(screen.getByRole("status")).toHaveAttribute("aria-live", "polite");
  });
  it("shows nothing below xl when the read failed", () => {
    state.isError = true;
    render(<ClientUploadAlerts />);
    const trigger = screen.getByRole("button", {
      name: "Client uploads unavailable",
    });
    expect(trigger.parentElement).toHaveClass("hidden", "xl:block");
    expect(trigger.querySelector("span.absolute")).toBeNull();
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent(/^Uploads unavailable$/);
    expect(status.className).toBe("sr-only");
    const words = within(trigger)
      .getAllByText(/^Uploads unavailable$/)
      .filter((node) => node !== status);
    expect(words).toHaveLength(1);
    expect(words[0]).toHaveAttribute("aria-hidden", "true");
    expect(words[0].className).toBe("hidden xl:inline");
    expect(screen.queryByText("client papers")).toBeNull();
  });
  it("never undoes sr-only with a utility, which the app's !important rule would beat", () => {
    const css = readFileSync(join(__dirname, "../../app/globals.css"), "utf8");
    const rule = css.slice(css.indexOf(".sr-only {"));
    expect(rule.slice(0, rule.indexOf("}"))).toMatch(
      /position:\s*absolute\s*!important/,
    );
    const source = readFileSync(
      join(__dirname, "ClientUploadAlerts.tsx"),
      "utf8",
    );
    expect(source).not.toMatch(/not-sr-only/);
  });
  it("cannot check when the earlier answer had no paper", () => {
    state.data = { practices: [], total_slots: 0 };
    state.isError = true;
    render(<ClientUploadAlerts />);
    fireEvent.click(
      screen.getByRole("button", { name: "Client uploads unavailable" }),
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Cannot check client uploads.",
    );
  });
  it("draws no time for an unparsable one", () => {
    state.data = {
      ...answer,
      practices: [{ ...answer.practices[0], latest_uploaded_at: "Zz never" }],
    };
    render(<ClientUploadAlerts />);
    fireEvent.click(
      screen.getByRole("button", { name: "3 client papers to check" }),
    );
    const link = screen.getByRole("link", { name: /Zz Alpha/ });
    expect(link).not.toHaveTextContent("ago");
    expect(link).not.toHaveTextContent("NaN");
    expect(link).not.toHaveTextContent("null");
    expect(link).not.toHaveTextContent("just now");
  });
  it("closes when the pill is clicked again", () => {
    state.data = answer;
    render(<ClientUploadAlerts />);
    const trigger = screen.getByRole("button", {
      name: "3 client papers to check",
    });
    expect(trigger).not.toHaveAttribute("aria-controls");
    fireEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(trigger).toHaveAttribute("aria-controls", "client-uploads-to-check");
    fireEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).not.toHaveAttribute("aria-controls");
    expect(screen.queryByRole("heading")).toBeNull();
  });
  it("closes on Escape, outside click and link click", () => {
    state.data = answer;
    render(
      <>
        <ClientUploadAlerts />
        <button>Zz Outside</button>
      </>,
    );
    const trigger = screen.getByRole("button", {
      name: "3 client papers to check",
    });
    fireEvent.click(trigger);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(trigger).toHaveFocus();
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(trigger);
    fireEvent.mouseDown(screen.getByRole("button", { name: "Zz Outside" }));
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("link", { name: /Zz Alpha/ }));
    expect(trigger).toHaveAttribute("aria-expanded", "false");
  });
  it("shows proposals alone with singular and plural names", () => {
    state.data = { practices: [], total_slots: 0 };
    proposalsState.data = { ...proposalsAnswer, total_proposals: 1 };
    const { rerender } = render(<ClientUploadAlerts />);
    const trigger = screen.getByRole("button", {
      name: "1 paper proposed by Kita to check",
    });
    expect(trigger).toHaveClass("bg-[var(--bz-accent-warm)]");
    expect(within(trigger).getAllByText("1 to check")).toHaveLength(2);
    expect(screen.getByText("papers")).toHaveClass("hidden", "2xl:inline");
    fireEvent.click(trigger);
    expect(
      screen.queryByRole("heading", { name: "Papers from clients" }),
    ).toBeNull();
    proposalsState.data = { ...proposalsAnswer, total_proposals: 2 };
    rerender(<ClientUploadAlerts />);
    expect(
      screen.getByRole("button", {
        name: "2 papers proposed by Kita to check",
      }),
    ).toBeInTheDocument();
  });
  it("sums counts and separates links into ordered sections", () => {
    state.data = answer;
    proposalsState.data = { ...proposalsAnswer, total_proposals: 2 };
    render(<ClientUploadAlerts />);
    const trigger = screen.getByRole("button", {
      name: "3 client papers and 2 papers proposed by Kita to check",
    });
    expect(within(trigger).getAllByText("5 to check")).toHaveLength(2);
    expect(screen.getByRole("status")).toHaveTextContent(/^5 to check$/);
    expect(
      trigger.querySelector('span.absolute[aria-hidden="true"]'),
    ).toHaveTextContent(/^5$/);
    fireEvent.click(trigger);
    const sections = screen.getAllByRole("region");
    expect(sections).toHaveLength(2);
    expect(sections[0]).toHaveAccessibleName("Papers from clients");
    expect(sections[1]).toHaveAccessibleName("Proposed by Kita");
    expect(sections[1]).toHaveTextContent(
      "Papers proposed from another practice of the case or from intake. Use or decline each one on its practice.",
    );
    expect(
      within(sections[0]).getByRole("link", { name: /Zz Alpha/ }),
    ).toBeInTheDocument();
    expect(
      within(sections[1]).getByRole("link", { name: /Zz Gamma/ }),
    ).toBeInTheDocument();
  });
  it("links to the receiving practice and shows proposal details without a time", () => {
    proposalsState.data = proposalsAnswer;
    const { rerender } = render(<ClientUploadAlerts />);
    const trigger = screen.getByRole("button", {
      name: /proposed by Kita to check/,
    });
    fireEvent.click(trigger);
    let link = screen.getByRole("link", { name: /Zz Gamma/ });
    expect(link).toHaveAttribute("href", "/process/21");
    expect(link).not.toHaveAttribute("href", "/process/20");
    expect(link).toHaveTextContent(
      "Zz Receiving · Zz Passport, Zz Photo +1 more",
    );
    expect(link.querySelector("span.shrink-0")?.textContent).toBe("→");
    proposalsState.data = {
      ...proposalsAnswer,
      practices: [{ ...proposalsAnswer.practices[0], service: null }],
    };
    rerender(<ClientUploadAlerts />);
    link = screen.getByRole("link", { name: /Zz Gamma/ });
    expect(link).not.toHaveTextContent("·");
    fireEvent.click(link);
    expect(trigger).toHaveAttribute("aria-expanded", "false");
  });
  it("shows overflow only when proposals are omitted", () => {
    proposalsState.data = proposalsAnswer;
    const { rerender } = render(<ClientUploadAlerts />);
    fireEvent.click(
      screen.getByRole("button", { name: /proposed by Kita to check/ }),
    );
    expect(
      screen.queryByText("Showing the 10 newest practices with proposals."),
    ).toBeNull();
    proposalsState.data = { ...proposalsAnswer, total_proposals: 4 };
    rerender(<ClientUploadAlerts />);
    expect(
      screen.getByText("Showing the 10 newest practices with proposals."),
    ).toBeInTheDocument();
  });
  it("retries only failed proposals and distinguishes stale data", () => {
    state.data = answer;
    proposalsState.isError = true;
    const { rerender } = render(<ClientUploadAlerts />);
    fireEvent.click(
      screen.getByRole("button", { name: "3 client papers to check" }),
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Cannot check Kita's proposals.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(proposalsState.refetch).toHaveBeenCalledOnce();
    expect(state.refetch).not.toHaveBeenCalled();
    proposalsState.data = proposalsAnswer;
    proposalsState.isFetching = true;
    rerender(<ClientUploadAlerts />);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Proposals may be out of date.",
    );
    expect(screen.getByRole("button", { name: "Retry" })).toBeDisabled();
  });
  it("retries only uploads when proposals are counted", () => {
    state.isError = true;
    proposalsState.data = proposalsAnswer;
    render(<ClientUploadAlerts />);
    fireEvent.click(
      screen.getByRole("button", {
        name: "3 papers proposed by Kita to check",
      }),
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Cannot check client uploads.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(state.refetch).toHaveBeenCalledOnce();
    expect(proposalsState.refetch).not.toHaveBeenCalled();
  });
  it.each([
    [false, "Proposals unavailable", "Kita proposals unavailable"],
    [true, "Papers unavailable", "Papers to check unavailable"],
  ])(
    "shows a neutral failure when uploads failure is %s",
    (uploadsFailed, text, name) => {
      state.isError = uploadsFailed;
      proposalsState.isError = true;
      render(<ClientUploadAlerts />);
      const trigger = screen.getByRole("button", { name });
      expect(trigger.parentElement).toHaveClass("hidden", "xl:block");
      expect(trigger.querySelector("span.absolute")).toBeNull();
      const status = screen.getByRole("status");
      expect(status).toHaveTextContent(text);
      expect(status).toHaveClass("sr-only");
      const visible = within(trigger)
        .getAllByText(text)
        .filter((node) => node !== status);
      expect(visible).toHaveLength(1);
      expect(visible[0]).toHaveAttribute("aria-hidden", "true");
      expect(visible[0]).toHaveClass("hidden", "xl:inline");
    },
  );
  it.each([
    [99, "99+"],
    [98, "99"],
  ])("caps the combined badge for %i uploads", (uploads, badge) => {
    state.data = { ...answer, total_slots: uploads };
    proposalsState.data = { ...proposalsAnswer, total_proposals: 1 };
    render(<ClientUploadAlerts />);
    const trigger = screen.getByRole("button", { name: /to check$/ });
    expect(
      trigger.querySelector('span.absolute[aria-hidden="true"]')?.textContent,
    ).toBe(badge);
  });
  it("draws no proposals section for an empty proposals answer beside counted uploads", () => {
    state.data = answer;
    proposalsState.data = { practices: [], total_proposals: 0 };
    render(<ClientUploadAlerts />);
    const trigger = screen.getByRole("button", {
      name: "3 client papers to check",
    });
    expect(screen.getByText("client papers")).toHaveClass(
      "hidden",
      "2xl:inline",
    );
    fireEvent.click(trigger);
    const sections = screen.getAllByRole("region");
    expect(sections).toHaveLength(1);
    expect(sections[0]).toHaveAccessibleName("Papers from clients");
    expect(screen.queryByText("Proposed by Kita")).toBeNull();
  });
  it.each([
    ["uploads", "3 papers proposed by Kita to check"],
    ["proposals", "3 client papers to check"],
  ])(
    "keeps the %s Retry enabled while only the other read fetches",
    (failed, name) => {
      const uploadsFailed = failed === "uploads";
      state.isError = uploadsFailed;
      state.isFetching = !uploadsFailed;
      state.data = uploadsFailed ? undefined : answer;
      proposalsState.isError = !uploadsFailed;
      proposalsState.isFetching = uploadsFailed;
      proposalsState.data = uploadsFailed ? proposalsAnswer : undefined;
      render(<ClientUploadAlerts />);
      fireEvent.click(screen.getByRole("button", { name }));
      expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
    },
  );
  it("names in both overflow lines the number of practices the api asks for by default", async () => {
    const request = vi.fn().mockResolvedValue({});
    const crm = new CrmApi({ request } as Pick<
      ApiClientBase,
      "request"
    > as ApiClientBase);
    await crm.getClientUploadsToCheck();
    await crm.getReuseProposalsToConfirm();
    const [uploadsLimit, proposalsLimit] = request.mock.calls.map((call) =>
      new URL(String(call[0]), "https://zz.example.test").searchParams.get(
        "limit",
      ),
    );
    state.data = { ...answer, total_slots: 4 };
    proposalsState.data = { ...proposalsAnswer, total_proposals: 4 };
    render(<ClientUploadAlerts />);
    fireEvent.click(screen.getByRole("button", { name: /to check$/ }));
    expect(
      screen.getByText(
        `Showing the ${uploadsLimit} practices with the newest papers.`,
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        `Showing the ${proposalsLimit} newest practices with proposals.`,
      ),
    ).toBeInTheDocument();
  });
  it.each([null, ""])(
    "draws no leading separator in either section for the service %j",
    (service) => {
      state.data = {
        ...answer,
        practices: [{ ...answer.practices[0], service }],
      };
      proposalsState.data = {
        ...proposalsAnswer,
        practices: [{ ...proposalsAnswer.practices[0], service }],
      };
      render(<ClientUploadAlerts />);
      fireEvent.click(screen.getByRole("button", { name: /to check$/ }));
      expect(screen.getByRole("link", { name: /Zz Alpha/ }).textContent).toBe(
        "Zz AlphaZz Passport, Zz Photo +1 more30 min ago →",
      );
      expect(screen.getByRole("link", { name: /Zz Gamma/ }).textContent).toBe(
        "Zz GammaZz Passport, Zz Photo +1 more→",
      );
    },
  );
});
