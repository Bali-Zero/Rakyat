import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ReconciliationTabs } from "../_components/ReconciliationTabs";

describe("ReconciliationTabs: the agent tab at the end of the bar", () => {
  it("keeps Done today beside To do and a very long agent label in the tail", () => {
    render(
      <ReconciliationTabs
        active={null}
        count={1}
        loaded
        done={null}
        doneUnavailable={false}
        agentLabel={"AGENT ".repeat(40).trim()}
        agentCount={3}
        onSelect={vi.fn()}
        onOpenMoneyOut={vi.fn()}
      />,
    );
    const agent = screen.getByTestId("cc-tab-agent");
    const done = screen.getByTestId("cc-tab-done");
    const todo = screen.getByRole("tab", { name: /^To do/ });
    expect(screen.getAllByRole("tab")).toEqual([todo, done, agent]);
    expect(todo.nextElementSibling).toBe(done);
    expect(agent.parentElement).toBe(screen.getByTestId("cc-tab-tail"));
    expect(agent.parentElement?.className).toContain("min-w-0");
    expect(agent.parentElement?.className).not.toContain("flex-wrap");
    expect(done.className).toContain("shrink-0");
    expect(agent.className).toContain("min-w-0");
    expect(agent.className).toContain("[overflow-wrap:anywhere]");
  });

  it("has no tail without an agent, and hides the divider before Money out on a narrow screen", () => {
    render(
      <ReconciliationTabs
        active="todo"
        count={2}
        loaded
        done={null}
        doneUnavailable={false}
        onSelect={vi.fn()}
        onOpenMoneyOut={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("cc-tab-tail")).toBeNull();
    expect(screen.queryByTestId("cc-tab-agent")).toBeNull();
    const moneyOut = screen.getByTestId("cc-money-out");
    expect(moneyOut.nextElementSibling).toBeNull();
    const divider = moneyOut.previousElementSibling as HTMLElement;
    expect(divider.getAttribute("aria-hidden")).toBe("true");
    expect(divider.className).toContain("max-md:hidden");
  });

  it("keeps the count badge whole and the tail on the right", () => {
    render(
      <ReconciliationTabs
        active={null}
        count={1}
        loaded
        done={null}
        doneUnavailable={false}
        agentLabel="AGENT"
        agentCount={123}
        onSelect={vi.fn()}
        onOpenMoneyOut={vi.fn()}
      />,
    );
    const badge = screen.getByTestId("cc-count-agent");
    expect(badge.className).toContain("shrink-0");
    expect(badge.className).toContain("whitespace-nowrap");
    const tail = screen.getByTestId("cc-tab-tail");
    expect(tail.className).toContain("ml-auto");
    expect(tail.previousElementSibling?.className).toContain("flex-1");
    expect(tail.previousElementSibling?.getAttribute("aria-hidden")).toBe("true");
  });
});
