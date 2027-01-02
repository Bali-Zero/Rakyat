import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";

let mockLang = "en";
vi.mock("@/hooks/useLanguage", () => ({
  useLanguage: () => ({ language: mockLang }),
}));

import { StatusBadge } from "./StatusBadge";

describe("StatusBadge practice statuses", () => {
  beforeEach(() => {
    mockLang = "en";
  });

  it.each([
    ["inquiry", "New request", "info"],
    ["waiting_documents", "Waiting for documents", "warning"],
    ["in_progress", "In progress", "info"],
    ["on_process", "In progress", "info"],
    ["sending_invoice", "Invoice pending", "info"],
    ["under_review", "Under review", "info"],
  ])("words %s as %s", (status, label, tone) => {
    render(<StatusBadge status={status} />);
    expect(screen.getByText(label).style.color).toBe(`var(--state-${tone})`);
  });

  it("localizes status labels in IT and RU", () => {
    mockLang = "it";
    const itView = render(<StatusBadge status="waiting_documents" />);
    expect(screen.getByText("In attesa documenti").style.color).toBe(
      "var(--state-warning)",
    );
    itView.unmount();
    mockLang = "ru";
    render(<StatusBadge status="overdue" />);
    expect(screen.getByText("Просрочено").style.color).toBe(
      "var(--state-danger)",
    );
  });
});
