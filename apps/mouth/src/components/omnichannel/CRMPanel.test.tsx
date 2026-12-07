import { render, screen } from "@testing-library/react";
import React from "react";
import { describe, expect, it, vi } from "vitest";

import type {
  CRMContext,
  Thread,
} from "@/lib/api/omnichannel/omnichannel.types";
import { CRMPanel } from "./CRMPanel";

const thread = { id: 1, assigned_to: null } as unknown as Thread;

const context = {
  client: null,
  practices: [
    {
      id: 7,
      practice_type: "KITAS",
      status: "inquiry",
      priority: "normal",
      description: null,
      quoted_price: 1_500_000,
      created_at: "2026-12-01",
    },
  ],
  alerts: [],
  interactions: [],
} as unknown as CRMContext;

describe("CRMPanel practice price", () => {
  it("GUILT: the quoted price reads Rp 1.500.000 whatever the browser's language", () => {
    render(
      <CRMPanel
        thread={thread}
        context={context}
        isLoading={false}
        onAssign={vi.fn()}
      />,
    );
    expect(screen.getByText("Rp 1.500.000")).toBeInTheDocument();
    expect(screen.queryByText(/1,500,000/)).not.toBeInTheDocument();
  });
});
