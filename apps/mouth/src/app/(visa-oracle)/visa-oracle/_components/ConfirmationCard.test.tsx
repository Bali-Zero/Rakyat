import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { translate } from "../_lib/i18n";
import { ConfirmationCard } from "./ConfirmationCard";

describe("Editing the confirmation with a screen reader", () => {
  it.each(["en", "id"] as const)(
    "names each edit with the question, including an uncertain answer, in %s",
    (language) => {
      const onEdit = vi.fn();
      const onConfirm = vi.fn();
      render(
        <ConfirmationCard
          onBack={vi.fn()}
          onConfirm={onConfirm}
          interviewBranchesRemaining={1}
          language={language}
          facts={{
            family_relation: "SPOUSE",
            marital_status: "unsure",
            family_marriage_registered: "yes",
          }}
          assumptions={[
            {
              id: "unsure:marital_status",
              questionId: "marital_status",
              editable: true,
            },
          ]}
          onEdit={onEdit}
        />,
      );

      const ids = [
        "family_relation",
        "marital_status",
        "family_marriage_registered",
      ] as const;
      const edit = translate(language, "confirmation.edit");
      expect(screen.getAllByText(edit)).toHaveLength(ids.length);
      for (const id of ids) {
        const name = translate(language, "outcome.review_cause_edit_aria", {
          question: translate(language, `q.${id}`),
        });
        expect(name.startsWith(edit)).toBe(true);
        const button = screen.getByRole("button", { name });
        expect(button).toHaveTextContent(edit);
        fireEvent.click(button);
        expect(onEdit).toHaveBeenLastCalledWith(id);
      }
      expect(onEdit).toHaveBeenCalledTimes(ids.length);
      expect(onConfirm).not.toHaveBeenCalled();
    },
  );

  it.each(["en", "id"] as const)(
    "uses the question from this path for both certain and uncertain answers in %s",
    (language) => {
      const onEdit = vi.fn();
      const card = (answer: string) => (
        <ConfirmationCard
          onBack={vi.fn()}
          onConfirm={vi.fn()}
          interviewBranchesRemaining={1}
          language={language}
          facts={{ category: "work", sponsor_category: answer }}
          assumptions={
            answer === "unsure"
              ? [
                  {
                    id: "unsure:sponsor_category",
                    questionId: "sponsor_category",
                    editable: true,
                  },
                ]
              : []
          }
          onEdit={onEdit}
        />
      );
      const { rerender } = render(card("EMPLOYER"));
      const name = translate(language, "outcome.review_cause_edit_aria", {
        question: translate(language, "q.sponsor_category.work"),
      });
      fireEvent.click(screen.getByRole("button", { name }));
      rerender(card("unsure"));
      fireEvent.click(screen.getByRole("button", { name }));
      expect(onEdit.mock.calls).toEqual([
        ["sponsor_category"],
        ["sponsor_category"],
      ]);
    },
  );
});
