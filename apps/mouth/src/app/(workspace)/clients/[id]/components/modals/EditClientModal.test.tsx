import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { EditClientModal } from "./EditClientModal";
import type { Client } from "@/lib/api/crm/crm.types";

// --- module mocks -----------------------------------------------------------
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
  cropToSquareBlob: vi
    .fn()
    .mockResolvedValue(new Blob(["x"], { type: "image/jpeg" })),
}));

// --- fixtures ---------------------------------------------------------------
function makeClient(overrides: Partial<Client> = {}): Client {
  return {
    id: 12125,
    uuid: "uuid-12125",
    full_name: "Test Client",
    status: "lead",
    client_type: "individual",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  } as Client;
}

const DATA_URI = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAA==";

/** The `updates` object (2nd positional arg) sent to api.crm.updateClient. */
function lastUpdatePayload(): Record<string, unknown> {
  const calls = updateClient.mock.calls;
  const call = calls[calls.length - 1];
  return (call?.[1] ?? {}) as Record<string, unknown>;
}

async function clickSave(): Promise<void> {
  await userEvent.click(screen.getByRole("button", { name: /save changes/i }));
  await waitFor(() => expect(updateClient).toHaveBeenCalled());
}

/** Upload a photo through the file input and wait for the upload to settle. */
async function uploadPhoto(): Promise<void> {
  const file = new File(["img-bytes"], "photo.png", { type: "image/png" });
  await userEvent.upload(screen.getByLabelText(/upload client photo/i), file);
  await waitFor(() => expect(uploadClientAvatar).toHaveBeenCalled());
}

describe("EditClientModal — avatar_url update contract", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getProfile.mockResolvedValue({ email: "surya@balizero.com" });
    updateClient.mockResolvedValue({});
  });

  it("never echoes a legacy data: URI avatar back on save (the #2208 edit-block bug)", async () => {
    render(
      <EditClientModal
        client={makeClient({ avatar_url: DATA_URI })}
        onClose={vi.fn()}
        onSave={vi.fn()}
      />,
    );

    await clickSave();

    const payload = lastUpdatePayload();
    // The data: URI must NOT be forwarded — the backend rejects it and it would
    // block every edit of clients carrying a pre-#2208 base64 avatar.
    expect(payload).not.toHaveProperty("avatar_url");
    // The rest of the edit still goes through.
    expect(payload).toHaveProperty("full_name", "Test Client");
  });

  it("shows the no-photo picture when the photo cannot be read", () => {
    render(
      <EditClientModal
        client={makeClient({ avatar_url: DATA_URI })}
        onClose={vi.fn()}
        onSave={vi.fn()}
      />,
    );

    fireEvent.error(screen.getByAltText("Avatar preview"));

    expect(screen.queryByAltText("Avatar preview")).not.toBeInTheDocument();
    expect(screen.getByAltText("Default Lead")).toBeInTheDocument();
  });

  it("does not send avatar_url when the client has no avatar (nothing changed)", async () => {
    render(
      <EditClientModal
        client={makeClient({ avatar_url: undefined })}
        onClose={vi.fn()}
        onSave={vi.fn()}
      />,
    );

    await clickSave();

    expect(lastUpdatePayload()).not.toHaveProperty("avatar_url");
  });

  it("forwards an empty avatar_url when the user removes a legacy avatar", async () => {
    render(
      <EditClientModal
        client={makeClient({ avatar_url: DATA_URI })}
        onClose={vi.fn()}
        onSave={vi.fn()}
      />,
    );

    // The remove (X) button only renders when an avatar is present.
    await userEvent.click(
      screen.getByRole("button", { name: /remove avatar/i }),
    );
    await clickSave();

    // Clearing is an explicit change → send "" (never the data: URI).
    expect(lastUpdatePayload()).toHaveProperty("avatar_url", "");
  });

  it("does not re-send avatar_url after an upload (the upload endpoint already persisted it)", async () => {
    uploadClientAvatar.mockResolvedValue({
      avatar_url: "https://cdn.example.com/client-avatar/12125/abcd1234.jpg",
    });

    render(
      <EditClientModal
        client={makeClient({ avatar_url: DATA_URI })}
        onClose={vi.fn()}
        onSave={vi.fn()}
      />,
    );

    await uploadPhoto();
    await clickSave();

    // POST /clients/{id}/avatar already wrote the URL to the DB. Re-sending it
    // is redundant and would clobber a concurrently-changed avatar with the
    // value this modal happened to open with.
    expect(lastUpdatePayload()).not.toHaveProperty("avatar_url");
  });

  it("clears the avatar when an upload is removed before saving", async () => {
    uploadClientAvatar.mockResolvedValue({
      avatar_url: "https://cdn.example.com/client-avatar/12125/abcd1234.jpg",
    });

    // Starts with NO avatar: upload (persisted server-side) then remove, so the
    // save must still clear it — a naive diff against the original "" would not.
    render(
      <EditClientModal
        client={makeClient({ avatar_url: undefined })}
        onClose={vi.fn()}
        onSave={vi.fn()}
      />,
    );

    await uploadPhoto();
    await userEvent.click(
      screen.getByRole("button", { name: /remove avatar/i }),
    );
    await clickSave();

    expect(lastUpdatePayload()).toHaveProperty("avatar_url", "");
  });
});

describe("EditClientModal — service_interest is sent as a list", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getProfile.mockResolvedValue({ email: "staff@example.test" });
    updateClient.mockResolvedValue({});
  });

  function renderModal(overrides: Partial<Client> = {}) {
    render(
      <EditClientModal
        client={makeClient(overrides)}
        onClose={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    return screen.getByPlaceholderText(/PT PMA, KITAS, Tax/i);
  }

  it("sends typed text as a one-item list, not a string", async () => {
    const input = renderModal();
    await userEvent.type(input, "voa");

    await clickSave();

    expect(lastUpdatePayload().service_interest).toEqual(["voa"]);
  });

  it("splits comma text into a trimmed list", async () => {
    const input = renderModal();
    await userEvent.type(input, " voa,  kitas ,");

    await clickSave();

    expect(lastUpdatePayload().service_interest).toEqual(["voa", "kitas"]);
  });

  it("omits an empty field, like tags", async () => {
    renderModal();

    await clickSave();

    expect(lastUpdatePayload()).not.toHaveProperty("service_interest");
  });

  it("shows the server list as comma text and saves it back as a list", async () => {
    const input = renderModal({ service_interest: ["voa", "kitas"] });
    expect(input).toHaveValue("voa, kitas");

    await clickSave();

    expect(lastUpdatePayload().service_interest).toEqual(["voa", "kitas"]);
  });

  it("keeps a list after editing the existing value", async () => {
    const input = renderModal({ service_interest: ["voa"] });
    expect(input).toHaveValue("voa");
    await userEvent.type(input, ", kitas");

    await clickSave();

    expect(lastUpdatePayload().service_interest).toEqual(["voa", "kitas"]);
  });
});

describe("EditClientModal — a stored status no write may set", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getProfile.mockResolvedValue({ email: "surya@balizero.com" });
    updateClient.mockResolvedValue({});
  });

  it.each(["completed", "lost"] as const)(
    "GUILT: saving a %s client without touching the status sends no status",
    async (stored) => {
      render(
        <EditClientModal
          client={makeClient({ status: stored })}
          onClose={vi.fn()}
          onSave={vi.fn()}
        />,
      );
      expect(
        screen.getByRole("button", { name: `${stored} (current)` }),
      ).toHaveAttribute("aria-pressed", "true");
      await clickSave();
      expect(lastUpdatePayload()).not.toHaveProperty("status");
      expect(lastUpdatePayload().full_name).toBe("Test Client");
    },
  );

  it.each(["completed", "lost"] as const)(
    "GUILT: re-picking the current %s status still sends no status",
    async (stored) => {
      render(
        <EditClientModal
          client={makeClient({ status: stored })}
          onClose={vi.fn()}
          onSave={vi.fn()}
        />,
      );
      await userEvent.click(
        screen.getByRole("button", { name: `${stored} (current)` }),
      );
      await clickSave();
      expect(lastUpdatePayload()).not.toHaveProperty("status");
    },
  );

  it("INNOCENCE: a completed client moved to Active sends active", async () => {
    render(
      <EditClientModal
        client={makeClient({ status: "completed" })}
        onClose={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Active" }));
    await clickSave();
    expect(lastUpdatePayload().status).toBe("active");
  });

  it("INNOCENCE: a lead client still sends its status", async () => {
    render(
      <EditClientModal
        client={makeClient({ status: "lead" })}
        onClose={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    await clickSave();
    expect(lastUpdatePayload().status).toBe("lead");
  });
});
