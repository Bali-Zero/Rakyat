/**
 * FX difference allowance on the confirm dialog and on the opened transfer. All values invented.
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { ConfirmModal } from "../_components/ConfirmModal";
import { OpenedTransfer } from "../_components/OpenedTransfer";
import {
  fxDifference,
  fxTolerance,
  signedRp,
} from "../_components/fxDifference";
import { accountingApi } from "@/lib/api/workspace/accounting.api";
import { candidate, inboxItem } from "./fixtures";

const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { confirm: vi.fn() },
}));

beforeEach(() => vi.clearAllMocks());

const INVOICE = 2_300_000;
const BAND = 46_000;

function renderModal(over: Parameters<typeof candidate>[0], amount: number) {
  return render(
    <ConfirmModal
      txn={{
        id: 1,
        amount_idr: amount,
        description: "TRF",
        txn_date: "2026-01-15",
      }}
      candidate={candidate({
        invoice_amount_idr: INVOICE,
        balance_idr: INVOICE,
        fx_tolerance_idr: BAND,
        ...over,
      })}
      onClose={vi.fn()}
      onConfirmed={vi.fn()}
    />,
  );
}
const choose = (name: RegExp) =>
  fireEvent.click(screen.getByRole("radio", { name }));
const status = () => screen.getByText("New status").nextElementSibling;
const fxRow = () =>
  screen.queryByText("FX difference", { selector: "dt" })?.nextElementSibling ??
  null;
const send = async () => {
  fireEvent.click(screen.getByRole("button", { name: /^Confirm / }));
  await waitFor(() => expect(accountingApi.confirm).toHaveBeenCalled());
  return vi.mocked(accountingApi.confirm).mock.calls[0][0];
};

describe("ConfirmModal inside the FX band", () => {
  it("an excess is applied whole, paid, with the FX row and no fee", async () => {
    renderModal({}, INVOICE + 1_459);
    expect(status()).toHaveTextContent("paid");
    expect(fxRow()).toHaveTextContent("+Rp 1.459");
    expect(screen.queryByText(/stays in the inbox/)).toBeNull();
    const body = await send();
    expect(body).toMatchObject({
      amount_applied_idr: INVOICE + 1_459,
      new_status: "paid",
    });
    expect(body).not.toHaveProperty("bank_fee_idr");
  });

  it("the edge of the band is accepted, one rupiah above is not", () => {
    const { unmount } = renderModal({}, INVOICE + BAND);
    expect(status()).toHaveTextContent("paid");
    unmount();
    renderModal({}, INVOICE + BAND + 1);
    // above the band the accountant chooses; the extra left in the inbox is one of the answers
    choose(/another invoice/);
    expect(screen.getByTestId("inbox-excess")).toBeInTheDocument();
    expect(fxRow()).toBeNull();
  });

  it("a shortfall is paid, shown, and no bank fee is sent for it", async () => {
    renderModal({}, INVOICE - 12_000);
    expect(status()).toHaveTextContent("paid");
    expect(fxRow()).toHaveTextContent("\u2212Rp 12.000");
    const body = await send();
    expect(body).toMatchObject({
      new_status: "paid",
      amount_applied_idr: INVOICE - 12_000,
    });
    expect(body).not.toHaveProperty("bank_fee_idr");
  });

  it("a shortfall beyond the band stays partial, no fee", async () => {
    renderModal({}, INVOICE - BAND - 1);
    choose(/Part payment/);
    expect(status()).toHaveTextContent("partial");
    expect(fxRow()).toBeNull();
    expect(await send()).not.toHaveProperty("bank_fee_idr");
  });

  it("the rounding zone shows no FX row", () => {
    renderModal({}, INVOICE + 1_000);
    expect(status()).toHaveTextContent("paid");
    expect(fxRow()).toBeNull();
  });

  it("net of withholding stays the withholding's: no FX row, no fee", async () => {
    renderModal({ likely_withheld: true }, INVOICE - 46_000);
    expect(fxRow()).toBeNull();
    const body = await send();
    expect(body).toMatchObject({
      new_status: "paid",
      pph_withheld_idr: 46_000,
    });
    expect(body).not.toHaveProperty("bank_fee_idr");
  });

  it("an older backend without the field keeps the 1.000 rounding zone", () => {
    renderModal({ fx_tolerance_idr: undefined }, INVOICE - 12_000);
    choose(/Part payment/);
    expect(status()).toHaveTextContent("partial");
    expect(fxRow()).toBeNull();
  });
});

describe("fxDifference", () => {
  const c = candidate({
    invoice_amount_idr: INVOICE,
    balance_idr: INVOICE,
    fx_tolerance_idr: BAND,
  });
  it.each([
    [INVOICE + 1_459, 1_459],
    [INVOICE - BAND, -BAND],
    [INVOICE + BAND + 1, null],
    [INVOICE + 1_000, null],
    [INVOICE, null],
  ])("transfer %d -> %s", (transfer, expected) => {
    expect(fxDifference(transfer, c)).toBe(expected);
  });
  it("falls back to the rounding zone and formats with dots", () => {
    expect(fxTolerance(candidate())).toBe(1_000);
    expect(signedRp(-12_000)).toBe("\u2212Rp 12.000");
    expect(signedRp(1_459)).toBe("+Rp 1.459");
  });
});

function renderOpened(
  transfer: number,
  over: Parameters<typeof candidate>[0] = {},
) {
  const cand = candidate({
    invoice_amount_idr: INVOICE,
    balance_idr: INVOICE,
    fx_tolerance_idr: BAND,
    reasons: ["FX difference +1.459"],
    ...over,
  });
  const noop = vi.fn();
  return render(
    <OpenedTransfer
      situation="confirm"
      item={inboxItem({ amount_idr: transfer })}
      rowsCount={2}
      candidates={{
        txn_id: 1,
        transfer_amount_idr: transfer,
        candidates: [cand],
        recorded_candidates: [],
      }}
      loading={false}
      failed={false}
      pair={false}
      nothing={false}
      pick={{ txnId: 1, group: "open", candidate: cand }}
      ignoreForm={null}
      reasonOk={false}
      locked={false}
      rowError={null}
      onRetry={noop}
      onChooseAnother={noop}
      onPick={noop}
      onConfirm={noop}
      onLink={noop}
      onSkip={noop}
      onIgnore={noop}
      onIgnoreReason={noop}
      onSendIgnore={noop}
      onCancelIgnore={noop}
    />,
  );
}

describe("OpenedTransfer", () => {
  it("says the difference is accepted when the pick is inside the band, and renders the reason", () => {
    renderOpened(INVOICE + 1_459);
    expect(screen.getByTestId("cc-fx-line")).toHaveTextContent(
      "FX difference: +Rp 1.459 — accepted (within 2%, max Rp 100.000). The invoice counts as paid.",
    );
    expect(screen.getByTestId("cc-reasons-11")).toHaveTextContent(
      "FX difference +1.459",
    );
    expect(
      screen.getByRole("button", { name: "Confirm payment" }),
    ).toBeEnabled();
  });

  it("shows the sign of a shortfall", () => {
    renderOpened(INVOICE - 12_000);
    expect(screen.getByTestId("cc-fx-line")).toHaveTextContent(
      "\u2212Rp 12.000",
    );
  });

  it.each([INVOICE, INVOICE + 1_000, INVOICE + BAND + 1])(
    "no FX line for %d",
    (transfer) => {
      renderOpened(transfer);
      expect(screen.queryByTestId("cc-fx-line")).toBeNull();
    },
  );

  it("no FX line for a withholding match", () => {
    renderOpened(INVOICE - 46_000, { likely_withheld: true });
    expect(screen.queryByTestId("cc-fx-line")).toBeNull();
  });
});
function renderRecorded(
  transfer: number,
  over: Parameters<typeof candidate>[0],
  onLink = vi.fn(),
) {
  const cand = candidate({
    invoice_amount_idr: INVOICE,
    balance_idr: INVOICE,
    fx_tolerance_idr: BAND,
    reasons: ["exact amount match"],
    ...over,
  });
  const noop = vi.fn();
  return render(
    <OpenedTransfer
      situation="link"
      item={inboxItem({ amount_idr: transfer })}
      rowsCount={2}
      candidates={{
        txn_id: 1,
        transfer_amount_idr: transfer,
        candidates: [],
        recorded_candidates: [cand],
      }}
      loading={false}
      failed={false}
      pair={false}
      nothing={false}
      pick={{ txnId: 1, group: "recorded", candidate: cand }}
      ignoreForm={null}
      reasonOk={false}
      locked={false}
      rowError={null}
      onRetry={noop}
      onChooseAnother={noop}
      onPick={noop}
      onConfirm={noop}
      onLink={onLink}
      onSkip={noop}
      onIgnore={noop}
      onIgnoreReason={noop}
      onSendIgnore={noop}
      onCancelIgnore={noop}
    />,
  );
}

describe("OpenedTransfer, recorded group (the backend decides, the screen renders)", () => {
  it("allowed with an FX difference: the accepted line, Link enabled", () => {
    renderRecorded(1_301_459, { link_allowed: true, link_fx_idr: 1_459 });
    expect(screen.getByTestId("cc-fx-line")).toHaveTextContent(
      "FX difference: +Rp 1.459 — accepted (within 2%, max Rp 100.000). The invoice counts as paid.",
    );
    expect(screen.queryByTestId("cc-link-refused")).toBeNull();
    expect(screen.getByRole("button", { name: "Link payment" })).toBeEnabled();
  });

  it("shows the sign of a short difference", () => {
    renderRecorded(1_288_000, { link_allowed: true, link_fx_idr: -12_000 });
    expect(screen.getByTestId("cc-fx-line")).toHaveTextContent(
      "\u2212Rp 12.000",
    );
  });

  it("refused: the excess line and Link disabled, never an accepted line", () => {
    renderRecorded(2_301_459, {
      link_allowed: false,
      link_fx_idr: null,
      link_excess_idr: 955_459,
    });
    expect(screen.queryByTestId("cc-fx-line")).toBeNull();
    expect(screen.getByTestId("cc-link-refused")).toHaveTextContent(
      "This transfer would pass the allowed amount for this invoice by Rp 955.459.",
    );
    expect(screen.getByRole("button", { name: "Link payment" })).toBeDisabled();
  });

  it("a cash refusal (positive gross gap) still disables Link", () => {
    renderRecorded(1_301_459, {
      link_allowed: false,
      link_fx_idr: null,
      link_excess_idr: 1_459,
    });
    expect(screen.getByTestId("cc-link-refused")).toHaveTextContent(
      "by Rp 1.459",
    );
    expect(screen.getByRole("button", { name: "Link payment" })).toBeDisabled();
  });

  it("allowed with no FX (withholding, rounding zone): no line", () => {
    renderRecorded(2_254_000, {
      link_allowed: true,
      link_fx_idr: null,
      likely_withheld: true,
    });
    expect(screen.queryByTestId("cc-fx-line")).toBeNull();
    expect(screen.getByRole("button", { name: "Link payment" })).toBeEnabled();
  });

  it("an older backend without the fields says nothing and blocks nothing", () => {
    renderRecorded(2_301_459, {});
    expect(screen.queryByTestId("cc-fx-line")).toBeNull();
    expect(screen.queryByTestId("cc-link-refused")).toBeNull();
    expect(screen.getByRole("button", { name: "Link payment" })).toBeEnabled();
  });
});
