import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { QUESTIONS } from "../_lib/tree";
import { QuestionScreen } from "./QuestionScreen";

function renderNationalities(currentAnswer?: string) {
  const onAnswer = vi.fn();
  const onSkip = vi.fn();
  render(
    <QuestionScreen
      language="en"
      question={QUESTIONS.nationalities}
      onAnswer={onAnswer}
      onSkip={onSkip}
      onBack={vi.fn()}
      canGoBack
      currentAnswer={currentAnswer}
    />,
  );
  return { onAnswer, onSkip };
}

describe("birth date in Bali", () => {
  it.each([
    ["2026-12-29T15:59:59.999Z", "2026-12-29"],
    ["2026-12-29T16:00:00.000Z", "2026-12-30"],
  ])("limits the date field to the engine day at %s", (iso, date) => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      vi.setSystemTime(new Date(iso));
      const { container } = render(
        <QuestionScreen
          language="en"
          question={QUESTIONS.birth_date}
          onAnswer={vi.fn()}
          onSkip={vi.fn()}
          onBack={vi.fn()}
          canGoBack
        />,
      );
      expect(container.querySelector('input[type="date"]')).toHaveAttribute(
        "max",
        date,
      );
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("QuestionScreen country picker", () => {
  it("shows why-we-ask content after the heading without a click", () => {
    render(
      <QuestionScreen
        language="en"
        question={QUESTIONS.in_indonesia}
        onAnswer={vi.fn()}
        onSkip={vi.fn()}
        onBack={vi.fn()}
        canGoBack
      />,
    );

    const heading = screen.getByRole("heading", {
      name: "Are you in Indonesia right now?",
    });
    const why = screen.getByText(
      "Where you are now decides which questions come next and which options can apply to you.",
    );

    expect(
      heading.compareDocumentPosition(why) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: /why we ask this question/i }),
    ).not.toBeInTheDocument();
  });

  it("uses localized country names, supports keyboard add/remove, and persists sorted alpha-2 codes", async () => {
    const user = userEvent.setup();
    const { onAnswer } = renderNationalities();
    const picker = screen.getByLabelText("Passport countries");

    await user.selectOptions(picker, "IT");
    await user.tab();
    const add = screen.getByRole("button", { name: "Add country" });
    expect(add).toHaveFocus();
    await user.keyboard("{Enter}");

    const selected = screen.getByRole("list", { name: "Selected countries" });
    expect(within(selected).getByText(/Italy \(IT\)/)).toBeInTheDocument();
    const removeItaly = screen.getByRole("button", { name: "Remove Italy" });
    removeItaly.focus();
    await user.keyboard("{Enter}");
    expect(
      screen.queryByRole("list", { name: "Selected countries" }),
    ).not.toBeInTheDocument();

    await user.selectOptions(picker, "IT");
    await user.click(add);
    await user.selectOptions(picker, "ID");
    await user.click(add);
    await user.click(screen.getByRole("button", { name: "Continue" }));

    expect(onAnswer).toHaveBeenCalledWith("ID,IT");
  });

  it("maps Other / not listed to unsure instead of inventing a country code", async () => {
    const user = userEvent.setup();
    const { onAnswer, onSkip } = renderNationalities("ID");

    await user.selectOptions(
      screen.getByLabelText("Passport countries"),
      "not-listed",
    );

    expect(onSkip).toHaveBeenCalledTimes(1);
    expect(onAnswer).not.toHaveBeenCalled();
  });

  it("accepts four passport countries and blocks a fifth before the wire boundary", async () => {
    const user = userEvent.setup();
    const { onAnswer } = renderNationalities();
    const picker = screen.getByLabelText("Passport countries");
    const add = screen.getByRole("button", { name: "Add country" });

    for (const code of ["AU", "FR", "ID", "IT"]) {
      await user.selectOptions(picker, code);
      await user.click(add);
    }

    expect(add).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent(
      "You can add up to 4 passport countries",
    );
    await user.selectOptions(picker, "US");
    expect(add).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(onAnswer).toHaveBeenCalledWith("AU,FR,ID,IT");
  });

  it("restores valid selected countries as removable chips", () => {
    renderNationalities("ID,IT");
    expect(
      screen.getByRole("button", { name: "Remove Indonesia" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Remove Italy" }),
    ).toBeInTheDocument();
  });

  it("filters the country <select> by name/code via the predictive search input, without blocking a normal selection (R3 D-V5)", async () => {
    const user = userEvent.setup();
    const { onAnswer } = renderNationalities();
    const picker = screen.getByLabelText("Passport countries");
    const search = screen.getByLabelText("Search countries");

    const unfilteredCount = within(picker).getAllByRole("option").length;

    await user.type(search, "Ital");
    const filtered = within(picker).getAllByRole(
      "option",
    ) as HTMLOptionElement[];
    expect(filtered.length).toBeLessThan(unfilteredCount);
    expect(
      filtered.some((option) => option.textContent?.includes("Italy (IT)")),
    ).toBe(true);
    // The "not listed" escape hatch must survive every filter — a typo
    // should never trap the applicant with zero usable options.
    expect(filtered.some((option) => option.value === "not-listed")).toBe(true);

    await user.selectOptions(picker, "IT");
    await user.click(screen.getByRole("button", { name: "Add country" }));
    await user.click(screen.getByRole("button", { name: "Continue" }));

    expect(onAnswer).toHaveBeenCalledWith("IT");
  });

  it("clears the search filter when the question changes, so a stale query never hides options on the next country field", () => {
    const { rerender } = render(
      <QuestionScreen
        language="en"
        question={QUESTIONS.nationalities}
        onAnswer={vi.fn()}
        onSkip={vi.fn()}
        onBack={vi.fn()}
        canGoBack
      />,
    );
    const search = screen.getByLabelText(
      "Search countries",
    ) as HTMLInputElement;
    fireEvent.change(search, { target: { value: "Ital" } });
    expect(search.value).toBe("Ital");

    rerender(
      <QuestionScreen
        language="en"
        question={QUESTIONS.family_sponsor_nationalities}
        onAnswer={vi.fn()}
        onSkip={vi.fn()}
        onBack={vi.fn()}
        canGoBack
      />,
    );
    expect(
      (screen.getByLabelText("Search countries") as HTMLInputElement).value,
    ).toBe("");
  });
});

describe("QuestionScreen whole-rupiah number question", () => {
  function submit(raw: string) {
    const onAnswer = vi.fn();
    const { container, unmount } = render(
      <QuestionScreen
        language="en"
        question={QUESTIONS.investment_own_shareholding_idr}
        onAnswer={onAnswer}
        onSkip={vi.fn()}
        onBack={vi.fn()}
        canGoBack
      />,
    );
    const input = container.querySelector("input[type=number]")!;
    fireEvent.change(input, { target: { value: raw } });
    fireEvent.submit(container.querySelector("form")!);
    unmount();
    return onAnswer;
  }

  it.each(["9999999999.9999999", "1e10", "10000000000.0", "-5", ""])(
    "never answers with %j",
    (raw) => {
      expect(submit(raw)).not.toHaveBeenCalled();
    },
  );

  it("answers a plain whole-rupiah figure", () => {
    expect(submit("10000000000")).toHaveBeenCalledWith("10000000000");
  });
});
