import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Profiler } from "react";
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
    const input = container.querySelector("input[inputmode=numeric]")!;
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

describe.each(["en", "id"] as const)(
  "whole number corrections in %s",
  (language) => {
    function renderNumber(
      question = QUESTIONS.stay_days,
      currentAnswer?: string,
    ) {
      const onAnswer = vi.fn();
      const ui = render(
        <QuestionScreen
          language={language}
          question={question}
          onAnswer={onAnswer}
          onSkip={vi.fn()}
          onBack={vi.fn()}
          canGoBack
          currentAnswer={currentAnswer}
        />,
      );
      const input = ui.container.querySelector<HTMLInputElement>(
        ".oracle-number-input input",
      )!;
      const submit = () =>
        fireEvent.click(ui.container.querySelector('button[type="submit"]')!);
      const type = (raw: string) =>
        fireEvent.change(input, { target: { value: raw } });
      return { input, onAnswer, submit, type };
    }

    it.each([
      "60.5",
      "21.0",
      "1e2",
      "-5",
      "1 5",
      "€25",
      "",
      "60,5",
      "1\u00a05",
      "15일",
      "٤٥",
      "0",
      "36501",
    ])(
      "retains %j and focuses the explanation without saving a different value",
      (raw) => {
        const { onAnswer, input, submit, type } = renderNumber();
        type(raw);
        submit();
        expect(onAnswer).not.toHaveBeenCalled();
        expect(input).toHaveValue(raw);
        expect(input).toHaveFocus();
        expect(input).toHaveAttribute("aria-invalid", "true");
        const alert = screen.getByRole("alert");
        expect(input).toHaveAccessibleDescription(alert.textContent!);
        expect(alert).toHaveTextContent(
          language === "en" ? /enter/i : /masukkan/i,
        );
        if (/^\d+$/.test(raw)) expect(alert).toHaveTextContent(/1.*36500/);
        type("45");
        expect(screen.queryByRole("alert")).toBeNull();
        expect(input).not.toHaveAttribute("aria-invalid", "true");
        submit();
        expect(onAnswer).toHaveBeenCalledTimes(1);
        expect(onAnswer).toHaveBeenCalledWith("45");
      },
    );

    it("renders the previous duration before any user interaction", () => {
      const commits: string[] = [];
      render(
        <Profiler
          id="duration"
          onRender={() => {
            const field = document.querySelector<HTMLInputElement>(
              ".oracle-number-input input",
            );
            if (field) commits.push(field.value);
          }}
        >
          <QuestionScreen
            language={language}
            question={QUESTIONS.stay_days}
            onAnswer={vi.fn()}
            onSkip={vi.fn()}
            onBack={vi.fn()}
            canGoBack
            currentAnswer="21"
          />
        </Profiler>,
      );
      expect(commits[0]).toBe("21");
    });

    it.each(["paste", "drop"])(
      "refuses a multiline %s even over a valid existing answer",
      (method) => {
        const { input, submit, onAnswer, type } = renderNumber(
          QUESTIONS.stay_days,
          "21",
        );
        const source = { getData: () => "6\r\n5" };
        if (method === "paste")
          fireEvent.paste(input, { clipboardData: source });
        else fireEvent.drop(input, { dataTransfer: source });
        submit();
        expect(onAnswer).not.toHaveBeenCalled();
        expect(screen.getByRole("alert")).toBeVisible();
        expect(input).toHaveFocus();
        type("30");
        submit();
        expect(onAnswer).toHaveBeenCalledWith("30");
      },
    );

    for (const question of Object.values(QUESTIONS).filter(
      (q) => q.numberInput,
    )) {
      it("uses the original bounds for " + question.id, () => {
        const { input, type, submit, onAnswer } = renderNumber(question);
        expect(input).toHaveAttribute("type", "text");
        expect(input).toHaveAttribute("inputmode", "numeric");
        expect(input).toHaveAccessibleName();
        expect(input).toHaveAttribute("autocomplete", "off");
        expect(input).not.toHaveAttribute("maxlength");
        const { min, max } = question.numberInput!;
        type(String(max + 1));
        submit();
        expect(screen.getByRole("alert")).toHaveTextContent(String(max));
        expect(onAnswer).not.toHaveBeenCalled();
        type(String(max));
        submit();
        type(String(min));
        submit();
        expect(onAnswer.mock.calls).toEqual([[String(max)], [String(min)]]);
      });
    }
  },
);
