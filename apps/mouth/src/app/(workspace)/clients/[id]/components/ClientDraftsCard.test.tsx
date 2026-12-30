import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { ClientDraftsCard } from "./ClientDraftsCard";
import type { ClientOutboundDraft } from "@/lib/api/crm/crm.types";

const mocks = vi.hoisted(() => ({
  getClientDrafts: vi.fn(),
  approveAndSendClientDraft: vi.fn(),
  dismissClientDraft: vi.fn(),
  toastSuccess: vi.fn(),
  toastInfo: vi.fn(),
  toastError: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: {
    crm: {
      getClientDrafts: mocks.getClientDrafts,
      approveAndSendClientDraft: mocks.approveAndSendClientDraft,
      dismissClientDraft: mocks.dismissClientDraft,
    },
  },
}));

vi.mock("sonner", () => ({
  toast: {
    success: mocks.toastSuccess,
    info: mocks.toastInfo,
    error: mocks.toastError,
  },
}));

vi.mock("@/lib/logger", () => ({
  logger: { warn: vi.fn(), error: vi.fn(), info: vi.fn() },
}));

const sampleEmailDraft: ClientOutboundDraft = {
  id: 11,
  client_id: 101,
  practice_id: 501,
  channel: "email",
  language: "en",
  subject: "Sponsor letter needed",
  body: "Please send the signed sponsor letter.",
  dedup_marker: "[naga:dedup:worker-open-practice:501]",
  owner_team: "visa",
  assigned_backup_email: null,
  status: "pending_review",
  created_by: "naga-ops-worker",
  approved_by: null,
  approved_at: null,
  sent_at: null,
  send_error: null,
  external_message_id: null,
  created_at: "2026-12-07T02:00:00Z",
  updated_at: "2026-12-07T02:00:00Z",
};

const sampleWaDraft: ClientOutboundDraft = {
  ...sampleEmailDraft,
  id: 12,
  channel: "whatsapp",
  subject: null,
  body: "Quick reminder on invoice payment.",
  owner_team: "accounting",
};

describe("ClientDraftsCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("hides cleanly when no actionable drafts exist", async () => {
    mocks.getClientDrafts.mockResolvedValue({
      client_id: 101,
      count: 0,
      drafts: [],
    });
    const { container } = render(<ClientDraftsCard clientId={101} />);
    await waitFor(() =>
      expect(mocks.getClientDrafts).toHaveBeenCalledWith(101, "actionable", 10),
    );
    expect(container.firstChild).toBeNull();
  });

  it.each([
    ["1 follow-up for this client", [sampleEmailDraft]],
    ["2 follow-ups for this client", [sampleEmailDraft, sampleWaDraft]],
  ])("says how many are still open: %s", async (title, drafts) => {
    mocks.getClientDrafts.mockResolvedValue({
      client_id: 101,
      count: drafts.length,
      drafts,
    });
    render(<ClientDraftsCard clientId={101} />);
    const card = await screen.findByRole("region", {
      name: "Follow-ups still open",
    });
    expect(within(card).getByRole("heading", { name: title })).toBeVisible();
    expect(within(card).getByText("Still open")).toBeVisible();
  });

  it("allows inline edit and 1-click Approve & Send for email drafts", async () => {
    const onSent = vi.fn();
    mocks.getClientDrafts.mockResolvedValue({
      client_id: 101,
      count: 1,
      drafts: [sampleEmailDraft],
    });
    mocks.approveAndSendClientDraft.mockResolvedValue({
      ...sampleEmailDraft,
      status: "sent",
    });

    render(<ClientDraftsCard clientId={101} onSent={onSent} />);
    const bodyInput = await screen.findByLabelText("Message body for draft 11");
    expect(
      screen.getByText(
        "It leaves from your own mailbox. The supervisor, or the operations lead, gets a copy.",
      ),
    ).toBeInTheDocument();
    fireEvent.change(bodyInput, { target: { value: "Edited human message." } });

    fireEvent.click(screen.getByRole("button", { name: /Approve & Send/i }));

    await waitFor(() =>
      expect(mocks.approveAndSendClientDraft).toHaveBeenCalledWith(101, 11, {
        subject: "Sponsor letter needed",
        body: "Edited human message.",
        confirm_manual_whatsapp: false,
      }),
    );
    expect(onSent).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("client-draft-item-11")).toBeNull();
  });

  it("surfaces manual WhatsApp handoff when 24h window is closed and supports dismiss", async () => {
    mocks.getClientDrafts.mockResolvedValue({
      client_id: 101,
      count: 1,
      drafts: [sampleWaDraft],
    });
    mocks.approveAndSendClientDraft
      .mockRejectedValueOnce(new Error("whatsapp_24h_window_closed"))
      .mockResolvedValueOnce({ ...sampleWaDraft, status: "sent" });

    const synthPhone = "+" + "62" + " " + "800" + "-" + "0000" + "-0101";
    render(<ClientDraftsCard clientId={101} clientWhatsapp={synthPhone} />);
    await screen.findByTestId("client-draft-item-12");

    fireEvent.click(screen.getByRole("button", { name: /Approve & Send/i }));
    const manualBtn = await screen.findByRole("button", {
      name: /Mark Sent Manually/i,
    });
    expect(screen.getByRole("link", { name: /Open WhatsApp/i })).toBeTruthy();

    fireEvent.click(manualBtn);
    await waitFor(() =>
      expect(mocks.approveAndSendClientDraft).toHaveBeenLastCalledWith(
        101,
        12,
        {
          subject: undefined,
          body: "Quick reminder on invoice payment.",
          confirm_manual_whatsapp: true,
        },
      ),
    );
  });

  it("keeps a queued WhatsApp draft visible, supports manual Refresh, and restores retry on send_failed", async () => {
    mocks.getClientDrafts
      .mockResolvedValueOnce({
        client_id: 101,
        count: 1,
        drafts: [sampleWaDraft],
      })
      .mockResolvedValueOnce({
        client_id: 101,
        count: 1,
        drafts: [
          {
            ...sampleWaDraft,
            status: "send_failed",
            send_error: "meta_window_expired",
          },
        ],
      });
    mocks.approveAndSendClientDraft.mockResolvedValue({
      ...sampleWaDraft,
      status: "queued",
      external_message_id: "wa_msg:77",
    });

    render(<ClientDraftsCard clientId={101} />);
    await screen.findByTestId("client-draft-item-12");

    fireEvent.click(screen.getByRole("button", { name: /Approve & Send/i }));

    await screen.findByText(/Queued for WhatsApp delivery/i);
    expect(screen.getByTestId("client-draft-item-12")).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: /Approve & Send/i }),
    ).toBeNull();
    expect(screen.queryByRole("button", { name: /Dismiss/i })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /Refresh drafts/i }));

    await screen.findByText(/Previous send failed \(meta_window_expired\)/i);
    expect(
      screen.getByRole("button", { name: /Approve & Send/i }),
    ).toBeTruthy();
  });

  it("polls queued drafts automatically so delivery failures surface without remount", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      mocks.getClientDrafts
        .mockResolvedValueOnce({
          client_id: 101,
          count: 1,
          drafts: [{ ...sampleWaDraft, status: "queued" }],
        })
        .mockResolvedValueOnce({
          client_id: 101,
          count: 1,
          drafts: [
            {
              ...sampleWaDraft,
              status: "send_failed",
              send_error: "outbox_timeout",
            },
          ],
        });

      render(<ClientDraftsCard clientId={101} />);
      await screen.findByText(/Queued for WhatsApp delivery/i);

      await vi.advanceTimersByTimeAsync(10_500);

      await screen.findByText(/Previous send failed \(outbox_timeout\)/i);
      expect(
        screen.getByRole("button", { name: /Approve & Send/i }),
      ).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("surfaces explicit reconciliation actions for needs_reconciliation email drafts", async () => {
    mocks.getClientDrafts.mockResolvedValue({
      client_id: 101,
      count: 1,
      drafts: [
        {
          ...sampleEmailDraft,
          status: "needs_reconciliation",
          send_error: "stale_claim_verify_zoho_sent_before_retry",
        },
      ],
    });
    mocks.approveAndSendClientDraft.mockResolvedValue({
      ...sampleEmailDraft,
      status: "sent",
    });

    render(<ClientDraftsCard clientId={101} />);
    await screen.findByText(/Delivery uncertain/i);
    expect(
      screen.queryByRole("button", { name: /Approve & Send/i }),
    ).toBeNull();

    fireEvent.click(
      screen.getByRole("button", { name: /Mark Sent Manually/i }),
    );
    await waitFor(() =>
      expect(mocks.approveAndSendClientDraft).toHaveBeenCalledWith(101, 11, {
        subject: "Sponsor letter needed",
        body: "Please send the signed sponsor letter.",
        confirm_manual_whatsapp: false,
        confirm_manual_sent: true,
      }),
    );
  });

  it.each([
    ["mailbox_other", "Not sent. Connect your own mailbox first, in Messages."],
    [
      "Zoho Mail is not connected for this staff account",
      "Not sent. Connect your own mailbox first, in Messages.",
    ],
    ["send_from_messages", "Not sent from here. Open Messages to send it."],
    [
      "message_incomplete",
      "Not sent. A line has only a dash: complete it or remove it.",
    ],
  ])("says in words why a draft cannot leave (%s)", async (detail, told) => {
    mocks.getClientDrafts.mockResolvedValue({
      client_id: 101,
      count: 1,
      drafts: [sampleEmailDraft],
    });
    mocks.approveAndSendClientDraft.mockRejectedValue(new Error(detail));
    render(<ClientDraftsCard clientId={101} />);
    fireEvent.click(
      await screen.findByRole("button", { name: /Approve & Send/i }),
    );
    await waitFor(() => expect(mocks.toastError).toHaveBeenCalledWith(told));
  });

  it.each([
    ["zoho_mail_not_connected", "no mailbox was connected"],
    ["mailbox_other", "another mailbox was connected"],
  ])("says in words why the last send failed (%s)", async (send_error, why) => {
    mocks.getClientDrafts.mockResolvedValue({
      client_id: 101,
      count: 1,
      drafts: [{ ...sampleEmailDraft, status: "send_failed", send_error }],
    });
    render(<ClientDraftsCard clientId={101} />);
    expect(
      await screen.findByText(`Previous send failed (${why})`),
    ).toBeInTheDocument();
  });

  const one = async (more: Partial<ClientOutboundDraft>) => {
    mocks.getClientDrafts.mockResolvedValue({
      client_id: 101,
      count: 1,
      drafts: [{ ...sampleWaDraft, ...more }],
    });
    render(<ClientDraftsCard clientId={101} />);
    await screen.findByTestId("client-draft-item-12");
  };
  const invoice = "[naga:draft-practice:501:sending_invoice]";

  it.each([
    [invoice, "Invoice reminder"],
    ["[naga:draft-practice:501:waiting_documents]", "Request for documents"],
    ["[naga:draft-practice:501:on_process]", "Update on the work"],
    ["[naga:draft-practice:501:inquiry]", "Follow-up on a question"],
    [
      "[naga:draft-compliance:alert_visa_expiry_12_20270118]",
      "Visa expiry reminder",
    ],
  ])("sends an automatic draft to Messages (%s)", async (marker, message) => {
    await one({ dedup_marker: marker });
    expect(screen.getByText(message)).toBeInTheDocument();
    expect(
      screen.getByRole("link", {
        name: `Open it in Messages: ${message}, practice #501`,
      }),
    ).toHaveAttribute("href", "/messages?draft=12");
    // Its reason may be gone since: the card says what it is, not how the client stands.
    expect(
      screen.getByText(
        "The person who looks after this message sends it from Messages, if it is still needed.",
      ),
    ).toBeInTheDocument();
    // Its saved words are of another day: not shown, not copied, not sent.
    expect(screen.queryByText(sampleWaDraft.body)).toBeNull();
    expect(screen.queryByRole("button", { name: /Send|Copy/ })).toBeNull();
    // It leaves by email, whatever it was drafted for, and nobody wrote it.
    expect(screen.queryByText(/whatsapp|naga-ops-worker/)).toBeNull();
    // Messages leaves it out once its reason is gone: it can still be cleared here.
    fireEvent.click(screen.getByRole("button", { name: "Dismiss draft 12" }));
    await waitFor(() =>
      expect(mocks.dismissClientDraft).toHaveBeenCalledWith(101, 12),
    );
  });

  it.each([
    null,
    "[naga:dedup:worker-open-practice:501]",
    "[naga:draft-practice:501:completed]",
    "[naga:draft-practice:501:constructor]",
    "[naga:draft-compliance:alert_document_expiry_12_20270118]",
    `${invoice} and more`,
  ])("leaves here what is not automatic (%s)", async (dedup_marker) => {
    await one({ dedup_marker });
    expect(screen.getByDisplayValue(sampleWaDraft.body)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Approve & Send/ }),
    ).toBeEnabled();
    expect(screen.queryByRole("link", { name: /Messages/ })).toBeNull();
  });

  it("keeps an automatic note here, where it can be read", async () => {
    await one({ channel: "note", dedup_marker: invoice });
    expect(screen.getByDisplayValue(sampleWaDraft.body)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Messages/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Dismiss/ })).toBeEnabled();
  });

  it.each([
    [
      "needs_reconciliation",
      1,
      /person who looks after this message checks it/,
    ],
    ["approved_sending", 1, /Sending in progress/],
    ["queued", 0, /Queued for WhatsApp delivery/],
  ] as const)(
    "leaves an automatic draft that is %s to Messages, if it is there",
    async (status, links, told) => {
      await one({ dedup_marker: invoice, status });
      expect(screen.getByText(told)).toBeInTheDocument();
      // One thing is said of each: nobody else is sent to look in a mailbox.
      expect(screen.queryByText(/Zoho|if it is still/)).toBeNull();
      expect(screen.queryAllByRole("link", { name: /Messages/ })).toHaveLength(
        links,
      );
      expect(screen.queryByRole("button", { name: /Dismiss/ })).toBeNull();
    },
  );

  it("dismisses a draft without contacting the client", async () => {
    mocks.getClientDrafts.mockResolvedValue({
      client_id: 101,
      count: 1,
      drafts: [sampleWaDraft],
    });
    mocks.dismissClientDraft.mockResolvedValue({
      ...sampleWaDraft,
      status: "dismissed",
    });

    render(<ClientDraftsCard clientId={101} />);
    await screen.findByTestId("client-draft-item-12");

    fireEvent.click(screen.getByRole("button", { name: /Dismiss/i }));
    await waitFor(() =>
      expect(mocks.dismissClientDraft).toHaveBeenCalledWith(101, 12),
    );
    expect(screen.queryByTestId("client-draft-item-12")).toBeNull();
  });
});
