import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ProcessingLockNote } from "./ProcessingLockNote";

const mocks = vi.hoisted(() => ({
  capabilities: vi.fn(),
  request: vi.fn(),
  started: vi.fn(),
  session: vi.fn(),
}));
vi.mock("@/lib/api", () => ({ api: { requestWithCredential: mocks.request } }));
vi.mock("@/lib/api/hr/hr", () => ({ getCapabilities: mocks.capabilities }));
vi.mock("@/lib/auth/session-identity", () => ({
  readSessionIdentity: mocks.session,
  isSameIdentity: (a: unknown, b: unknown) => a === b,
  acceptResponse: (response: { sentSub: string }, user: { sub: string }) =>
    response.sentSub === user.sub && user === mocks.session(),
}));

const identity = { sub: "staff", epoch: 2 };
const review = {
  practice_id: 8,
  client_id: 31,
  invoice_number: "INV-DEMO",
  review_key: "b".repeat(64),
};
const props = {
  practiceId: 8,
  clientId: 31,
  identity,
  onStarted: mocks.started,
};
function draw(payment = "paid", status = "sending_invoice") {
  return render(
    <ProcessingLockNote
      start={props}
      paymentStatus={payment}
      status={status}
    />,
  );
}
const result = (data: unknown) => ({ data, sentSub: "staff" });
const path = "/api/crm/accounting/practices/8/start";
const begin = () => screen.findByRole("button", { name: "Mulai Processing" });
const confirm = () => screen.getByRole("button", { name: "Ya, mulai" });

beforeEach(() => {
  vi.resetAllMocks();
  mocks.capabilities.mockResolvedValue({ accounting_admin: true });
  mocks.session.mockReturnValue(identity);
  mocks.request.mockResolvedValue(result(review));
});

describe("Accounting starts settled work", () => {
  it("does not read proof for an unpaid, active or legacy case", () => {
    draw("partial");
    draw("paid", "on_process");
    draw("paid", "waiting_payment");
    expect(mocks.capabilities).not.toHaveBeenCalled();
    expect(mocks.request).not.toHaveBeenCalled();
  });

  it("keeps the case owner's instructions and offers no action without Accounting access", async () => {
    mocks.capabilities.mockResolvedValue({ accounting_admin: false });
    draw();
    await waitFor(() => expect(mocks.capabilities).toHaveBeenCalled());
    expect(screen.getByRole("note")).toHaveTextContent("hubungi Accounting");
    expect(screen.queryByRole("button")).toBeNull();
    expect(mocks.request).not.toHaveBeenCalled();
  });

  it.each([
    null,
    { ...review, client_id: 99 },
    { ...review, practice_id: 99 },
    { ...review, review_key: "" },
  ])("refuses absent, malformed or mismatched evidence %j", async (data) => {
    mocks.request.mockResolvedValueOnce(result(data));
    draw();
    await screen.findByRole("alert");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("requires explicit confirmation and submits the reviewed state only once", async () => {
    draw();
    const button = await begin();
    expect(mocks.request).toHaveBeenCalledWith(path + "-review");
    expect(screen.getByText(/Faktur INV-DEMO/)).toBeVisible();
    fireEvent.click(button);
    expect(screen.getByText(/Tidak ada email/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Batal" }));
    expect(mocks.request).toHaveBeenCalledTimes(1);
    fireEvent.click(await begin());
    mocks.request.mockResolvedValueOnce(
      result({ practice_id: 8, status: "on_process" }),
    );
    const submit = confirm();
    fireEvent.click(submit);
    fireEvent.click(submit);
    await waitFor(() => expect(mocks.started).toHaveBeenCalledTimes(1));
    expect(mocks.request).toHaveBeenCalledTimes(2);
    expect(mocks.request).toHaveBeenLastCalledWith(path, {
      method: "POST",
      body: JSON.stringify({ review_key: review.review_key }),
    });
  });

  it("requires reload if the session changed after review", async () => {
    draw();
    fireEvent.click(await begin());
    mocks.session.mockReturnValue(null);
    fireEvent.click(confirm());
    expect(await screen.findByRole("alert")).toHaveTextContent("Sesi berubah");
    expect(mocks.request).toHaveBeenCalledTimes(1);
  });

  it("does not claim success or retry an uncertain result", async () => {
    draw();
    fireEvent.click(await begin());
    mocks.request.mockRejectedValueOnce(new Error("timeout"));
    fireEvent.click(confirm());
    expect(await screen.findByRole("alert")).toHaveTextContent("Muat ulang");
    expect(mocks.started).not.toHaveBeenCalled();
    expect(mocks.request).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("button")).toBeNull();
  });
});
