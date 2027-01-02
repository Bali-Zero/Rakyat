import { fireEvent, render, screen } from "@testing-library/react";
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

describe("CRMPanel client photo", () => {
  const panel = (file: string) => (
    <CRMPanel
      thread={thread}
      context={{
        ...context,
        client: {
          id: 7,
          full_name: "Client A",
          avatar_url: `https://files.example.test/client-avatar/7/${file}`,
        } as unknown as CRMContext["client"],
      }}
      isLoading={false}
      onAssign={vi.fn()}
    />
  );

  it("GUILT: a photo that cannot be read gives way to the initial, until a new one arrives", () => {
    const { container, rerender } = render(panel("old.jpg"));
    fireEvent.error(container.querySelector("img")!);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("C")).toBeInTheDocument();

    rerender(panel("new.jpg"));
    expect(container.querySelector("img")).toHaveAttribute(
      "src",
      "/api/crm/clients/7/avatar?v=new.jpg",
    );
    expect(screen.queryByText("C")).not.toBeInTheDocument();
  });
});
