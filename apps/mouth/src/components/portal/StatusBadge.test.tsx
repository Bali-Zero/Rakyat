import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StatusBadge } from "./StatusBadge";

describe("StatusBadge practice statuses", () => {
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
});
