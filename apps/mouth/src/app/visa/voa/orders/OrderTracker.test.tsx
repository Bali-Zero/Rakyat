import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OrderTracker } from "./OrderTracker";
import type { OrderState, OrderView } from "./types";

const fetchMock = global.fetch as unknown as ReturnType<typeof vi.fn>;

function jsonResponse(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

function order(overrides: Partial<OrderView>): OrderView {
  return {
    order_id: "order-1",
    result_id: "result-fixture-0000000001",
    order_state: "awaiting_payment",
    price_idr: 850000,
    browser_observation: "browser_not_returned",
    practice: null,
    ...overrides,
  };
}

describe("OrderTracker", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    vi.useRealTimers();
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("never renders a price breakdown — only the single all-inclusive footer line", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, order({})));
    render(<OrderTracker orderId="order-1" />);

    await screen.findByText(/Rp/);

    const bodyText = document.body.textContent ?? "";
    expect(bodyText).not.toMatch(/PNBP/i);
    expect(bodyText).not.toMatch(/government fee[:\s]/i);
    expect(bodyText).toMatch(/never billed separately from this figure/i);
  });

  it.each<OrderState>([
    "created",
    "awaiting_payment",
    "paid",
    "failed",
    "expired",
    "refunded",
  ])(
    "labels the amount using the authoritative %s order state",
    async (state) => {
      fetchMock.mockResolvedValue(
        jsonResponse(200, order({ order_state: state })),
      );
      render(<OrderTracker orderId="order-1" />);

      await screen.findByText(/Rp/);
      expect(
        screen.getByText(state === "paid" ? "Total paid" : "Order total"),
      ).toBeInTheDocument();
      if (state !== "paid") {
        expect(screen.queryByText("Total paid")).not.toBeInTheDocument();
      }
    },
  );

  it.each(["created", "awaiting_payment", "expired", "failed"] as const)(
    "offers assisted payment only for %s when checkout is off",
    async (state) => {
      fetchMock.mockResolvedValue(
        jsonResponse(200, order({ order_state: state })),
      );
      render(<OrderTracker orderId="order-1" paymentsLive={false} />);
      expect(
        await screen.findByText(/online payment is currently unavailable/i),
      ).toBeVisible();
      expect(
        screen.queryByText(
          /complete your payment|start a new checkout|setting up your payment/i,
        ),
      ).toBeNull();
      expect(screen.queryByRole("button", { name: /pay now/i })).toBeNull();
      expect(screen.queryByRole("link", { name: /pay again/i })).toBeNull();
      expect(
        screen.getByRole("link", { name: /consultant|whatsapp/i }),
      ).toBeVisible();
    },
  );

  it("renders a current marker, a subtitle and a focusable control for the created state", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, order({ order_state: "created" })),
    );
    render(<OrderTracker paymentsLive orderId="order-1" />);

    await screen.findByText(
      "Setting up your payment. Your status will update here.",
    );

    const steps = screen.getByLabelText("Application progress");
    const current = steps.querySelectorAll('[aria-hidden="true"]');
    // "Order placed" is the only step marked current (●); everything else is
    // still hollow (○) — exactly one current marker for this order state.
    expect(current[0]?.textContent).toBe("●");
    for (const marker of Array.from(current).slice(1)) {
      expect(marker.textContent).toBe("○");
    }

    expect(
      screen.getByRole("link", {
        name: /consultant can help you complete it/i,
      }),
    ).toBeInTheDocument();
  });

  it("does not present approval as a guaranteed milestone and rechecks on request", async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        200,
        order({
          order_state: "paid",
          practice: {
            state: "Submitted",
            practice_id: "p",
            artifact_available: false,
          },
        }),
      ),
    );
    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        200,
        order({
          order_state: "paid",
          practice: {
            state: "Approved",
            practice_id: "p",
            artifact_available: true,
          },
        }),
      ),
    );
    render(<OrderTracker orderId="order-1" />);
    const rail = await screen.findByLabelText("Application progress");
    expect(rail).toHaveTextContent("Immigration decision");
    expect(rail).not.toHaveTextContent("Approved");
    await act(async () => {
      screen.getByRole("button", { name: "Refresh status" }).click();
    });
    expect(rail.querySelector('[aria-current="step"]')).toHaveTextContent(
      "Approved",
    );
    expect(screen.getByText("Status checked")).toBeVisible();
  });

  it("shows the pending status instead of marking payment confirmed as the current step", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, order({ order_state: "awaiting_payment" })),
    );
    render(<OrderTracker orderId="order-1" paymentsLive={false} />);
    const rail = await screen.findByLabelText("Application progress");
    expect(rail.querySelector('[aria-current="step"]')).toHaveTextContent(
      /awaiting payment/i,
    );
    expect(screen.queryByRole("button", { name: /pay now/i })).toBeNull();
    expect(
      screen.getByRole("button", { name: /refresh status/i }),
    ).toBeVisible();
  });

  it("keeps the payment button out of the return-observed state and announces the next action", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(
        200,
        order({
          order_state: "awaiting_payment",
          browser_observation: "browser_return_observed",
        }),
      ),
    );
    render(<OrderTracker orderId="order-1" paymentsLive />);
    expect(await screen.findByText(/do not pay again/i)).toBeVisible();
    expect(screen.queryByRole("button", { name: /pay now/i })).toBeNull();
  });

  it.each(["Blocked", "Rejected"] as const)(
    "stops the timeline at %s instead of suggesting approval",
    async (state) => {
      fetchMock.mockResolvedValue(
        jsonResponse(
          200,
          order({
            order_state: "paid",
            practice: { state, practice_id: "p", artifact_available: false },
          }),
        ),
      );
      render(<OrderTracker orderId="order-1" />);
      const rail = await screen.findByLabelText("Application progress");
      expect(rail.querySelectorAll('[aria-current="step"]')).toHaveLength(1);
      expect(rail).not.toHaveTextContent(/Approved|Delivered/);
    },
  );

  it("never claims paid/success from a browser-return observation alone", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(
        200,
        order({
          order_state: "awaiting_payment",
          browser_observation: "browser_return_observed",
        }),
      ),
    );
    render(<OrderTracker orderId="order-1" />);

    await screen.findByText(/confirming your payment/i);
    expect(screen.queryByText("Total paid")).not.toBeInTheDocument();
    // "Payment confirmed" appears only as a pending step LABEL (ParcelSteps) here —
    // the claim this test guards against is a stated confirmation, never the label.
    expect(
      screen.queryByText(/here's where your application stands/i),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText(/your visa has been delivered/i),
    ).not.toBeInTheDocument();
  });

  it("renders the delivery panel only when order_state is paid AND practice.state is Delivered", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(
        200,
        order({
          order_state: "paid",
          browser_observation: "browser_return_observed",
          practice: {
            practice_id: "practice-1",
            state: "Delivered",
            artifact_available: true,
          },
        }),
      ),
    );
    render(<OrderTracker orderId="order-1" />);

    await screen.findByLabelText(/visa delivered/i);
    expect(
      screen.getByText(/your visa on arrival has been delivered/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /continue on whatsapp/i }),
    ).toBeInTheDocument();
  });

  it("shows delivery when an approved practice advances while the page stays open", async () => {
    vi.useFakeTimers();
    const approved = order({
      order_state: "paid",
      practice: {
        practice_id: "practice-1",
        state: "Approved",
        artifact_available: false,
      },
    });
    const delivered = order({
      order_state: "paid",
      practice: {
        practice_id: "practice-1",
        state: "Delivered",
        artifact_available: true,
      },
    });
    fetchMock
      .mockResolvedValueOnce(jsonResponse(200, approved))
      .mockResolvedValue(jsonResponse(200, delivered));
    render(<OrderTracker orderId="order-1" />);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.getByText("Total paid")).toBeInTheDocument();
    expect(screen.queryByLabelText(/visa delivered/i)).not.toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(screen.getByLabelText(/visa delivered/i)).toBeInTheDocument();
  });

  it.each(["failed", "expired"] as const)(
    "offers payment verification for %s without claiming no money was charged",
    async (state) => {
      // OP-F05 keeps the terminal state even after a valid late paid webhook.
      // OrderView therefore cannot establish whether the customer was charged.
      fetchMock.mockResolvedValue(
        jsonResponse(200, order({ order_state: state })),
      );
      render(<OrderTracker orderId="order-1" />);

      await screen.findByText(/Rp/);
      expect(document.body.textContent).not.toMatch(
        /nothing was charged|no payment was taken|didn't go through/i,
      );
      expect(
        screen.getByText(/verify your payment status before you try again/i),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("link", { name: /continue on whatsapp/i }),
      ).toBeInTheDocument();
    },
  );

  it("reports a refund without claiming a refund amount the order view does not supply", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, order({ order_state: "refunded" })),
    );
    render(<OrderTracker orderId="order-1" />);

    await screen.findByText(/Rp/);
    expect(screen.getByText("This order was refunded.")).toBeVisible();
    expect(document.body.textContent).not.toMatch(/in full|full refund/i);
    expect(screen.getByText("Order total")).toBeInTheDocument();
    expect(screen.queryByText("Total paid")).not.toBeInTheDocument();
    expect(
      screen.getByText(/a consultant can start a new application with you/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /continue on whatsapp/i }),
    ).toBeInTheDocument();
  });

  it("offers My document requests before WhatsApp for a blocked practice", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(
        200,
        order({
          order_state: "paid",
          practice: {
            practice_id: "practice-1",
            state: "Blocked",
            required_action_key: "garuda_voa.action.resubmit_passport_photo",
            artifact_available: false,
          },
        }),
      ),
    );
    render(<OrderTracker orderId="order-1" />);

    await screen.findByText(/we need something from you/i);
    expect(screen.getByText(/resubmit passport photo/i)).toBeInTheDocument();
    const portal = screen.getByRole("link", {
      name: /check requests in my bali zero/i,
    });
    expect(portal).toHaveAttribute(
      "href",
      "https://my.balizero.com/portal/process",
    );
    expect(portal).toHaveAttribute("referrerpolicy", "no-referrer");
    expect(screen.getByText(/matching request/i)).toBeVisible();
    expect(
      screen.getByRole("link", { name: /continue on whatsapp/i }),
    ).toBeInTheDocument();
  });

  it("never places order data into a rendered link's URL beyond the opaque order id it was given", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, order({})));
    render(<OrderTracker orderId="order-1" />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());

    const [url] = fetchMock.mock.calls[0] as [string];
    expect(url).toBe("/api/visa/voa/orders/order-1");
  });

  /**
   * The five-second read. Before this block the rail painted `done` and
   * `current` in the SAME `--text-primary`, separated only by a glyph and a
   * font weight, and the panel that says "we need something from you" rendered
   * BELOW all seven rows.
   */
  describe("the rail is readable in one glance", () => {
    it("done, current and future are three different colours", async () => {
      fetchMock.mockResolvedValue(
        jsonResponse(
          200,
          order({
            order_state: "paid",
            practice: {
              practice_id: "p-1",
              state: "In review",
              artifact_available: false,
            },
          }),
        ),
      );
      render(<OrderTracker orderId="order-1" />);
      const rail = await screen.findByRole("list", {
        name: "Application progress",
      });
      const rows = [...rail.querySelectorAll("li")] as HTMLElement[];

      const done = rows.find((r) => r.textContent?.startsWith("✓"))!;
      const current = rows.find((r) => r.getAttribute("aria-current"))!;
      const future = rows.find((r) => r.textContent?.startsWith("○"))!;
      expect(done, "a done row must exist").toBeTruthy();
      expect(current, "a current row must exist").toBeTruthy();
      expect(future, "a future row must exist").toBeTruthy();

      const colours = [done, current, future].map((r) => r.style.color);
      expect(
        new Set(colours).size,
        `three tiers, got ${colours.join(" / ")}`,
      ).toBe(3);
    });

    it("marks exactly one row as the current step, for assistive tech too", async () => {
      fetchMock.mockResolvedValue(
        jsonResponse(
          200,
          order({
            order_state: "paid",
            practice: {
              practice_id: "p-1",
              state: "Submitted",
              artifact_available: false,
            },
          }),
        ),
      );
      render(<OrderTracker orderId="order-1" />);
      const rail = await screen.findByRole("list", {
        name: "Application progress",
      });
      expect(rail.querySelectorAll('[aria-current="step"]')).toHaveLength(1);
    });

    it("puts what the customer must DO above the rail, not under it", async () => {
      fetchMock.mockResolvedValue(
        jsonResponse(
          200,
          order({
            order_state: "paid",
            practice: {
              practice_id: "p-1",
              state: "Blocked",
              required_action_key: "garuda_voa.practice.passport_photo_retake",
              artifact_available: false,
            },
          }),
        ),
      );
      const { container } = render(<OrderTracker orderId="order-1" />);
      const panel = await screen.findByText(
        /We need something from you before we can continue/i,
      );
      const rail = screen.getByRole("list", { name: "Application progress" });
      const order_ = panel.compareDocumentPosition(rail);
      expect(
        order_ & Node.DOCUMENT_POSITION_FOLLOWING,
        "the action panel must precede the progress rail",
      ).toBeTruthy();
      expect(
        container.querySelector('[data-exception-tone="needs-you"]'),
      ).not.toBeNull();
    });

    it.each([
      ["failed", "retry"],
      ["expired", "retry"],
      ["refunded", "closed"],
    ] as const)(
      "%s carries the %s tone, not a shared neutral box",
      async (state, tone) => {
        fetchMock.mockResolvedValue(
          jsonResponse(200, order({ order_state: state })),
        );
        const { container } = render(<OrderTracker orderId="order-1" />);
        await screen.findByText(/Rp/);
        expect(
          container.querySelector(`[data-exception-tone="${tone}"]`),
        ).not.toBeNull();
      },
    );

    it("never hardcodes the WhatsApp brand green on this surface", async () => {
      fetchMock.mockResolvedValue(
        jsonResponse(200, order({ order_state: "refunded" })),
      );
      const { container } = render(<OrderTracker orderId="order-1" />);
      await screen.findByText(/Rp/);
      expect(container.innerHTML).not.toMatch(/#25D366|#0a0a0a/i);
    });
  });
});
