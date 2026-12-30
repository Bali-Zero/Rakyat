import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Profiler, useLayoutEffect } from "react";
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
      const renderAt = (lang: typeof language) => (
        <QuestionScreen
          language={lang}
          question={question}
          onAnswer={onAnswer}
          onSkip={vi.fn()}
          onBack={vi.fn()}
          canGoBack
          currentAnswer={currentAnswer}
        />
      );

      const ui = render(renderAt(language));
      const translate = () =>
        ui.rerender(renderAt(language === "en" ? "id" : "en"));
      const input = ui.container.querySelector<HTMLInputElement>(
        ".oracle-number-input input",
      )!;
      const submit = () =>
        fireEvent.click(ui.container.querySelector('button[type="submit"]')!);
      const type = (raw: string) =>
        fireEvent.change(input, { target: { value: raw } });
      return { input, onAnswer, submit, type, translate };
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

    function withInsertion(
      input: HTMLInputElement,
      run: () => void,
      behavior = "success",
    ) {
      const doc = input.ownerDocument;
      const saved = Object.getOwnPropertyDescriptor(doc, "execCommand");
      const command = vi.fn(
        (action: string, _prompt: boolean, value: string) => {
          if (behavior === "throws") throw new Error("Not supported");
          if (behavior === "denied") return false;
          const text = behavior === "truncated" ? value.slice(0, 1) : value;
          const setter = Object.getOwnPropertyDescriptor(
            HTMLInputElement.prototype,
            "value",
          )!.set!;
          if (
            !input.dispatchEvent(
              new InputEvent("beforeinput", {
                bubbles: true,
                cancelable: true,
                inputType: action,
                data: text,
              }),
            )
          )
            return false;
          setter.call(input, text);
          input.dispatchEvent(
            new InputEvent("input", {
              bubbles: true,
              inputType: action,
              data: text,
            }),
          );
          return behavior !== "failed";
        },
      );
      Object.defineProperty(doc, "execCommand", {
        configurable: true,
        value: command,
      });
      try {
        run();
      } finally {
        if (saved) Object.defineProperty(doc, "execCommand", saved);
        else Reflect.deleteProperty(doc, "execCommand");
      }
      return command;
    }

    it.each(["45", "21", "00045", "0", "36499", "36500", "36501"])(
      "uses the complete %s drop over a refused answer before the pointer inserts digits",
      (digits) => {
        const { input, submit, onAnswer } = renderNumber(
          QUESTIONS.stay_days,
          "21",
        );
        fireEvent.drop(input, { dataTransfer: { getData: () => "6\r\n5" } });
        expect([input.selectionStart, input.selectionEnd]).toEqual([0, 2]);
        fireEvent.drop(input, { dataTransfer: { getData: () => digits } });
        expect(onAnswer).not.toHaveBeenCalled();
        expect(input).toHaveAttribute("aria-invalid", "true");
        // Model the browser moving the caret after the drop notification.
        input.setSelectionRange(1, 1);
        const edit = new InputEvent("beforeinput", {
          bubbles: true,
          cancelable: true,
          inputType: "insertFromDrop",
          data: digits,
        });
        const command = withInsertion(input, () => {
          expect(fireEvent(input, edit)).toBe(false);
        });
        expect(command.mock.calls).toEqual([["insertText", false, digits]]);
        expect(input).toHaveValue(digits);
        expect(input).toHaveFocus();
        expect(onAnswer).not.toHaveBeenCalled();
        submit();
        if (digits === "0" || digits === "36501") {
          expect(onAnswer).not.toHaveBeenCalled();
          expect(input).toHaveAccessibleDescription(/1.*36500/);
        } else {
          expect(onAnswer.mock.calls).toEqual([
            [digits === "00045" ? "45" : digits],
          ]);
        }
      },
    );

    it.each(["45", "0", "00045"])(
      "keeps the previous answer after undoing a %s drop and changing language",
      (digits) => {
        const { input, submit, onAnswer, translate } = renderNumber(
          QUESTIONS.stay_days,
          "21",
        );
        fireEvent.drop(input, { dataTransfer: { getData: () => "6\n5" } });
        fireEvent.drop(input, { dataTransfer: { getData: () => digits } });
        withInsertion(input, () => {
          expect(
            fireEvent(
              input,
              new InputEvent("beforeinput", {
                bubbles: true,
                cancelable: true,
                inputType: "insertFromDrop",
                data: digits,
              }),
            ),
          ).toBe(false);
        });
        expect(input).toHaveValue(digits);
        if (digits === "0") {
          submit();
          expect(input).toHaveAccessibleDescription(/1.*36500/);
        }
        fireEvent.input(input, {
          target: { value: "21" },
          inputType: "historyUndo",
        });
        expect(input).toHaveValue("21");
        translate();
        expect(input).toHaveValue("21");
        expect(input).toHaveAttribute("aria-invalid", "false");
        expect(onAnswer).not.toHaveBeenCalled();
        submit();
        expect(onAnswer.mock.calls).toEqual([["21"]]);
      },
    );

    it.each(["throws", "denied", "truncated", "failed"])(
      "keeps the previous answer blocked when insertion is %s",
      (behavior) => {
        const { input, submit, onAnswer, type } = renderNumber(
          QUESTIONS.stay_days,
          "21",
        );
        fireEvent.drop(input, { dataTransfer: { getData: () => "6\n5" } });
        fireEvent.drop(input, { dataTransfer: { getData: () => "45" } });
        const edit = new InputEvent("beforeinput", {
          bubbles: true,
          cancelable: true,
          inputType: "insertFromDrop",
          data: "45",
        });
        const command = withInsertion(
          input,
          () => {
            expect(fireEvent(input, edit)).toBe(false);
          },
          behavior,
        );
        expect(command).toHaveBeenCalledWith("insertText", false, "45");
        submit();
        expect(onAnswer).not.toHaveBeenCalled();
        expect(input).toHaveValue("21");
        expect(input).toHaveAttribute("aria-invalid", "true");
        expect([input.selectionStart, input.selectionEnd]).toEqual([0, 2]);
        type("47");
        submit();
        expect(onAnswer.mock.calls).toEqual([["47"]]);
      },
    );

    it.each(["ordinary", "partial"])(
      "leaves the %s insertion to the browser",
      (kind) => {
        const { input } = renderNumber(QUESTIONS.stay_days, "21");
        if (kind === "partial") {
          fireEvent.drop(input, { dataTransfer: { getData: () => "6\n5" } });
          input.setSelectionRange(1, 2);
        } else input.select();
        fireEvent.drop(input, { dataTransfer: { getData: () => "45" } });
        const edit = new InputEvent("beforeinput", {
          bubbles: true,
          cancelable: true,
          inputType: "insertFromDrop",
          data: "45",
        });
        expect(fireEvent(input, edit)).toBe(true);
        expect(input).toHaveValue("21");
        expect([input.selectionStart, input.selectionEnd]).toEqual([
          kind === "partial" ? 1 : 0,
          2,
        ]);
      },
    );

    it.each([
      "absent",
      "null",
      "uncancelable",
      "notification",
      "unknown",
      "insertText",
    ])(
      "blocks the saved or joined answer for an incomplete drop (%s)",
      (kind) => {
        const { input, submit, onAnswer } = renderNumber(
          QUESTIONS.stay_days,
          "21",
        );
        fireEvent.drop(input, { dataTransfer: { getData: () => "6\n5" } });
        fireEvent.drop(input, { dataTransfer: { getData: () => "45" } });
        if (kind === "null" || kind === "uncancelable") {
          const edit = new InputEvent("beforeinput", {
            bubbles: true,
            cancelable: kind === "null",
            inputType: "insertFromDrop",
            data: kind === "null" ? null : "45",
          });
          expect(fireEvent(input, edit)).toBe(kind === "uncancelable");
        }
        if (!["null", "notification"].includes(kind)) {
          fireEvent.input(input, {
            target: { value: "2451" },
            inputType:
              kind === "unknown"
                ? ""
                : kind === "insertText"
                  ? kind
                  : "insertFromDrop",
            data: "45",
          });
        }
        submit();
        expect(onAnswer).not.toHaveBeenCalled();
        expect(input).toHaveValue("21");
        expect(input).toHaveAccessibleDescription(
          language === "en" ? /line break.+digits/ : /baris baru.+angka saja/,
        );
      },
    );

    it("keeps the refusal and the same live field on a language change", () => {
      const onAnswer = vi.fn();
      const page = (lang: typeof language) => (
        <QuestionScreen
          question={QUESTIONS.stay_days}
          currentAnswer="21"
          language={lang}
          onAnswer={onAnswer}
          onBack={vi.fn()}
          onSkip={vi.fn()}
          canGoBack
        />
      );
      const view = render(page(language));
      const field = () =>
        view.container.querySelector<HTMLInputElement>(
          ".oracle-number-input input",
        )!;
      const original = field();
      fireEvent.drop(original, { dataTransfer: { getData: () => "4\n5" } });
      view.rerender(page(language === "en" ? "id" : "en"));
      expect(field()).toBe(original);
      expect(field()).toHaveAccessibleDescription(
        language === "en" ? /baris baru/ : /line break/,
      );
      fireEvent.submit(field().form!);
      expect(onAnswer).not.toHaveBeenCalled();
    });

    it("does not mistake the Enter keypress for a pasted carriage return", () => {
      const { input, submit, onAnswer } = renderNumber(
        QUESTIONS.stay_days,
        "21",
      );
      expect(
        fireEvent.keyPress(input, {
          key: "Enter",
          code: "Enter",
          which: 13,
          keyCode: 13,
          charCode: 13,
        }),
      ).toBe(true);
      expect(screen.queryByRole("alert")).toBeNull();
      submit();
      expect(onAnswer.mock.calls).toEqual([["21"]]);
    });

    it.each(["insertFromPaste", "insertFromDrop", "insertText"])(
      "blocks a native multiline beforeinput for %s before the browser joins lines",
      (inputType) => {
        const { input, submit, onAnswer } = renderNumber(
          QUESTIONS.stay_days,
          "21",
        );
        const event = new InputEvent("beforeinput", {
          cancelable: true,
          bubbles: true,
          inputType,
          data: "4\r\n5",
        });
        expect(fireEvent(input, event)).toBe(false);
        submit();
        expect(onAnswer).not.toHaveBeenCalled();
        expect(input).toHaveValue("21");
        expect(input).toHaveFocus();
        expect([input.selectionStart, input.selectionEnd]).toEqual([0, 2]);
        expect(input).toHaveAccessibleDescription(
          screen.getByRole("alert").textContent!,
        );
      },
    );

    it.each([true, false])(
      "discards a non-cancelable joined edit (beforeinput present %s)",
      (early) => {
        const { input, submit, onAnswer, type } = renderNumber(
          QUESTIONS.stay_days,
          "21",
        );
        if (early)
          fireEvent(
            input,
            new InputEvent("beforeinput", {
              bubbles: true,
              cancelable: false,
              inputType: "insertFromPaste",
              data: "4\n5",
            }),
          );
        fireEvent.input(input, {
          target: { value: "2145" },
          inputType: "insertFromPaste",
          data: early ? null : "4\n5",
        });
        submit();
        expect(onAnswer).not.toHaveBeenCalled();
        expect(input).toHaveValue("21");
        expect(input).toHaveAttribute("aria-invalid", "true");
        type("45");
        submit();
        expect(onAnswer.mock.calls).toEqual([["45"]]);
      },
    );

    it.each([
      ["insertFromPaste", null],
      ["insertFromDrop", null],
      ["insertText", "21"],
    ] as const)(
      "recognises a completed %s replacement with the same digits and data %s",
      (inputType, data) => {
        const { input, submit, onAnswer } = renderNumber(
          QUESTIONS.stay_days,
          "21",
        );
        fireEvent.paste(input, { clipboardData: { getData: () => "45\r\n" } });
        const transfer = { getData: () => "21" };
        if (inputType === "insertFromPaste")
          fireEvent.paste(input, { clipboardData: transfer });
        if (inputType === "insertFromDrop")
          fireEvent.drop(input, { dataTransfer: transfer });
        submit();
        expect(onAnswer).not.toHaveBeenCalled();
        fireEvent.input(input, { inputType, data });
        expect(screen.queryByRole("alert")).toBeNull();
        submit();
        expect(onAnswer.mock.calls).toEqual([["21"]]);
      },
    );

    it.each(["insertFromPaste", "insertFromDrop"])(
      "forgets an incomplete %s in the next task",
      async (inputType) => {
        const { input, submit, onAnswer } = renderNumber(
          QUESTIONS.stay_days,
          "21",
        );
        fireEvent.paste(input, { clipboardData: { getData: () => "45\r\n" } });
        const data = { getData: () => "21" };
        if (inputType === "insertFromPaste")
          fireEvent.paste(input, { clipboardData: data });
        else fireEvent.drop(input, { dataTransfer: data });
        await new Promise((resolve) => window.setTimeout(resolve, 1));
        fireEvent.input(input, { inputType, data: null });
        submit();
        expect(onAnswer).not.toHaveBeenCalled();
        expect(input).toHaveAttribute("aria-invalid", "true");
      },
    );

    it("reselects the whole number after a partial identical edit, then accepts the whole answer", () => {
      const { input, submit, onAnswer } = renderNumber(
        QUESTIONS.stay_days,
        "21",
      );
      fireEvent.paste(input, { clipboardData: { getData: () => "45\r\n" } });
      input.setSelectionRange(1, 2);
      fireEvent.input(input, { inputType: "insertText", data: "1" });
      expect([input.selectionStart, input.selectionEnd]).toEqual([0, 2]);
      submit();
      expect(onAnswer).not.toHaveBeenCalled();
      expect(input).toHaveAttribute("aria-invalid", "true");
      fireEvent.input(input, { inputType: "insertText", data: "21" });
      expect(screen.queryByRole("alert")).toBeNull();
      submit();
      expect(onAnswer.mock.calls).toEqual([["21"]]);
    });

    it.each(["insertFromPaste", "insertFromDrop", "insertText"])(
      "does not trust an unexplained %s with null data over a rejected answer",
      (inputType) => {
        const { input, submit, onAnswer } = renderNumber(
          QUESTIONS.stay_days,
          "21",
        );
        fireEvent.paste(input, { clipboardData: { getData: () => "45\r\n" } });
        fireEvent.input(input, { inputType, data: null });
        submit();
        expect(onAnswer).not.toHaveBeenCalled();
        expect(input).toHaveAttribute("aria-invalid", "true");
      },
    );

    it("does not mistake a different transfer's null data event for a full replacement", () => {
      const { input, submit, onAnswer } = renderNumber(
        QUESTIONS.stay_days,
        "21",
      );
      fireEvent.drop(input, { dataTransfer: { getData: () => "\r" } });
      fireEvent.drop(input, { dataTransfer: { getData: () => "21" } });
      fireEvent.input(input, { inputType: "insertFromPaste", data: null });
      submit();
      expect(onAnswer).not.toHaveBeenCalled();
      fireEvent.paste(input, { clipboardData: { getData: () => "45" } });
      fireEvent.input(input, { inputType: "insertFromPaste", data: null });
      submit();
      expect(onAnswer).not.toHaveBeenCalled();
      expect(input).toHaveAttribute("aria-invalid", "true");
    });

    it("replaces a rejected editor on a changed number or answer even without a parent key", () => {
      const onAnswer = vi.fn();
      const page = (
        question: typeof QUESTIONS.stay_days,
        currentAnswer: string,
      ) => (
        <QuestionScreen
          language={language}
          question={question}
          onAnswer={onAnswer}
          onSkip={vi.fn()}
          onBack={vi.fn()}
          canGoBack
          currentAnswer={currentAnswer}
        />
      );
      const view = render(page(QUESTIONS.stay_days, "21"));
      const input = () =>
        view.container.querySelector<HTMLInputElement>(
          ".oracle-number-input input",
        )!;
      fireEvent.drop(input(), { dataTransfer: { getData: () => "1\r2" } });
      expect(input()).toHaveAttribute("aria-invalid", "true");
      view.rerender(page(QUESTIONS.stay_days, "45"));
      expect(input()).toHaveValue("45");
      expect(screen.queryByRole("alert")).toBeNull();
      fireEvent.paste(input(), { clipboardData: { getData: () => "1\n" } });
      view.rerender(page(QUESTIONS.overstay_days, "7"));
      expect(input()).toHaveValue("7");
      expect(screen.queryByRole("alert")).toBeNull();
      fireEvent.submit(input().form!);
      expect(onAnswer.mock.calls).toEqual([["7"]]);
    });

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

    it.each(["paste", "drop"])(
      "lets the user retype after a rejected %s without appending to the saved number",
      async (kind) => {
        const user = userEvent.setup();
        const { input, submit, onAnswer } = renderNumber(
          QUESTIONS.stay_days,
          "21",
        );
        input.focus();
        input.setSelectionRange(2, 2);
        const data = { getData: () => "45\r\n" };
        if (kind === "paste") fireEvent.paste(input, { clipboardData: data });
        else fireEvent.drop(input, { dataTransfer: data });
        expect(input).toHaveValue("21");
        expect(onAnswer).not.toHaveBeenCalled();
        expect(input).toHaveAccessibleDescription(
          language === "en" ? /line break.+digits/ : /baris baru.+angka saja/,
        );
        expect(input.selectionStart).toBe(0);
        expect(input.selectionEnd).toBe(2);
        await user.keyboard("45");
        submit();
        expect(onAnswer.mock.calls).toEqual([["45"]]);
      },
    );

    it("keeps an early rejection through heading focus and blocks immediate submit", () => {
      const onAnswer = vi.fn();
      function Parent() {
        useLayoutEffect(() => {
          const field = document.querySelector<HTMLInputElement>(
            ".oracle-number-input input",
          )!;
          const event = new Event("paste", { bubbles: true, cancelable: true });
          Object.defineProperty(event, "clipboardData", {
            value: { getData: () => "45\r\n" },
          });
          field.dispatchEvent(event);
          field.form!.requestSubmit();
        }, []);
        return (
          <QuestionScreen
            language={language}
            question={QUESTIONS.stay_days}
            onAnswer={onAnswer}
            onSkip={vi.fn()}
            onBack={vi.fn()}
            canGoBack
            currentAnswer="21"
          />
        );
      }
      const { container } = render(<Parent />);
      const field = container.querySelector<HTMLInputElement>(
        ".oracle-number-input input",
      )!;
      expect(onAnswer).not.toHaveBeenCalled();
      expect(field).toHaveFocus();
      expect(field).toHaveValue("21");
      expect(field).toHaveAccessibleDescription(
        screen.getByRole("alert").textContent!,
      );
      fireEvent.submit(field.form!);
      expect(onAnswer).not.toHaveBeenCalled();
      fireEvent.change(field, { target: { value: "45" } });
      fireEvent.submit(field.form!);
      expect(onAnswer.mock.calls).toEqual([["45"]]);
    });

    it.each(["paste", "drop"])(
      "accepts identical digits only after an actual edit following a rejected %s",
      (method) => {
        const { input, submit, onAnswer } = renderNumber(
          QUESTIONS.stay_days,
          "7",
        );
        const source = { getData: () => "45\r\n" };
        if (method === "paste")
          fireEvent.paste(input, { clipboardData: source });
        else fireEvent.drop(input, { dataTransfer: source });
        fireEvent.paste(input, { clipboardData: { getData: () => "7" } });
        submit();
        expect(onAnswer).not.toHaveBeenCalled();
        expect(input).toHaveAttribute("aria-invalid", "true");
        fireEvent.input(input, { inputType: "insertText", data: "7" });
        expect(screen.queryByRole("alert")).toBeNull();
        submit();
        expect(onAnswer.mock.calls).toEqual([["7"]]);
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
        expect(input).toHaveClass("ph-no-capture");
        expect(input).toHaveAttribute("data-sentry-block");
        expect(input).toHaveAttribute("data-hj-suppress");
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
