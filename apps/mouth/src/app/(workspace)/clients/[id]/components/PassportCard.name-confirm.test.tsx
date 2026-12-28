/**
 * A passport whose name is far from the client's: the backend saves nothing and
 * answers name_confirmation_required; the card asks, and only "Save passport data
 * anyway" sends a second call carrying confirmNameMismatch.
 * Synthetic data only; jsdom, backend mocked.
 */
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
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
const RECORD_NAME = "Maria Ivanova";
const PASSPORT_NAME = "Elena Petrova";

const ASK = {
  success: false,
  name_confirmation_required: true,
  name_match: false,
  existing_full_name: RECORD_NAME,
  full_name: PASSPORT_NAME,
  passport_number: "ZZ0000001",
  message: "Confirm to save it anyway.",
} as never;
const SAVED = { success: true, passport_number: "ZZ0000001" } as never;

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
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

const onRefresh = vi.fn().mockResolvedValue(undefined);

function renderCard() {
  return render(
    <PassportCard
      client={
        {
          id: CLIENT_ID,
          full_name: RECORD_NAME,
          passport_number: "L898902C3",
          birthplace: "SOMEWHERE",
        } as never
      }
      documents={docs}
      formatDate={(v) => `shown:${v}`}
      onRefresh={onRefresh}
      clientId={CLIENT_ID}
    />,
  );
}

async function extractAndAsk() {
  fireEvent.click(screen.getByRole("button", { name: /Extract/ }));
  return await screen.findByRole("dialog");
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      blob: async () => new Blob(["synthetic"], { type: "image/jpeg" }),
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("PassportCard — far passport name asks before saving", () => {
  it("opens the dialog with both names and does not refresh", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(ASK);
    renderCard();
    const dialog = await extractAndAsk();

    expect(within(dialog).getByText(RECORD_NAME)).toBeInTheDocument();
    expect(within(dialog).getByText(PASSPORT_NAME)).toBeInTheDocument();
    expect(
      within(dialog).getByText("Name on the client record"),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText("Name read from the passport"),
    ).toBeInTheDocument();
    expect(onRefresh).not.toHaveBeenCalled();
    expect(toast.success).not.toHaveBeenCalled();
    expect(api.crm.extractPassportForClient).toHaveBeenCalledTimes(1);
    expect(api.crm.extractPassportForClient).toHaveBeenCalledWith(
      expect.any(String),
      "image/jpeg",
      CLIENT_ID,
    );
  });

  it("shows the number, birth date and expiry read from the passport", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue({
      ...(ASK as object),
      date_of_birth: "1990-02-03",
      passport_expiry: "2031-04-05",
    } as never);
    renderCard();
    const dialog = await extractAndAsk();

    const valueOf = (label: string) =>
      within(dialog).getByText(label).nextElementSibling;
    expect(valueOf("Passport number")).toHaveTextContent("ZZ0000001");
    expect(valueOf("Date of birth")).toHaveTextContent("shown:1990-02-03");
    expect(valueOf("Expiry date")).toHaveTextContent("shown:2031-04-05");
    expect(onRefresh).not.toHaveBeenCalled();
  });

  it("says Not read for a field the scan did not return", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue({
      ...(ASK as object),
      passport_number: null,
      date_of_birth: null,
      passport_expiry: null,
    } as never);
    renderCard();
    const dialog = await extractAndAsk();

    expect(within(dialog).getAllByText("Not read")).toHaveLength(3);
  });

  it("Cancel closes it with no second call and no refresh", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(ASK);
    renderCard();
    const dialog = await extractAndAsk();

    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(api.crm.extractPassportForClient).toHaveBeenCalledTimes(1);
    expect(onRefresh).not.toHaveBeenCalled();
  });

  it("Save passport data anyway repeats the call with the confirmation, then refreshes", async () => {
    vi.mocked(api.crm.extractPassportForClient)
      .mockResolvedValueOnce(ASK)
      .mockResolvedValueOnce(SAVED);
    renderCard();
    const dialog = await extractAndAsk();

    fireEvent.click(
      within(dialog).getByRole("button", { name: "Save passport data anyway" }),
    );

    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    expect(api.crm.extractPassportForClient).toHaveBeenCalledTimes(2);
    expect(api.crm.extractPassportForClient).toHaveBeenLastCalledWith(
      expect.any(String),
      "image/jpeg",
      CLIENT_ID,
      { confirmNameMismatch: true },
    );
    expect(toast.success).toHaveBeenCalledWith(
      "Passport data extracted!",
      expect.anything(),
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });

  it("a double click on confirm makes one call", async () => {
    const slow = deferred<unknown>();
    vi.mocked(api.crm.extractPassportForClient)
      .mockResolvedValueOnce(ASK)
      .mockReturnValueOnce(slow.promise as never);
    renderCard();
    const dialog = await extractAndAsk();
    const confirm = within(dialog).getByRole("button", {
      name: "Save passport data anyway",
    });

    fireEvent.click(confirm);
    fireEvent.click(confirm);

    await waitFor(() =>
      expect(api.crm.extractPassportForClient).toHaveBeenCalledTimes(2),
    );
    slow.resolve(SAVED);
    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    expect(api.crm.extractPassportForClient).toHaveBeenCalledTimes(2);
  });

  it("a normal answer never opens the dialog", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue(SAVED);
    renderCard();
    fireEvent.click(screen.getByRole("button", { name: /Extract/ }));

    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(api.crm.extractPassportForClient).toHaveBeenCalledTimes(1);
  });

  it("a saved answer with name_match false and no question shows the warning (near but different name, or an old backend)", async () => {
    vi.mocked(api.crm.extractPassportForClient).mockResolvedValue({
      success: true,
      name_match: false,
    } as never);
    renderCard();
    fireEvent.click(screen.getByRole("button", { name: /Extract/ }));

    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(toast.warning).toHaveBeenCalledWith(
      "Name mismatch",
      expect.anything(),
    );
  });
});
