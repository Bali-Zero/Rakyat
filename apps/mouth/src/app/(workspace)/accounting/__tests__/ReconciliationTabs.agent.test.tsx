import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ReconciliationTabs } from "../_components/ReconciliationTabs";

describe("ReconciliationTabs: the agent tab next to Done today", () => {
  it("keeps a very long label and Done today in one container, Done today not shrinking", () => {
    render(
      <ReconciliationTabs
        active={null}
        counts={{ confirm: 1, link: 0, choose: 0, nomatch: 0 }}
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
    expect(agent.parentElement).toBe(done.parentElement);
    expect(agent.parentElement).toBe(screen.getByTestId("cc-tab-tail"));
    expect(agent.parentElement?.className).toContain("min-w-0");
    expect(agent.parentElement?.className).not.toContain("flex-wrap");
    expect(done.className).toContain("shrink-0");
    expect(agent.className).toContain("min-w-0");
    expect(agent.className).toContain("[overflow-wrap:anywhere]");
  });

  it("keeps the count badge whole and the tail on the right", () => {
    render(
      <ReconciliationTabs
        active={null}
        counts={{ confirm: 1, link: 0, choose: 0, nomatch: 0 }}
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
    expect(screen.getByTestId("cc-tab-tail").className).toContain("ml-auto");
  });
});
