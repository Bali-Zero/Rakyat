import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterAll, beforeEach, describe, expect, it, vi } from "vitest";

const {
  mockValidate,
  mockComplete,
  mockEnter,
  mockRenew,
  mockLogin,
  mockSearchParams,
} = vi.hoisted(() => ({
  mockValidate: vi.fn(),
  mockComplete: vi.fn(),
  mockEnter: vi.fn(),
  mockRenew: vi.fn(),
  mockLogin: vi.fn(),
  mockSearchParams: { current: new URLSearchParams("token=tok-1") },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/portal/register",
  useSearchParams: () => mockSearchParams.current,
}));

vi.mock("@/lib/api", () => ({
  api: {
    login: mockLogin,
    portal: {
      validateInviteToken: mockValidate,
      completeRegistration: mockComplete,
      enterWithInvite: mockEnter,
      renewInvite: mockRenew,
    },
  },
}));

vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn(), debug: vi.fn() },
}));

import RegisterPage from "./page";

const realLocation = window.location;
const replace = vi.fn();

const apiError = (message: string, statusCode: number) =>
  Object.assign(new Error(message), { name: "ApiError", statusCode });

const press = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));

async function welcome() {
  render(<RegisterPage />);
  await screen.findByRole("heading", { name: "Welcome, Made." });
}

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  mockSearchParams.current = new URLSearchParams("token=tok-1");
  mockValidate.mockResolvedValue({
    valid: true,
    clientName: "Made Example",
    email: "client@example.com",
  });
  mockRenew.mockResolvedValue(undefined);
  Object.defineProperty(window, "location", {
    configurable: true,
    value: { ...realLocation, search: "", replace },
  });
});

afterAll(() => {
  Object.defineProperty(window, "location", {
    configurable: true,
    value: realLocation,
  });
});

describe("RegisterPage — the invitation opens the portal", () => {
  it("never calls enter on load: mail scanners open links", async () => {
    await welcome();

    expect(mockValidate).toHaveBeenCalledWith("tok-1");
    expect(mockEnter).not.toHaveBeenCalled();
    expect(mockRenew).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("PIN")).toBeNull();
  });

  it("enters once on the press and goes to the portal", async () => {
    mockEnter.mockResolvedValue(undefined);
    await welcome();
    press("Open my portal");
    press("Open my portal");

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/portal"));
    expect(mockEnter).toHaveBeenCalledTimes(1);
    expect(mockEnter).toHaveBeenCalledWith("tok-1");
  });

  it("does not pull back a person who left after the press", async () => {
    let entered = () => {};
    mockEnter.mockReturnValue(
      new Promise<void>((resolve) => {
        entered = resolve;
      }),
    );
    await welcome();
    press("Open my portal");
    cleanup();
    await act(async () => entered());

    expect(replace).not.toHaveBeenCalled();
  });

  it("ignores a press while the portal loads: the link is already spent", async () => {
    mockEnter.mockResolvedValueOnce(undefined);
    mockEnter.mockRejectedValue(apiError("gone", 401));
    await welcome();
    press("Open my portal");
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/portal"));
    await act(async () => press("Open my portal"));

    expect(mockEnter).toHaveBeenCalledTimes(1);
    expect(
      screen.getByRole("heading", { name: "Welcome, Made." }),
    ).toBeInTheDocument();
  });

  it("keeps the PIN one press away on a dead link and in the inbox", async () => {
    mockValidate.mockResolvedValue({ valid: false, error: "already_used" });
    render(<RegisterPage />);
    await screen.findByRole("heading", {
      name: "This invitation has already been used.",
    });
    press("Email me a new link");
    await screen.findByRole("heading", { name: "Check your inbox." });
    press("Use my PIN instead");

    expect(screen.getByLabelText("PIN")).toBeInTheDocument();
    cleanup();
    render(<RegisterPage />);
    await screen.findByRole("heading", {
      name: "This invitation has already been used.",
    });
    press("Use my PIN instead");
    expect(screen.getByLabelText("PIN")).toBeInTheDocument();
  });

  it("keeps the button and says so when enter fails", async () => {
    mockEnter.mockRejectedValue(apiError("boom", 500));
    await welcome();
    press("Open my portal");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "We couldn’t open your portal. Please try again.",
    );
    expect(replace).not.toHaveBeenCalled();
  });

  it("offers a new link when enter answers 401", async () => {
    mockEnter.mockRejectedValue(apiError("gone", 401));
    await welcome();
    press("Open my portal");

    expect(
      await screen.findByRole("heading", {
        name: "This invitation link no longer works.",
      }),
    ).toHaveFocus();
    press("Email me a new link");
    await screen.findByRole("heading", { name: "Check your inbox." });
    expect(mockRenew).toHaveBeenCalledWith("tok-1");
  });

  it.each([
    ["expired", "This invitation has expired."],
    ["already_used", "This invitation has already been used."],
    ["already_registered", "Your portal account is already set up."],
  ])(
    "%s: one button, then an inbox without an address",
    async (code, title) => {
      mockValidate.mockResolvedValue({ valid: false, error: code });
      render(<RegisterPage />);
      await screen.findByRole("heading", { name: title });
      expect(mockRenew).not.toHaveBeenCalled();

      press("Email me a new link");
      await screen.findByRole("heading", { name: "Check your inbox." });
      expect(document.body.textContent).toContain(
        "the email your Bali Zero contact has on file",
      );
      expect(document.body.textContent).not.toContain("client@example.com");
    },
  );

  it("says inline when the new link could not be sent", async () => {
    mockValidate.mockResolvedValue({ valid: false, error: "expired" });
    mockRenew.mockRejectedValue(apiError("boom", 500));
    render(<RegisterPage />);
    await screen.findByRole("heading", {
      name: "This invitation has expired.",
    });
    press("Email me a new link");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "We couldn’t send the link.",
    );
  });

  it.each([
    ["an invalid token", "token=tok-1"],
    ["no token", ""],
  ])("shows the email form for %s", async (_, query) => {
    mockSearchParams.current = new URLSearchParams(query);
    mockValidate.mockResolvedValue({ valid: false, error: "invalid_token" });
    render(<RegisterPage />);

    await screen.findByRole("heading", { name: "Let’s get you in." });
    expect(screen.getByRole("textbox", { name: "Email" })).toBeInTheDocument();
    expect(mockEnter).not.toHaveBeenCalled();
  });

  it("can try again when the check itself fails", async () => {
    mockValidate.mockResolvedValueOnce({ valid: false, error: "server_error" });
    render(<RegisterPage />);
    await screen.findByRole("heading", {
      name: "We couldn’t check your invitation.",
    });
    press("Try again");

    await screen.findByRole("heading", { name: "Welcome, Made." });
  });
});

describe("RegisterPage — the optional PIN", () => {
  async function submitPin(pin = "1234", repeat = pin) {
    await welcome();
    press("I prefer to set a PIN");
    fireEvent.change(screen.getByLabelText("PIN"), { target: { value: pin } });
    fireEvent.change(screen.getByLabelText("Repeat PIN"), {
      target: { value: repeat },
    });
    press("Save PIN and open my portal");
  }

  it("sends the same request, then signs in with that PIN", async () => {
    mockComplete.mockResolvedValue({ success: true });
    mockLogin.mockResolvedValue({});
    await submitPin();

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/portal"));
    expect(mockComplete).toHaveBeenCalledWith({ token: "tok-1", pin: "1234" });
    expect(mockLogin).toHaveBeenCalledWith("client@example.com", "1234");
    expect(mockEnter).not.toHaveBeenCalled();
  });

  it("does not pull back a person who left while the PIN signed in", async () => {
    let signedIn = () => {};
    mockComplete.mockResolvedValue({ success: true });
    mockLogin.mockReturnValue(
      new Promise<void>((resolve) => {
        signedIn = resolve;
      }),
    );
    await submitPin();
    await waitFor(() => expect(mockLogin).toHaveBeenCalled());
    cleanup();
    await act(async () => signedIn());

    expect(replace).not.toHaveBeenCalled();
  });

  it("falls back to the PIN form if the sign-in fails", async () => {
    mockComplete.mockResolvedValue({ success: true });
    mockLogin.mockRejectedValue(apiError("no", 500));
    await submitPin();

    await screen.findByRole("heading", { name: "Your PIN is set." });
    expect(screen.getByLabelText("PIN")).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });

  it.each([
    ["12", "12", "Choose a PIN of 4 to 6 digits."],
    ["1234", "9999", "The two PINs don’t match."],
  ])("rejects %s/%s inline without a request", async (pin, repeat, message) => {
    await submitPin(pin, repeat);

    expect(screen.getByRole("alert")).toHaveTextContent(message);
    expect(mockComplete).not.toHaveBeenCalled();
  });

  // Reported 24 Sep: the backend's 400 reasons were thrown away.
  it("GUILT: a 400 shows the backend reason", async () => {
    mockComplete.mockRejectedValue(
      apiError("Another account already uses this email address", 400),
    );
    await submitPin();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Another account already uses this email address",
    );
  });

  it("does not show an English reason to someone reading Italian", async () => {
    document.cookie = "bz_lang=it; Path=/";
    try {
      mockComplete.mockRejectedValue(apiError("Invitation expired", 400));
      render(<RegisterPage />);
      await screen.findByRole("heading", {
        name: "Ti diamo il benvenuto, Made.",
      });
      press("Preferisco scegliere un PIN");
      for (const label of ["PIN", "Ripeti il PIN"]) {
        fireEvent.change(screen.getByLabelText(label), {
          target: { value: "1234" },
        });
      }
      press("Salva il PIN e apri il portale");

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "Non siamo riusciti a salvare il PIN. Riprova o scrivici.",
      );
    } finally {
      document.cookie = "bz_lang=; Max-Age=0; Path=/";
    }
  });

  it.each([
    ["a 500", apiError("Internal server error: asyncpg ...", 500)],
    ["a network error", new TypeError("Failed to fetch")],
  ])("INNOCENCE: %s keeps the generic line", async (_, failure) => {
    mockComplete.mockRejectedValue(failure);
    await submitPin();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "We couldn’t set your PIN.",
    );
    expect(document.body.textContent).not.toContain("asyncpg");
    expect(mockLogin).not.toHaveBeenCalled();
  });
});
