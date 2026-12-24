import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "@/lib/api/error-handler";
import NewClientPage from "./page";

// --- module mocks -----------------------------------------------------------
const {
  push,
  getProfile,
  createClient,
  uploadClientAvatar,
  uploadDocumentBase64,
  toastError,
  scanProps,
} = vi.hoisted(() => ({
  scanProps: {
    current: null as null | { onBirthplaceRead?: (b: string) => void },
  },
  push: vi.fn(),
  getProfile: vi.fn(),
  createClient: vi.fn(),
  uploadClientAvatar: vi.fn(),
  uploadDocumentBase64: vi.fn(),
  toastError: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
}));

vi.mock("@/lib/api", () => ({
  api: {
    getProfile,
    crm: { createClient, uploadClientAvatar, uploadDocumentBase64 },
  },
}));

vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn(), debug: vi.fn() },
}));

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ error: toastError, success: vi.fn() }),
}));

vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => ({ options: [] }),
}));

// The scan mock hands back what the real section would after "Apply
// selected": the confirmed fields, the base64 file and its mime type.
vi.mock("./components/PassportScanSection", () => ({
  default: (props: {
    onFieldsConfirmed: (
      fields: Record<string, unknown>,
      file: string,
      mimeType: string,
    ) => void;
    onBirthplaceRead?: (birthplace: string) => void;
  }) => (
    <div
      data-testid="passport-scan-mock"
      ref={() => {
        scanProps.current = props;
      }}
    >
      <button
        type="button"
        onClick={() =>
          props.onFieldsConfirmed(
            { full_name: "Scan Client" },
            "JVBERi0xLjQ=",
            "application/pdf",
          )
        }
      >
        mock apply pdf scan
      </button>
      <button
        type="button"
        onClick={() =>
          props.onFieldsConfirmed(
            { full_name: "Scan Client" },
            "/9j/4AAQ",
            "image/jpeg",
          )
        }
      >
        mock apply jpg scan
      </button>
    </div>
  ),
}));

// The real cropper needs a canvas; the contract under test is that a BLOB (not
// a base64 data: URI) reaches the upload endpoint.
vi.mock("@/lib/utils/imageResize", () => ({
  cropToSquareBlob: vi
    .fn()
    .mockResolvedValue(new Blob(["fake-jpeg-bytes"], { type: "image/jpeg" })),
}));

/** The create payload (1st arg) sent to api.crm.createClient. */
function createPayload(): Record<string, unknown> {
  const call = createClient.mock.calls[createClient.mock.calls.length - 1];
  return (call?.[0] ?? {}) as Record<string, unknown>;
}

/** Open the manual form (the page opens on a scan-vs-manual chooser). */
async function openManualForm(): Promise<void> {
  render(<NewClientPage />);
  await userEvent.click(screen.getByRole("button", { name: /manual entry/i }));
}

async function fillNameAndSubmit(): Promise<void> {
  // The form's labels are not associated to their controls (no htmlFor/id), so
  // getByLabelText can't reach the input — select by its name attribute.
  const name = document.querySelector<HTMLInputElement>(
    'input[name="full_name"]',
  );
  if (!name) throw new Error("full_name input not rendered");
  await userEvent.type(name, "Test Client");
  // The form is a 3-section wizard; Create Client lives in the last one.
  await userEvent.click(screen.getByRole("button", { name: /crm settings/i }));
  await userEvent.click(screen.getByRole("button", { name: /create client/i }));
  await waitFor(() => expect(createClient).toHaveBeenCalled());
}

async function attachPhoto(): Promise<void> {
  const file = new File(["img-bytes"], "photo.png", { type: "image/png" });
  await userEvent.upload(screen.getByLabelText(/upload client photo/i), file);
}

describe("NewClientPage — avatar never travels as a data: URI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getProfile.mockResolvedValue({ email: "surya@balizero.com" });
    createClient.mockResolvedValue({ id: 4242 });
    uploadClientAvatar.mockResolvedValue({
      avatar_url: "https://cdn.example.com/client-avatar/4242/abcd1234.jpg",
    });
    // jsdom has no object-URL implementation.
    global.URL.createObjectURL = vi.fn(() => "blob:preview");
    global.URL.revokeObjectURL = vi.fn();
  });

  it("never puts avatar_url in the create payload, even with a photo attached", async () => {
    await openManualForm();
    await attachPhoto();
    await fillNameAndSubmit();

    // THE invariant: inline base64 in avatar_url is what poisoned 19 of 1744
    // rows — the backend rejects it and a persisted one blocks every later edit.
    const payload = createPayload();
    expect(payload).not.toHaveProperty("avatar_url");
    expect(JSON.stringify(payload)).not.toContain("data:");
    expect(payload).toHaveProperty("full_name", "Test Client");
  });

  it("uploads the photo as bytes AFTER the client exists, with the new id", async () => {
    await openManualForm();
    await attachPhoto();
    await fillNameAndSubmit();

    await waitFor(() => expect(uploadClientAvatar).toHaveBeenCalled());
    const [clientId, file] = uploadClientAvatar.mock.calls[0];
    expect(clientId).toBe(4242); // the id createClient returned
    expect(file).toBeInstanceOf(File); // bytes, not a base64 string
  });

  it("does not call the avatar upload when no photo was attached", async () => {
    await openManualForm();
    await fillNameAndSubmit();

    expect(uploadClientAvatar).not.toHaveBeenCalled();
  });

  it("keeps the created client when the avatar upload fails", async () => {
    uploadClientAvatar.mockRejectedValue(new Error("Tigris down"));

    await openManualForm();
    await attachPhoto();
    await fillNameAndSubmit();

    // The client exists; losing the photo must not lose the client.
    await waitFor(() => expect(push).toHaveBeenCalledWith("/clients/4242"));
    expect(toastError).toHaveBeenCalled();
  });

  it("drops the photo when removed before submit", async () => {
    await openManualForm();
    await attachPhoto();
    await userEvent.click(
      screen.getByRole("button", { name: /remove avatar/i }),
    );
    await fillNameAndSubmit();

    expect(uploadClientAvatar).not.toHaveBeenCalled();
    expect(createPayload()).not.toHaveProperty("avatar_url");
  });
});

/**
 * Reported 24 Sep and 30 Sep 2026: Create Client showed "[object Object]" and
 * staff had to ask who already held the client. The 409 body names and ids
 * the existing record; the form now shows and links it.
 */
describe("NewClientPage — duplicate phone names the existing client", () => {
  const duplicateBody = {
    detail: {
      error: "duplicate_phone",
      message: "A client with this phone already exists.",
      existing_client_id: 40123,
      existing_full_name: "Existing Person",
      existing_assigned_to: "ari.firda@balizero.com",
    },
  };

  /** The shape client.ts throws today: an Error whose data is the body. */
  function apiError(message: string, statusCode: number, data: unknown) {
    return Object.assign(new Error(message), {
      name: "ApiError",
      statusCode,
      data,
    });
  }

  beforeEach(() => {
    vi.clearAllMocks();
    getProfile.mockResolvedValue({ email: "surya@balizero.com" });
  });

  it("GUILT: a 409 duplicate_phone links to the existing client, even when the message is [object Object]", async () => {
    createClient.mockRejectedValue(
      apiError("[object Object]", 409, duplicateBody),
    );
    await openManualForm();
    await fillNameAndSubmit();

    const link = await screen.findByRole("link", {
      name: /open existing client #40123 · existing person/i,
    });
    expect(link.getAttribute("href")).toBe("/clients/40123");
    expect(
      screen.getByText(/A client with this phone already exists\./),
    ).toBeTruthy();
    expect(
      screen.getByText(/assigned to ari\.firda@balizero\.com/),
    ).toBeTruthy();
    expect(screen.queryByText("[object Object]")).toBeNull();
    expect(push).not.toHaveBeenCalled();
  });

  it("INNOCENCE: another error shows its message and no existing-client link", async () => {
    createClient.mockRejectedValue(
      apiError("Internal server error", 500, {
        detail: "Internal server error",
      }),
    );
    await openManualForm();
    await fillNameAndSubmit();

    expect(await screen.findByText("Internal server error")).toBeTruthy();
    expect(
      screen.queryByRole("link", { name: /open existing client/i }),
    ).toBeNull();
  });
});

describe("NewClientPage — a scanned passport is saved in its own format", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getProfile.mockResolvedValue({ email: "surya@balizero.com" });
    createClient.mockResolvedValue({ id: 4242 });
    uploadDocumentBase64.mockResolvedValue({ id: 1 });
  });

  async function scanAndSubmit(button: RegExp): Promise<void> {
    render(<NewClientPage />);
    await userEvent.click(
      screen.getByRole("button", { name: /scan passport/i }),
    );
    await userEvent.click(screen.getByRole("button", { name: button }));
    await userEvent.click(
      screen.getByRole("button", { name: /crm settings/i }),
    );
    await userEvent.click(
      screen.getByRole("button", { name: /create client/i }),
    );
    // uploadPassportWithRetry waits 2 s before its first attempt.
    await waitFor(() => expect(uploadDocumentBase64).toHaveBeenCalled(), {
      timeout: 5000,
    });
  }

  it("GUILT: a PDF scan is uploaded as .pdf with mime application/pdf", async () => {
    await scanAndSubmit(/mock apply pdf scan/i);
    const [clientId, payload] = uploadDocumentBase64.mock.calls[0];
    expect(clientId).toBe(4242);
    expect(payload.file_name).toMatch(/\.pdf$/);
    expect(payload.mime_type).toBe("application/pdf");
    expect(payload.document_type).toBe("passport");
  });

  it("INNOCENCE: a photo scan keeps the .jpg name", async () => {
    await scanAndSubmit(/mock apply jpg scan/i);
    const [, payload] = uploadDocumentBase64.mock.calls[0];
    expect(payload.file_name).toMatch(/\.jpg$/);
    expect(payload.document_type).toBe("passport");
  });
});

/**
 * The scan is sent up to three times (2, 4 and 8 s apart) because Drive may not
 * be ready right after the creation. A refusal of the scan itself used to be
 * sent three times too, and staff never read why it was refused.
 */
describe("NewClientPage — a passport scan that is refused or not stored", () => {
  const GENERIC =
    "Client created but passport scan could not be uploaded. You can upload it later from the client page.";
  const badDate = () =>
    new ApiError("expiry_date must be a valid YYYY-MM-DD date", 422, {});

  beforeEach(() => {
    vi.clearAllMocks();
    uploadDocumentBase64.mockReset();
    getProfile.mockResolvedValue({ email: "staff@example.test" });
    createClient.mockResolvedValue({ id: 4242 });
    // The page waits 2, 4 and 8 s: createWithScan moves the clock, not the test.
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  async function createWithScan(): Promise<void> {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<NewClientPage />);
    await user.click(screen.getByRole("button", { name: /scan passport/i }));
    await user.click(
      screen.getByRole("button", { name: /mock apply jpg scan/i }),
    );
    await user.click(screen.getByRole("button", { name: /crm settings/i }));
    await user.click(screen.getByRole("button", { name: /create client/i }));
    await act(() => vi.advanceTimersByTimeAsync(15_000));
    expect(push).toHaveBeenCalledWith("/clients/4242");
    expect(createClient).toHaveBeenCalledTimes(1);
  }

  it("GUILT: a refused scan is sent once and staff read the reason", async () => {
    uploadDocumentBase64.mockRejectedValue(badDate());
    await createWithScan();
    expect(uploadDocumentBase64).toHaveBeenCalledTimes(1);
    expect(toastError).toHaveBeenCalledTimes(1);
    expect(toastError).toHaveBeenCalledWith(
      "Passport upload failed",
      "Client created, but the passport scan was not saved: expiry_date must be a valid YYYY-MM-DD date. You can upload it later from the client page.",
    );
  });

  it("a refusal without a readable reason keeps the general text", async () => {
    uploadDocumentBase64.mockRejectedValue(new ApiError("HTTP 413", 413, {}));
    await createWithScan();
    expect(uploadDocumentBase64).toHaveBeenCalledTimes(1);
    expect(toastError).toHaveBeenCalledWith("Passport upload failed", GENERIC);
  });

  it("GUILT: 'Duplicate file' after a lost answer means the scan is saved", async () => {
    uploadDocumentBase64
      .mockRejectedValueOnce(new Error("Request timeout"))
      .mockRejectedValue(
        new ApiError(
          "Duplicate file: this client already has the same document (document id 7). Nothing was uploaded.",
          409,
          {},
        ),
      );
    await createWithScan();
    expect(uploadDocumentBase64).toHaveBeenCalledTimes(2);
    expect(toastError).not.toHaveBeenCalled();
  });

  it.each([
    ["Drive not ready (409)", "Cannot verify Drive destination", 409],
    ["a server error (500)", "Failed to upload to drive", 500],
    ["too many requests (429)", "Too many requests", 429],
    ["a slow request (408)", "Request timeout", 408],
  ])("INNOCENCE: %s is tried again", async (_name, message, status) => {
    uploadDocumentBase64
      .mockRejectedValueOnce(new ApiError(message, status, {}))
      .mockRejectedValueOnce(new ApiError(message, status, {}))
      .mockResolvedValue({ success: true });
    await createWithScan();
    expect(uploadDocumentBase64).toHaveBeenCalledTimes(3);
    expect(toastError).not.toHaveBeenCalled();
  });

  it("INNOCENCE: no answer three times gives the general text", async () => {
    uploadDocumentBase64.mockRejectedValue(new TypeError("Failed to fetch"));
    await createWithScan();
    expect(uploadDocumentBase64).toHaveBeenCalledTimes(3);
    expect(toastError).toHaveBeenCalledTimes(1);
    expect(toastError).toHaveBeenCalledWith("Passport upload failed", GENERIC);
  });
});

describe("NewClientPage — the status select offers what the backend accepts", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getProfile.mockResolvedValue({ email: "surya@balizero.com" });
    createClient.mockResolvedValue({ id: 4242 });
  });

  it("GUILT: a client created as prospect reaches the API as prospect", async () => {
    await openManualForm();
    const name = document.querySelector<HTMLInputElement>(
      'input[name="full_name"]',
    );
    if (!name) throw new Error("full_name input not rendered");
    await userEvent.type(name, "Test Client");
    await userEvent.click(
      screen.getByRole("button", { name: /crm settings/i }),
    );
    const status = document.querySelector<HTMLSelectElement>(
      'select[name="status"]',
    );
    if (!status) throw new Error("status select not rendered");
    expect(Array.from(status.options).map((o) => o.value)).toEqual([
      "lead",
      "prospect",
      "active",
      "inactive",
    ]);
    await userEvent.selectOptions(status, "prospect");
    await userEvent.click(
      screen.getByRole("button", { name: /create client/i }),
    );
    await waitFor(() => expect(createClient).toHaveBeenCalled());
    expect(createPayload().status).toBe("prospect");
  });
});

describe("NewClientPage — the birthplace", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getProfile.mockResolvedValue({ email: "staff@example.test" });
    createClient.mockResolvedValue({ id: 4242 });
  });

  const birthplaceInput = () =>
    document.querySelector<HTMLInputElement>('input[name="birthplace"]');

  async function openPersonal(): Promise<void> {
    await userEvent.click(
      screen.getByRole("button", { name: "Personal Details" }),
    );
  }

  it("GUILT: a typed birthplace reaches the create payload", async () => {
    await openManualForm();
    await userEvent.type(
      document.querySelector<HTMLInputElement>('input[name="full_name"]')!,
      "Test Client",
    );
    await openPersonal();
    await userEvent.type(birthplaceInput()!, "Stockholm");
    await userEvent.click(screen.getByRole("button", { name: "CRM Settings" }));
    await userEvent.click(
      screen.getByRole("button", { name: /create client/i }),
    );
    await waitFor(() => expect(createClient).toHaveBeenCalled());
    expect(createPayload().birthplace).toBe("Stockholm");
  });

  it("GUILT: a birthplace read after Apply fills the empty field", async () => {
    render(<NewClientPage />);
    await userEvent.click(
      screen.getByRole("button", { name: /scan passport/i }),
    );
    await userEvent.click(
      screen.getByRole("button", { name: /mock apply jpg scan/i }),
    );
    act(() => scanProps.current!.onBirthplaceRead!("Utopia"));
    await openPersonal();
    expect(birthplaceInput()!.value).toBe("Utopia");
  });

  it("INNOCENCE: a birthplace the user typed is never overwritten by the late one", async () => {
    render(<NewClientPage />);
    await userEvent.click(
      screen.getByRole("button", { name: /scan passport/i }),
    );
    await userEvent.click(
      screen.getByRole("button", { name: /mock apply jpg scan/i }),
    );
    await openPersonal();
    await userEvent.type(birthplaceInput()!, "Typed Town");
    act(() => scanProps.current!.onBirthplaceRead!("Utopia"));
    expect(birthplaceInput()!.value).toBe("Typed Town");
  });

  it("INNOCENCE: a birthplace the user typed and then cleared is not refilled by the late one", async () => {
    render(<NewClientPage />);
    await userEvent.click(
      screen.getByRole("button", { name: /scan passport/i }),
    );
    await userEvent.click(
      screen.getByRole("button", { name: /mock apply jpg scan/i }),
    );
    await openPersonal();
    await userEvent.type(birthplaceInput()!, "Typed Town");
    await userEvent.clear(birthplaceInput()!);
    act(() => scanProps.current!.onBirthplaceRead!("Utopia"));
    expect(birthplaceInput()!.value).toBe("");
  });
});

/**
 * The API accepts `allow_duplicate_phone: true` for a different person on a
 * number another client already holds (husband and wife, an assistant's
 * phone). The create page used to show the 409 notice with no way forward;
 * "Create anyway" confirms the (phone, whatsapp) pair that was refused.
 */
describe("NewClientPage — 'Create anyway' confirms a shared phone", () => {
  const duplicateBody = {
    detail: {
      error: "duplicate_phone",
      message: "A client with this phone already exists.",
      existing_client_id: 40123,
      existing_full_name: "Existing Person",
      existing_assigned_to: "colleague@example.test",
    },
  };
  const companyBody = {
    detail: {
      error: "possible_duplicate_company_name",
      message: "A company with the same name already exists.",
    },
  };

  function apiError(message: string, statusCode: number, data: unknown) {
    return Object.assign(new Error(message), {
      name: "ApiError",
      statusCode,
      data,
    });
  }
  const phone409 = () => apiError("[object Object]", 409, duplicateBody);

  const input = (name: string) => {
    const el = document.querySelector<HTMLInputElement>(
      `input[name="${name}"]`,
    );
    if (!el) throw new Error(`${name} input not rendered`);
    return el;
  };
  const clickTab = (name: RegExp) =>
    userEvent.click(screen.getByRole("button", { name }));
  const clickCreate = () =>
    userEvent.click(screen.getByRole("button", { name: /create client/i }));
  const createAnyway = () =>
    screen.findByRole("button", { name: /create anyway/i });

  beforeEach(() => {
    vi.clearAllMocks();
    createClient.mockReset(); // an unused ...Once answer must not reach the next test
    getProfile.mockResolvedValue({ email: "staff@example.test" });
  });

  /** Type name + phone and submit from the CRM tab. */
  async function fillPhoneAndSubmit(phone: string): Promise<void> {
    await openManualForm();
    await userEvent.type(input("full_name"), "Test Client");
    await userEvent.type(input("phone"), phone);
    await clickTab(/crm settings/i);
    await clickCreate();
    await waitFor(() => expect(createClient).toHaveBeenCalled());
  }

  it("GUILT: a 409 duplicate_phone offers 'Create anyway'; the first request had no flag", async () => {
    createClient.mockRejectedValue(phone409());
    await fillPhoneAndSubmit("081200000001");

    await createAnyway(); // the button is there, nothing confirmed yet
    expect(
      screen.getByRole("link", { name: /open existing client #40123/i }),
    ).toBeTruthy();
    expect(createClient).toHaveBeenCalledTimes(1);
    expect(createPayload()).not.toHaveProperty("allow_duplicate_phone");
    expect(push).not.toHaveBeenCalled();
  });

  it("'Create anyway' resends the same data with allow_duplicate_phone, then redirects", async () => {
    createClient
      .mockRejectedValueOnce(phone409())
      .mockResolvedValueOnce({ id: 4242 });
    await fillPhoneAndSubmit("081200000001");
    const firstPayload = createPayload();

    await userEvent.click(await createAnyway());

    await waitFor(() => expect(push).toHaveBeenCalledWith("/clients/4242"));
    expect(createClient).toHaveBeenCalledTimes(2);
    const second = createPayload();
    expect(second.allow_duplicate_phone).toBe(true);
    expect(second.phone).toBe(firstPayload.phone);
    expect(second.whatsapp).toBe(firstPayload.whatsapp);
    expect(second.full_name).toBe("Test Client");
  });

  it("changing the phone after the 409 withdraws the consent: no flag on resubmit", async () => {
    createClient
      .mockRejectedValueOnce(phone409())
      .mockResolvedValueOnce({ id: 4242 });
    await fillPhoneAndSubmit("081200000001");
    await createAnyway();

    await clickTab(/basic info/i);
    await userEvent.clear(input("phone"));
    await userEvent.type(input("phone"), "081200000002");
    expect(screen.queryByRole("button", { name: /create anyway/i })).toBeNull();

    await clickTab(/crm settings/i);
    await clickCreate();
    await waitFor(() => expect(createClient).toHaveBeenCalledTimes(2));
    expect(createPayload()).not.toHaveProperty("allow_duplicate_phone");
  });

  it("changing only whatsapp after the 409 also withdraws the consent", async () => {
    createClient
      .mockRejectedValueOnce(phone409())
      .mockResolvedValueOnce({ id: 4242 });
    await fillPhoneAndSubmit("081200000001");
    await createAnyway();

    await clickTab(/basic info/i);
    await userEvent.type(input("whatsapp"), "9"); // appends, so no phone re-sync
    expect(screen.queryByRole("button", { name: /create anyway/i })).toBeNull();

    await clickTab(/crm settings/i);
    await clickCreate();
    await waitFor(() => expect(createClient).toHaveBeenCalledTimes(2));
    expect(createPayload()).not.toHaveProperty("allow_duplicate_phone");
  });

  it("the normal 'Create Client' button never confirms: no flag, the notice returns", async () => {
    createClient.mockRejectedValue(phone409());
    await fillPhoneAndSubmit("081200000001");
    await createAnyway();

    await clickCreate();
    await waitFor(() => expect(createClient).toHaveBeenCalledTimes(2));
    expect(createPayload()).not.toHaveProperty("allow_duplicate_phone");
    // The 409 comes back and so does the notice.
    await createAnyway();
    expect(push).not.toHaveBeenCalled();
  });

  it("after 'Create anyway' and the company-name warning, one submit carries both flags", async () => {
    createClient
      .mockRejectedValueOnce(phone409())
      .mockRejectedValueOnce(apiError("conflict", 409, companyBody))
      .mockResolvedValueOnce({ id: 4242 });
    await openManualForm();
    await userEvent.type(input("full_name"), "Test Client");
    await userEvent.type(input("phone"), "081200000001");
    const clientType = document.querySelector<HTMLSelectElement>(
      'select[name="client_type"]',
    );
    if (!clientType) throw new Error("client_type select not rendered");
    await userEvent.selectOptions(clientType, "company");
    await userEvent.type(input("company_name"), "PT Example Indonesia");
    await clickTab(/crm settings/i);
    await clickCreate();
    await waitFor(() => expect(createClient).toHaveBeenCalledTimes(1));
    expect(createPayload()).not.toHaveProperty("allow_duplicate_phone");

    await userEvent.click(await createAnyway());
    await waitFor(() => expect(createClient).toHaveBeenCalledTimes(2));
    expect(createPayload().allow_duplicate_phone).toBe(true);
    expect(createPayload()).not.toHaveProperty("allow_duplicate_company_name");

    await clickCreate();
    await waitFor(() => expect(push).toHaveBeenCalledWith("/clients/4242"));
    expect(createClient).toHaveBeenCalledTimes(3);
    const third = createPayload();
    expect(third.allow_duplicate_phone).toBe(true);
    expect(third.allow_duplicate_company_name).toBe(true);
  });

  it("while saving, 'Create anyway' is disabled: two quick clicks create one client", async () => {
    let resolveSecond!: (client: { id: number }) => void;
    createClient.mockRejectedValueOnce(phone409()).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSecond = resolve;
        }),
    );
    await fillPhoneAndSubmit("081200000001");

    await userEvent.click(await createAnyway());
    // The notice stays up while the confirmed save is in flight.
    const button = (await createAnyway()) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    await userEvent.click(button); // a disabled button does not fire
    await waitFor(() => expect(createClient).toHaveBeenCalledTimes(2));

    resolveSecond({ id: 4242 });
    await waitFor(() => expect(push).toHaveBeenCalledWith("/clients/4242"));
    expect(createClient).toHaveBeenCalledTimes(2);
  });

  it("one consent creates one client: a second submit after the success carries no flag", async () => {
    createClient
      .mockRejectedValueOnce(phone409())
      .mockResolvedValueOnce({ id: 4242 })
      .mockRejectedValueOnce(phone409());
    await fillPhoneAndSubmit("081200000001");
    await userEvent.click(await createAnyway());
    await waitFor(() => expect(push).toHaveBeenCalledWith("/clients/4242"));

    // The page is still up until the navigation ends: no button to confirm again.
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: /create anyway/i }),
      ).toBeNull(),
    );
    // Nor the refusal as plain red text: the client was created.
    expect(screen.queryByText(duplicateBody.detail.message)).toBeNull();
    await clickCreate();
    await waitFor(() => expect(createClient).toHaveBeenCalledTimes(3));
    expect(createPayload()).not.toHaveProperty("allow_duplicate_phone");
  });

  it("a lost answer ends the consent: the next submit carries no flag", async () => {
    createClient
      .mockRejectedValueOnce(phone409())
      .mockRejectedValueOnce(new Error("Request timeout"))
      .mockRejectedValueOnce(phone409());
    await fillPhoneAndSubmit("081200000001");
    await userEvent.click(await createAnyway());
    await screen.findByText(/request timeout/i);
    expect(createPayload().allow_duplicate_phone).toBe(true);

    await clickCreate();
    await waitFor(() => expect(createClient).toHaveBeenCalledTimes(3));
    expect(createPayload()).not.toHaveProperty("allow_duplicate_phone");
  });

  it.each(["phone", "whatsapp"])(
    "a consent already given ends when the %s changes",
    async (field) => {
      createClient
        .mockRejectedValueOnce(phone409())
        .mockRejectedValueOnce(apiError("conflict", 409, companyBody))
        .mockResolvedValueOnce({ id: 4242 });
      await fillPhoneAndSubmit("081200000001");
      await userEvent.click(await createAnyway());
      // The company-name warning is the one answer the consent outlives.
      await screen.findByText(/same name already exists/i);
      expect(createPayload().allow_duplicate_phone).toBe(true);

      await clickTab(/basic info/i);
      await userEvent.type(input(field), "9");
      await clickTab(/crm settings/i);
      await clickCreate();
      await waitFor(() => expect(createClient).toHaveBeenCalledTimes(3));
      expect(createPayload()).not.toHaveProperty("allow_duplicate_phone");
    },
  );

  it.each(["phone", "whatsapp"])(
    "a %s changed while the request was in flight is not confirmed by 'Create anyway'",
    async (field) => {
      let refuseFirst!: (error: unknown) => void;
      createClient
        .mockImplementationOnce(
          () =>
            new Promise((_, reject) => {
              refuseFirst = reject;
            }),
        )
        .mockResolvedValueOnce({ id: 4242 });
      await fillPhoneAndSubmit("081200000001");
      await clickTab(/basic info/i);
      await userEvent.type(input(field), "9");
      refuseFirst(phone409());

      await userEvent.click(await createAnyway());
      await waitFor(() => expect(createClient).toHaveBeenCalledTimes(2));
      expect(createPayload()).not.toHaveProperty("allow_duplicate_phone");
    },
  );

  it("INNOCENCE: a company-name warning stays readable when the phone changes", async () => {
    createClient.mockRejectedValue(apiError("conflict", 409, companyBody));
    await fillPhoneAndSubmit("081200000001");
    const warning = await screen.findByText(/same name already exists/i);

    await clickTab(/basic info/i);
    await userEvent.type(input("phone"), "9");
    expect(warning.isConnected).toBe(true);
  });
});
