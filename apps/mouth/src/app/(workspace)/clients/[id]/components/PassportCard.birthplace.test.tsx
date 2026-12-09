/**
 * Progressive birthplace on the client page: Extract answers from the MRZ at
 * once; when the answer carries birthplace_pending and the client has no
 * birthplace, a second read-only call proposes a value ("Passport reads: …")
 * that is written only when a human clicks Save.
 * Synthetic data only; jsdom, backend mocked.
 */
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ClientDocument } from "@/lib/api/crm/crm.types";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { PassportCard } from "./PassportCard";

vi.mock("@/lib/api", () => ({
  api: {
    crm: {
      extractPassportForClient: vi.fn(),
      extractPassportBirthplace: vi.fn(),
      updateClient: vi.fn(),
    },
    getProfile: vi.fn(),
    post: vi.fn(),
    request: vi.fn(),
  },
}));
vi.mock("sonner", () => ({
  toast: Object.assign(vi.fn(), {
    success: vi.fn(),
    warning: vi.fn(),
    error: vi.fn(),
    dismiss: vi.fn(),
  }),
}));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn(), debug: vi.fn() },
}));

const CLIENT_ID = 4242;
const FAST = { success: true, passport_number: "L898902C3" };

const docs = [
  {
    id: 501,
    client_id: CLIENT_ID,
    document_type: "passport",
    document_category: "personal",
    file_name: "Passport",
    status: "processing",
    file_id: "portal-file-abc",
    file_url: "https://storage.example.test/portal-file-abc",
  },
] as unknown as ClientDocument[];

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const onRefresh = vi.fn().mockResolvedValue(undefined);

function renderCard(birthplace?: string) {
  return render(
    <PassportCard
      client={
        {
          id: CLIENT_ID,
          full_name: "ANNA MARIA ERIKSSON",
          passport_number: "L898902C3",
          birthplace,
        } as never
      }
      documents={docs}
      formatDate={(v) => v}
      onRefresh={onRefresh}
      clientId={CLIENT_ID}
    />,
  );
}

async function extract(times = 1) {
  fireEvent.click(screen.getByRole("button", { name: /Extract/ }));
  await waitFor(() =>
    expect(api.crm.extractPassportForClient).toHaveBeenCalledTimes(times),
  );
}

const PENDING = { ...FAST, birthplace_pending: true } as never;

async function settleSecondCall() {
  await waitFor(() =>
    expect(api.crm.extractPassportBirthplace).toHaveBeenCalled(),
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.getProfile).mockResolvedValue({
    email: "staff@example.test",
  } as never);
  vi.mocked(api.crm.updateClient).mockResolvedValue({} as never);
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      blob: async () => new Blob(["synthetic"], { type: "image/jpeg" }),
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("PassportCard — progressive birthplace", () => {
  it("GUILT: pending proposes the value, writes nothing until Save", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(PENDING);
    const slow = deferred<unknown>();
    vi.mocked(api.crm.extractPassportBirthplace).mockReturnValue(
      slow.promise as never,
    );
    renderCard();
    await extract();

    await waitFor(() =>
      expect(api.crm.extractPassportBirthplace).toHaveBeenCalledTimes(1),
    );
    const call = vi.mocked(api.crm.extractPassportBirthplace).mock.calls[0];
    expect(call).toHaveLength(2);
    expect(call[0]).toBeTruthy();
    expect(call[1]).toBe("image/jpeg");
    expect(await screen.findByText("Reading birthplace…")).toBeInTheDocument();

    await act(async () => {
      slow.resolve({ success: true, birthplace: "ZENITH", message: null });
    });
    expect(
      await screen.findByText(/Passport reads: ZENITH/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Save birthplace" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Reading birthplace…")).not.toBeInTheDocument();
    expect(api.crm.updateClient).not.toHaveBeenCalled();
  });

  it("GUILT: Save writes the proposal once and refreshes", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(PENDING);
    vi.mocked(api.crm.extractPassportBirthplace).mockResolvedValue({
      success: true,
      birthplace: "ZENITH",
      message: null,
    });
    renderCard();
    await extract();
    fireEvent.click(
      await screen.findByRole("button", { name: "Save birthplace" }),
    );
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Birthplace saved"),
    );
    expect(api.getProfile).toHaveBeenCalledTimes(1);
    expect(api.crm.updateClient).toHaveBeenCalledTimes(1);
    expect(api.crm.updateClient).toHaveBeenCalledWith(
      CLIENT_ID,
      { birthplace: "ZENITH" },
      "staff@example.test",
    );
    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(2));
    expect(screen.queryByText(/Passport reads/)).not.toBeInTheDocument();
  });

  it("GUILT: a failed Save toasts and keeps the proposal", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(PENDING);
    vi.mocked(api.crm.extractPassportBirthplace).mockResolvedValue({
      success: true,
      birthplace: "ZENITH",
      message: null,
    });
    vi.mocked(api.crm.updateClient).mockRejectedValue(new Error("boom"));
    renderCard();
    await extract();
    fireEvent.click(
      await screen.findByRole("button", { name: "Save birthplace" }),
    );
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("Could not save the birthplace"),
    );
    expect(screen.getByText(/Passport reads: ZENITH/)).toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Save birthplace" }),
      ).toBeEnabled(),
    );
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it("INNOCENCE: no pending flag, no second call", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(
      FAST as never,
    );
    renderCard();
    await extract();
    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    expect(api.crm.extractPassportBirthplace).not.toHaveBeenCalled();
  });

  it("INNOCENCE: a client that already has a birthplace is not read again", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(PENDING);
    renderCard("UTO");
    await extract();
    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    expect(api.crm.extractPassportBirthplace).not.toHaveBeenCalled();
    expect(screen.getByText("UTO")).toBeInTheDocument();
  });

  it("INNOCENCE: a second Extract drops the answer of the first birthplace call", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(PENDING);
    const first = deferred<unknown>();
    const second = deferred<unknown>();
    vi.mocked(api.crm.extractPassportBirthplace)
      .mockReturnValueOnce(first.promise as never)
      .mockReturnValueOnce(second.promise as never);
    renderCard();
    await extract(1);
    await waitFor(() =>
      expect(api.crm.extractPassportBirthplace).toHaveBeenCalledTimes(1),
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Extract/ })).toBeEnabled(),
    );
    await extract(2);
    await waitFor(() =>
      expect(api.crm.extractPassportBirthplace).toHaveBeenCalledTimes(2),
    );

    await act(async () => {
      first.resolve({ success: true, birthplace: "STALE", message: null });
    });
    expect(screen.queryByText(/STALE/)).not.toBeInTheDocument();
    expect(screen.getByText("Reading birthplace…")).toBeInTheDocument();

    await act(async () => {
      second.resolve({ success: true, birthplace: "ZENITH", message: null });
    });
    expect(
      await screen.findByText(/Passport reads: ZENITH/),
    ).toBeInTheDocument();
  });

  it("INNOCENCE: a failed or unsuccessful second call is silent", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(PENDING);
    vi.mocked(api.crm.extractPassportBirthplace).mockRejectedValue(
      new Error("boom"),
    );
    renderCard();
    await extract();
    await settleSecondCall();
    await waitFor(() =>
      expect(screen.queryByText("Reading birthplace…")).not.toBeInTheDocument(),
    );
    expect(toast.error).not.toHaveBeenCalled();
    expect(screen.queryByText(/Passport reads/)).not.toBeInTheDocument();
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it("INNOCENCE: unmounting during the MRZ call starts no birthplace call", async () => {
    const mrz = deferred<unknown>();
    vi.mocked(api.crm.extractPassportForClient).mockReturnValue(
      mrz.promise as never,
    );
    const view = renderCard();
    await extract();
    view.unmount();
    await act(async () => {
      mrz.resolve(PENDING);
    });
    expect(api.crm.extractPassportBirthplace).not.toHaveBeenCalled();
  });

  it("INNOCENCE: unmounting during the birthplace call ignores its answer", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(PENDING);
    const slow = deferred<unknown>();
    vi.mocked(api.crm.extractPassportBirthplace).mockReturnValue(
      slow.promise as never,
    );
    const view = renderCard();
    await extract();
    await waitFor(() =>
      expect(api.crm.extractPassportBirthplace).toHaveBeenCalledTimes(1),
    );
    view.unmount();
    await act(async () => {
      slow.resolve({ success: true, birthplace: "ZENITH", message: null });
    });
    expect(api.crm.updateClient).not.toHaveBeenCalled();
    expect(toast.error).not.toHaveBeenCalled();
  });

  it("GUILT: deleting the passport clears a shown proposal", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(PENDING);
    vi.mocked(api.crm.extractPassportBirthplace).mockResolvedValue({
      success: true,
      birthplace: "ZENITH",
      message: null,
    });
    vi.mocked(api.request).mockResolvedValue({} as never);
    renderCard();
    await extract();
    expect(
      await screen.findByText(/Passport reads: ZENITH/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Delete passport" }));
    const opts = vi.mocked(toast).mock.calls[0][1] as unknown as {
      action: { onClick: () => void };
    };
    await act(async () => opts.action.onClick());
    await waitFor(() =>
      expect(screen.queryByText(/Passport reads/)).not.toBeInTheDocument(),
    );
  });

  it("GUILT: uploading a new passport clears a shown proposal", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(PENDING);
    vi.mocked(api.crm.extractPassportBirthplace).mockResolvedValue({
      success: true,
      birthplace: "ZENITH",
      message: null,
    });
    vi.mocked(api.post).mockResolvedValue({ success: false } as never);
    renderCard();
    await extract();
    expect(
      await screen.findByText(/Passport reads: ZENITH/),
    ).toBeInTheDocument();
    const input = screen.getByLabelText("Upload passport");
    await act(async () => {
      fireEvent.change(input, {
        target: {
          files: [new File(["x"], "p.jpg", { type: "image/jpeg" })],
        },
      });
    });
    await waitFor(() =>
      expect(screen.queryByText(/Passport reads/)).not.toBeInTheDocument(),
    );
  });

  it("INNOCENCE: an older answer never shows when the newer read fails", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(PENDING);
    const first = deferred<unknown>();
    const second = deferred<unknown>();
    vi.mocked(api.crm.extractPassportBirthplace)
      .mockReturnValueOnce(first.promise as never)
      .mockReturnValueOnce(second.promise as never);
    renderCard();
    await extract(1);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Extract/ })).toBeEnabled(),
    );
    await extract(2);
    await waitFor(() =>
      expect(api.crm.extractPassportBirthplace).toHaveBeenCalledTimes(2),
    );

    await act(async () => {
      first.resolve({ success: true, birthplace: "STALE", message: null });
    });
    await act(async () => {
      second.reject(new Error("Pro down"));
    });

    await waitFor(() =>
      expect(screen.queryByText("Reading birthplace…")).not.toBeInTheDocument(),
    );
    expect(screen.queryByText(/STALE/)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Save birthplace" }),
    ).toBeNull();
  });

  it("INNOCENCE: a read still running when the passport is deleted never shows its answer", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(PENDING);
    const slow = deferred<unknown>();
    vi.mocked(api.crm.extractPassportBirthplace).mockReturnValue(
      slow.promise as never,
    );
    vi.mocked(api.request).mockResolvedValue({} as never);
    renderCard();
    await extract();
    await settleSecondCall();
    expect(screen.getByText("Reading birthplace…")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Delete passport" }));
    const opts = vi.mocked(toast).mock.calls[0][1] as unknown as {
      action: { onClick: () => void };
    };
    await act(async () => opts.action.onClick());
    await waitFor(() =>
      expect(screen.queryByText("Reading birthplace…")).not.toBeInTheDocument(),
    );

    await act(async () => {
      slow.resolve({ success: true, birthplace: "STALE", message: null });
    });

    expect(screen.queryByText(/STALE/)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Save birthplace" }),
    ).toBeNull();
  });
});
