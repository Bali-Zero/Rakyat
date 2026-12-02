import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SWRConfig } from "swr";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Practice } from "@/lib/api/crm/crm.types";
import { ApiError } from "@/lib/api/error-handler";
import { FinalDeliveryCard } from "./FinalDeliveryCard";

const requests = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  identity: { sub: "staff-a", epoch: 1 },
}));
vi.mock("@/lib/auth/session-identity", () => ({
  useSessionIdentity: () => requests.identity,
  readSessionIdentity: () => requests.identity,
  isSameIdentity: () => true,
  acceptResponse: () => true,
}));
vi.mock("@/lib/api", () => ({
  api: {
    crm: { getClientCompanies: vi.fn() },
    requestWithCredential: async (
      path: string,
      opts?: { method?: string; body?: string },
    ) => ({
      data:
        opts?.method === "POST"
          ? await requests.post(path, opts.body && JSON.parse(opts.body))
          : await requests.get(path),
      sentSub: "staff-a",
    }),
  },
}));

const base = "/api/crm/practices/12/delivery";
const title = "[Filing name] receipt";
const pdf = (name: string) =>
  new File([name], name, { type: "application/pdf" });

function receipt(names: string[], extras: Record<string, unknown> = {}) {
  const documents = names.map((file_name, i) => ({
    document_id: 41 + i,
    file_name,
  }));
  return {
    key: "document_2",
    label: `${title} · per filing due for this month`,
    condition: null,
    waiver_reason: null,
    document_id: documents[0]?.document_id ?? null,
    file_name: documents[0]?.file_name ?? null,
    documents,
    multi_file: true,
    can_add: documents.length > 0,
    can_repair: false,
    ...extras,
  };
}
const view = (
  names: string[],
  extras: Record<string, unknown> = {},
  slotExtras: Record<string, unknown> = {},
) => ({
  status: "completed",
  delivery_recorded: true,
  needs_titles: false,
  bonus_slot: null,
  bonus_event: "service_delivered",
  slots: [receipt(names, slotExtras)],
  ...extras,
});

function setup(canManage = true) {
  const complete = vi.fn();
  render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <FinalDeliveryCard
        practice={
          {
            id: 12,
            client_id: 19,
            payment_status: "paid",
            can_manage_delivery: canManage,
          } as Practice
        }
        onComplete={complete}
      />
    </SWRConfig>,
  );
  return { complete, user: userEvent.setup() };
}
const fileList = () => screen.findByRole("list", { name: `Files in ${title}` });

describe("A delivery slot that holds several files", () => {
  beforeEach(() => vi.resetAllMocks());

  it("adds a file to a filled slot of a completed practice and keeps the first", async () => {
    requests.get.mockResolvedValue(view(["a.pdf"]));
    requests.post.mockResolvedValueOnce(view(["a.pdf", "b.pdf"]));
    const { user } = setup();
    const input = await screen.findByLabelText(`Add file to ${title}`);
    expect(input).toHaveAttribute("multiple");
    expect(screen.getByText("Click to add files")).toBeInTheDocument();
    expect(screen.queryByText("Click to replace")).toBeNull();
    await user.upload(input, pdf("b.pdf"));
    expect(await screen.findByText("2 files saved")).toBeVisible();
    expect(requests.post.mock.calls[0][0]).toBe(`${base}/slots/document_2`);
    const list = within(await fileList());
    expect(list.getByText("a.pdf")).toBeVisible();
    expect(list.getByText("b.pdf")).toBeVisible();
  });

  it("sends every chosen file, one at a time, and completes once", async () => {
    requests.get.mockResolvedValue(
      view([], { status: "on_process", delivery_recorded: false }),
    );
    requests.post
      .mockResolvedValueOnce(view(["a.pdf"]))
      .mockResolvedValueOnce(view(["a.pdf", "b.pdf"]));
    const { user, complete } = setup();
    await user.upload(await screen.findByLabelText(`Upload ${title}`), [
      pdf("a.pdf"),
      pdf("b.pdf"),
    ]);
    expect(await screen.findByText("2 files saved")).toBeVisible();
    expect(
      requests.post.mock.calls.map(([path, body]) => [path, body.file_name]),
    ).toEqual([
      [`${base}/slots/document_2`, "a.pdf"],
      [`${base}/slots/document_2`, "b.pdf"],
    ]);
    expect(complete).toHaveBeenCalledOnce();
  });

  it("restores the first file through repair and adds the rest", async () => {
    requests.get.mockResolvedValue(view([], {}, { can_repair: true }));
    requests.post
      .mockResolvedValueOnce(view(["a.pdf"]))
      .mockResolvedValueOnce(view(["a.pdf", "b.pdf"]));
    const { user } = setup();
    await user.upload(await screen.findByLabelText(`Upload ${title}`), [
      pdf("a.pdf"),
      pdf("b.pdf"),
    ]);
    await waitFor(() => expect(requests.post).toHaveBeenCalledTimes(2));
    expect(requests.post.mock.calls.map(([path]) => path)).toEqual([
      `${base}/slots/document_2/repair`,
      `${base}/slots/document_2`,
    ]);
  });

  it("says how many files were saved when a later one is refused", async () => {
    requests.get
      .mockResolvedValueOnce(view(["x.pdf"]))
      .mockResolvedValue(view(["x.pdf", "a.pdf"]));
    requests.post
      .mockResolvedValueOnce(view(["x.pdf", "a.pdf"]))
      .mockRejectedValueOnce(
        new ApiError("This file belongs to another output.", 409),
      );
    const { user } = setup();
    await user.upload(await screen.findByLabelText(`Add file to ${title}`), [
      pdf("a.pdf"),
      pdf("b.pdf"),
      pdf("c.pdf"),
    ]);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "1 of 3 files saved. b.pdf: This file belongs to another output.",
    );
    expect(requests.post).toHaveBeenCalledTimes(2);
    expect(await screen.findByText("2 files saved")).toBeVisible();
  });

  it("sends nothing when one of the chosen files is too large", async () => {
    requests.get.mockResolvedValue(view(["a.pdf"]));
    const { user } = setup();
    const large = pdf("big.pdf");
    Object.defineProperty(large, "size", { value: 3 * 1024 * 1024 + 1 });
    await user.upload(await screen.findByLabelText(`Add file to ${title}`), [
      pdf("b.pdf"),
      large,
    ]);
    expect(await screen.findByRole("alert")).toHaveTextContent("up to 3 MB");
    expect(requests.post).not.toHaveBeenCalled();
  });

  it("removes one file only after confirmation", async () => {
    requests.get.mockResolvedValue(view(["a.pdf", "b.pdf"]));
    requests.post.mockResolvedValueOnce(view(["a.pdf"]));
    const { user } = setup();
    await user.click(
      await screen.findByRole("button", { name: "Remove b.pdf" }),
    );
    await user.click(screen.getByRole("button", { name: "Keep b.pdf" }));
    expect(requests.post).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Remove b.pdf" }));
    await user.click(
      screen.getByRole("button", { name: "Confirm removal of b.pdf" }),
    );
    expect(await screen.findByText("File removed.")).toBeVisible();
    expect(requests.post).toHaveBeenCalledExactlyOnceWith(
      `${base}/slots/document_2/remove`,
      { document_id: 42 },
    );
    expect(within(await fileList()).queryByText("b.pdf")).toBeNull();
  });

  it("shows the files to a viewer without add or remove", async () => {
    requests.get.mockResolvedValue(view(["a.pdf", "b.pdf"]));
    setup(false);
    expect(within(await fileList()).getByText("b.pdf")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Remove/ })).toBeNull();
    expect(screen.queryByLabelText(/Add file|Upload|Replace/)).toBeNull();
  });

  it("keeps a single-file slot on replace, with one file per upload", async () => {
    const visa = receipt(["visa.pdf"], {
      key: "electronic_visa",
      label: "Electronic Visa",
      multi_file: false,
      can_add: false,
    });
    const open = {
      ...view([]),
      status: "on_process",
      bonus_slot: "electronic_visa",
      bonus_event: "electronic_visa_issued",
      slots: [visa],
    };
    requests.get.mockResolvedValue(open);
    setup();
    const input = await screen.findByLabelText("Replace E-visa");
    expect(input).not.toHaveAttribute("multiple");
    expect(screen.getByText("Click to replace")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: /^Files in/ })).toBeNull();
  });
});
