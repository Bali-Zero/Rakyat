/**
 * A link that would start a case waiting for its payment, when nobody was told of that payment
 * yet, asks the question Confirm asks (owner 2026-12-06): a recent payment starts on Yes, an old
 * one on No. All names and amounts are invented.
 */

import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MatchCandidate } from "@/lib/api/workspace/accounting.api";
import {
  CONFIRM_EMAIL_NOTE,
  LINK_NOTE,
  LINK_STARTS_NOTE,
  LINK_WAITS_NOTE,
  NO_EMAIL_NOTE,
} from "../_components/accountingMessages";
import { PaymentPanelFixture } from "./PaymentPanelFixture";
import { candidate } from "./fixtures";

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ error: vi.fn(), success: vi.fn() }),
}));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { confirm: vi.fn() },
}));

const RECENT = "2026-01-15";
const OLD = "2026-01-09";
const QUESTION = "Send the 'payment received' emails?";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-01-17T04:00:00Z")); // 12:00 WITA
});

afterEach(() => vi.useRealTimers());

function renderLink(
  txnDate: string,
  over: Partial<MatchCandidate> = {},
  onLink = vi.fn(),
) {
  render(
    <PaymentPanelFixture
      txn={{ id: 8, amount_idr: 500000, description: "TRF", txn_date: txnDate }}
      candidate={candidate({
        link_allowed: true,
        link_asks_emails: true,
        ...over,
      })}
      group="recorded"
      onLink={onLink}
    />,
  );
  return onLink;
}

const radio = (name: string | RegExp) => screen.getByRole("radio", { name });
const link = () =>
  fireEvent.click(screen.getByRole("button", { name: "Link payment" }));

describe("a link that would start a waiting case asks the 'payment received' question", () => {
  it("a recent payment starts on Yes: the case starts and the emails go", () => {
    const onLink = renderLink(RECENT);
    expect(screen.getByRole("group", { name: QUESTION })).toBeInTheDocument();
    expect(radio("Yes, send them")).toBeChecked();
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      CONFIRM_EMAIL_NOTE,
    );
    expect(screen.getByTestId("cc-note")).toHaveTextContent(LINK_STARTS_NOTE);
    link();
    expect(onLink).toHaveBeenCalledWith(true);
  });

  it("No on a recent payment links it and leaves the case waiting", () => {
    const onLink = renderLink(RECENT);
    fireEvent.click(radio("No, do not send them"));
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      NO_EMAIL_NOTE,
    );
    expect(screen.getByTestId("cc-note")).toHaveTextContent(LINK_WAITS_NOTE);
    link();
    expect(onLink).toHaveBeenCalledWith(false);
  });

  it("an old payment names its day and starts on No", () => {
    const onLink = renderLink(OLD);
    expect(
      screen.getByRole("group", {
        name: "This payment arrived on Fri 9 Jan. Send the 'payment received' emails?",
      }),
    ).toBeInTheDocument();
    expect(radio("No, it is an old payment")).toBeChecked();
    expect(screen.getByTestId("cc-note")).toHaveTextContent(LINK_WAITS_NOTE);
    link();
    expect(onLink).toHaveBeenCalledWith(false);
  });

  it("Yes on an old payment starts the case with the emails", () => {
    const onLink = renderLink(OLD);
    fireEvent.click(radio("Yes, send them"));
    expect(screen.getByTestId("cc-note")).toHaveTextContent(LINK_STARTS_NOTE);
    link();
    expect(onLink).toHaveBeenCalledWith(true);
  });

  it.each([
    ["the backend does not ask", { link_asks_emails: false }],
    ["an older backend says nothing", { link_asks_emails: undefined }],
  ])("asks nothing when %s, and the link carries no answer", (_, over) => {
    const onLink = renderLink(RECENT, over);
    expect(screen.queryByRole("group", { name: QUESTION })).toBeNull();
    expect(screen.getByTestId("cc-note")).toHaveTextContent(LINK_NOTE);
    link();
    expect(onLink).toHaveBeenCalledWith();
  });

  it("a refused link asks nothing", () => {
    renderLink(RECENT, { link_allowed: false, link_excess_idr: 1000 });
    expect(screen.queryByRole("group", { name: QUESTION })).toBeNull();
    expect(screen.getByRole("button", { name: "Link payment" })).toBeDisabled();
  });
});
