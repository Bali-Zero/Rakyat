import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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
