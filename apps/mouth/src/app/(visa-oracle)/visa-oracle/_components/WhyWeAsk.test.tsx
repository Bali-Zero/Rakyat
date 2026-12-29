import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { WhyWeAsk } from "./WhyWeAsk";

const factMapping = {
  kind: "FACT" as const,
  factPaths: ["immigration.currently_in_indonesia"],
};
const whyText =
  "Where you are now decides which questions come next and which options can apply to you.";

describe("WhyWeAsk", () => {
  it("renders inline content without an expandable control", () => {
    render(
      <WhyWeAsk
        language="en"
        i18nKey="why.in_indonesia"
        decisionMapping={factMapping}
        variant="inline"
      />,
    );

    expect(screen.getByText(whyText)).toBeInTheDocument();
    expect(
      screen.queryByLabelText(/why we ask this question/i),
    ).not.toBeInTheDocument();
    expect(document.querySelector("[aria-expanded]")).toBeNull();
  });

  it("keeps the default disclosure closed until its trigger is clicked", async () => {
    const user = userEvent.setup();
    render(
      <WhyWeAsk
        language="en"
        i18nKey="why.in_indonesia"
        decisionMapping={factMapping}
      />,
    );

    const trigger = screen.getByRole("button", {
      name: "Why we ask this question",
    });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText(whyText)).not.toBeInTheDocument();

    await user.click(trigger);

    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(whyText)).toBeInTheDocument();
  });

  it("keeps the visible label in the accessible name when switching languages with the panel open", async () => {
    const user = userEvent.setup();
    const disclosure = (language: "en" | "id") => (
      <WhyWeAsk
        language={language}
        i18nKey="why.in_indonesia"
        decisionMapping={factMapping}
      />
    );
    const { rerender } = render(disclosure("id"));
    const trigger = screen.getByRole("button");
    const label = "Mengapa kami tanyakan ini";
    expect(trigger).toHaveTextContent(label);
    expect(trigger).toHaveAccessibleName(label);

    await user.tab();
    await user.keyboard(" ");
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    const panelId = trigger.getAttribute("aria-controls");

    rerender(disclosure("en"));
    expect(trigger).toHaveFocus();
    expect(trigger).toHaveTextContent("Why we ask");
    expect(trigger).toHaveAccessibleName("Why we ask this question");
    expect(screen.getByText(whyText).parentElement).toHaveAttribute(
      "id",
      panelId,
    );

    rerender(disclosure("id"));
    expect(trigger).toHaveFocus();
    expect(trigger).toHaveAccessibleName(label);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    await user.keyboard("{Enter}");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
  });
});
