/**
 * Guard — editing a client's phone to a number another live client owns shows
 * the same 409 duplicate_phone notice as Create Client. Only an explicit
 * "Save anyway" resends the PATCH with allow_duplicate_phone: true.
 */
import { describe, it, expect, vi, beforeEach, beforeAll } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { ApiError } from "@/lib/api/error-handler";
import type { Client } from "@/lib/api/crm/crm.types";
import { EditClientModal } from "./EditClientModal";

const { getProfile, updateClient, uploadClientAvatar } = vi.hoisted(() => ({
  getProfile: vi.fn(),
  updateClient: vi.fn(),
  uploadClientAvatar: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: {
    getProfile,
    crm: { updateClient, uploadClientAvatar },
  },
}));

vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn(), debug: vi.fn() },
}));

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => ({ options: [] }),
}));

vi.mock("@/lib/utils/imageResize", () => ({
  cropToSquareBlob: vi.fn(),
}));

const duplicateBody = {
  detail: {
    error: "duplicate_phone",
    message:
      "A client with this phone already exists. Open the existing record, or resend with allow_duplicate_phone to add a separate person on a shared number.",
    existing_client_id: 40123,
    existing_full_name: "Synthetic Existing Person",
    existing_assigned_to: "owner@example.test",
  },
};

function duplicatePhoneError(): ApiError {
  return new ApiError("[object Object]", 409, duplicateBody);
}

function makeClient(overrides: Partial<Client> = {}): Client {
  return {
    id: 12125,
    uuid: "uuid-12125",
    full_name: "Synthetic Edit Target",
    phone: "+6281100000001",
    whatsapp: "+6281100000001",
    status: "active",
    client_type: "individual",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  } as Client;
}

function renderModal(
  client: Client = makeClient(),
  onSave = vi.fn(),
  onClose = vi.fn(),
) {
  render(<EditClientModal client={client} onClose={onClose} onSave={onSave} />);
  return { onSave, onClose };
}

async function clickSave(): Promise<void> {
  await userEvent.click(screen.getByRole("button", { name: /save changes/i }));
}

describe("EditClientModal — duplicate_phone confirmation", () => {
  const scrollIntoViewMock = vi.fn();

  beforeAll(() => {
    // jsdom does not implement scrollIntoView; the modal guards with `?.`,
    // the focus/scroll tests need a callable stub on the prototype.
    Element.prototype.scrollIntoView = scrollIntoViewMock;
  });

  beforeEach(() => {
    vi.clearAllMocks();
    updateClient.mockReset(); // an unused ...Once answer must not reach the next test
    getProfile.mockResolvedValue({ email: "staff@example.test" });
  });

  it("shows the create-page 409 notice with the existing-client link and no write override", async () => {
    updateClient.mockRejectedValueOnce(duplicatePhoneError());
    const { onSave, onClose } = renderModal();

    await clickSave();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(
      "A client with this phone already exists.",
    );
    expect(alert.textContent).not.toContain("[object Object]");
    const link = screen.getByRole("link", {
      name: /open existing client #40123 · synthetic existing person/i,
    });
    expect(link.getAttribute("href")).toBe("/clients/40123");
    expect(alert.textContent).toContain("assigned to owner@example.test");
    expect(updateClient).toHaveBeenCalledTimes(1);
    expect(updateClient.mock.calls[0][1]).not.toHaveProperty(
      "allow_duplicate_phone",
    );
    expect(onSave).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("resends the update with allow_duplicate_phone: true only when Save anyway is clicked", async () => {
    updateClient
      .mockRejectedValueOnce(duplicatePhoneError())
      .mockResolvedValueOnce({});
    const { onSave, onClose } = renderModal();

    await clickSave();
    await screen.findByRole("alert");
    expect(updateClient).toHaveBeenCalledTimes(1);

    await userEvent.click(screen.getByRole("button", { name: /save anyway/i }));

    await waitFor(() => expect(updateClient).toHaveBeenCalledTimes(2));
    expect(updateClient.mock.calls[1][0]).toBe(12125);
    expect(updateClient.mock.calls[1][1]).toMatchObject({
      phone: "+6281100000001",
      allow_duplicate_phone: true,
    });
    expect(updateClient.mock.calls[1][2]).toBe("staff@example.test");
    expect(onSave).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(toast.success).toHaveBeenCalledWith("Client updated");
  });

  it("Keep editing closes the notice and sends nothing more; one Cancel only", async () => {
    updateClient.mockRejectedValueOnce(duplicatePhoneError());
    const { onSave, onClose } = renderModal();

    await clickSave();
    const alert = await screen.findByRole("alert");

    // The footer's Cancel closes the window: the notice must not have its own.
    expect(screen.getAllByRole("button", { name: /^cancel$/i })).toHaveLength(1);
    await userEvent.click(
      within(alert).getByRole("button", { name: /^keep editing$/i }),
    );

    expect(screen.queryByRole("alert")).toBeNull();
    expect(updateClient).toHaveBeenCalledTimes(1);
    expect(onSave).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("clears the confirmation when the phone is edited, so the next save sends no override", async () => {
    updateClient
      .mockRejectedValueOnce(duplicatePhoneError())
      .mockResolvedValueOnce({});
    renderModal();

    await clickSave();
    await screen.findByRole("alert");

    const phoneInput = screen.getByLabelText(/phone number/i);
    await userEvent.clear(phoneInput);
    await userEvent.type(phoneInput, "81100000009");
    expect(screen.queryByRole("alert")).toBeNull();

    await clickSave();
    await waitFor(() => expect(updateClient).toHaveBeenCalledTimes(2));
    expect(updateClient.mock.calls[1][1]).not.toHaveProperty(
      "allow_duplicate_phone",
    );
  });

  /** Start a save whose answer stays open; returns the function that refuses it. */
  async function saveInFlight(): Promise<() => void> {
    let refuse!: (error: unknown) => void;
    updateClient.mockImplementationOnce(
      () =>
        new Promise((_, reject) => {
          refuse = reject;
        }),
    );
    renderModal();
    await clickSave();
    await waitFor(() => expect(updateClient).toHaveBeenCalledTimes(1));
    return () => refuse(duplicatePhoneError());
  }

  it("a 409 for a number changed while saving gives no notice: the new number is not confirmed", async () => {
    const refuse = await saveInFlight();
    updateClient.mockResolvedValueOnce({});
    await userEvent.type(screen.getByLabelText(/phone number/i), "9");
    refuse();

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Client not saved",
        expect.objectContaining({
          description: expect.stringMatching(/changed while saving/i),
        }),
      ),
    );
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("button", { name: /save anyway/i })).toBeNull();

    await clickSave();
    await waitFor(() => expect(updateClient).toHaveBeenCalledTimes(2));
    expect(updateClient.mock.calls[1][1].phone).toBe("+62811000000019");
    expect(updateClient.mock.calls[1][1]).not.toHaveProperty(
      "allow_duplicate_phone",
    );
  });

  it("INNOCENCE: a number changed and put back while saving keeps the notice", async () => {
    const refuse = await saveInFlight();
    updateClient.mockResolvedValueOnce({});
    await userEvent.type(
      screen.getByLabelText(/phone number/i),
      "9{Backspace}",
    );
    refuse();

    await userEvent.click(
      await screen.findByRole("button", { name: /save anyway/i }),
    );
    await waitFor(() => expect(updateClient).toHaveBeenCalledTimes(2));
    expect(updateClient.mock.calls[1][1]).toMatchObject({
      phone: "+6281100000001",
      allow_duplicate_phone: true,
    });
    expect(toast.error).not.toHaveBeenCalled();
  });

  it("keeps non-duplicate errors on the toast path with no notice", async () => {
    updateClient.mockRejectedValueOnce(
      new ApiError("Internal server error", 500, {
        detail: "Internal server error",
      }),
    );
    const { onSave } = renderModal();

    await clickSave();

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Failed to update",
        expect.objectContaining({ description: "Internal server error" }),
      ),
    );
    expect(screen.queryByRole("alert")).toBeNull();
    expect(updateClient).toHaveBeenCalledTimes(1);
    expect(onSave).not.toHaveBeenCalled();
  });

  it("renders the notice immediately before the footer action buttons in DOM order", async () => {
    updateClient.mockRejectedValueOnce(duplicatePhoneError());
    renderModal();

    await clickSave();
    const alert = await screen.findByRole("alert");
    const noticeWrapper = alert.parentElement!;
    const footer = screen.getByRole("button", { name: /save changes/i })
      .parentElement!;
    // The notice comes after every text field of the form…
    const fields = screen.getAllByRole("textbox");
    expect(fields.length).toBeGreaterThan(0);
    for (const field of fields) {
      expect(
        field.compareDocumentPosition(noticeWrapper) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    }
    // …and is the last thing before the Cancel / Save Changes footer.
    const content = noticeWrapper.parentElement!;
    expect(content.lastElementChild).toBe(noticeWrapper);
    expect(content.nextElementSibling).toBe(footer);
  });

  it("moves keyboard focus to the notice container, not the Save anyway button", async () => {
    updateClient.mockRejectedValueOnce(duplicatePhoneError());
    renderModal();

    await clickSave();
    const alert = await screen.findByRole("alert");

    await waitFor(() =>
      expect(document.activeElement).toBe(alert.parentElement),
    );
    expect(document.activeElement).not.toBe(
      screen.getByRole("button", { name: /save anyway/i }),
    );
  });

  it("scrolls the notice into view when the 409 arrives", async () => {
    updateClient.mockRejectedValueOnce(duplicatePhoneError());
    renderModal();

    await clickSave();
    await screen.findByRole("alert");

    expect(scrollIntoViewMock).toHaveBeenCalledWith({ block: "nearest" });
  });

  it("does not resend the update when Enter is pressed right after the 409", async () => {
    updateClient.mockRejectedValueOnce(duplicatePhoneError());
    renderModal();

    await clickSave();
    const alert = await screen.findByRole("alert");
    await waitFor(() =>
      expect(document.activeElement).toBe(alert.parentElement),
    );

    await userEvent.keyboard("{Enter}");

    expect(updateClient).toHaveBeenCalledTimes(1);
  });
});
