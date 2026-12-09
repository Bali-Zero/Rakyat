/**
 * NewClientPage with the REAL PassportScanSection: the birthplace that lands
 * after "Apply selected" (the section unmounts at that moment) must still
 * reach the form, and must not once the scan flow is gone. Synthetic data
 * only; jsdom, backend mocked.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import NewClientPage from "./page";

const { extractPassportPreview, extractPassportBirthplace } = vi.hoisted(
  () => ({
    extractPassportPreview: vi.fn(),
    extractPassportBirthplace: vi.fn(),
  }),
);

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/api", () => ({
  api: {
    getProfile: vi.fn(),
    crm: { extractPassportPreview, extractPassportBirthplace },
  },
}));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn(), debug: vi.fn() },
}));
vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ error: vi.fn(), success: vi.fn() }),
}));
vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => ({ options: [] }),
}));

const OCR_FAST = {
  success: true,
  confidence: 0.95,
  full_name: "ANNA MARIA ERIKSSON",
  nationality: null,
  date_of_birth: "1974-08-12",
  gender: "F",
  passport_number: "L898902C3",
  passport_expiry: "2030-01-01",
  birthplace: null,
  birthplace_pending: true,
  warnings: [],
};

function deferred<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

const birthplaceInput = () =>
  document.querySelector<HTMLInputElement>('input[name="birthplace"]');

async function scanToPreview() {
  await userEvent.click(screen.getByRole("button", { name: /scan passport/i }));
  const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
  await userEvent.upload(
    input,
    new File(["img"], "p.jpg", { type: "image/jpeg" }),
  );
  await userEvent.click(
    await screen.findByRole("button", { name: "Continue" }),
  );
  await screen.findByText("Passport Data Extracted");
  await waitFor(() => expect(extractPassportBirthplace).toHaveBeenCalled());
}

describe("NewClientPage + real PassportScanSection — late birthplace", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    extractPassportPreview.mockResolvedValue(OCR_FAST);
  });

  it("GUILT: Apply before the birthplace resolves, then it fills the field", async () => {
    const slow = deferred<unknown>();
    extractPassportBirthplace.mockReturnValue(slow.promise);
    render(<NewClientPage />);
    await scanToPreview();
    await userEvent.click(
      screen.getByRole("button", { name: "Apply selected" }),
    );
    await userEvent.click(
      await screen.findByRole("button", { name: "Personal Details" }),
    );
    expect(birthplaceInput()!.value).toBe("");

    await act(async () => {
      slow.resolve({ success: true, birthplace: "ZENITH", message: null });
    });
    await waitFor(() => expect(birthplaceInput()!.value).toBe("ZENITH"));
  });

  it("INNOCENCE: a birthplace that lands after Discard all does not fill the field", async () => {
    const slow = deferred<unknown>();
    extractPassportBirthplace.mockReturnValue(slow.promise);
    render(<NewClientPage />);
    await scanToPreview();
    await userEvent.click(screen.getByRole("button", { name: "Discard all" }));
    await userEvent.click(
      await screen.findByRole("button", { name: "Personal Details" }),
    );

    await act(async () => {
      slow.resolve({ success: true, birthplace: "ZENITH", message: null });
    });
    expect(birthplaceInput()!.value).toBe("");
  });
});
