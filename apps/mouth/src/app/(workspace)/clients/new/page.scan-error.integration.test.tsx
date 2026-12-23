/**
 * NewClientPage with the REAL PassportScanSection: when the scan fails,
 * "Fill manually" must open the form. Synthetic data only; jsdom, backend
 * mocked.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import NewClientPage from "./page";

const { extractPassportPreview } = vi.hoisted(() => ({
  extractPassportPreview: vi.fn(),
}));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/api", () => ({
  api: { getProfile: vi.fn(), crm: { extractPassportPreview } },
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

const nameInput = () =>
  document.querySelector<HTMLInputElement>('input[name="full_name"]');
const fileInput = () =>
  document.querySelector<HTMLInputElement>('input[type="file"]');

async function scanToError() {
  render(<NewClientPage />);
  await userEvent.click(screen.getByRole("button", { name: /scan passport/i }));
  await userEvent.upload(
    fileInput()!,
    new File(["img"], "p.jpg", { type: "image/jpeg" }),
  );
  await userEvent.click(
    await screen.findByRole("button", { name: "Continue" }),
  );
  await screen.findByRole("button", { name: "Fill manually" });
}

describe("NewClientPage + real PassportScanSection — failed scan", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    extractPassportPreview.mockResolvedValue({
      success: false,
      confidence: 0,
      message: "OCR unavailable",
    });
  });

  it("GUILT: Fill manually opens an editable form", async () => {
    await scanToError();
    expect(nameInput()).toBeNull();
    await userEvent.click(
      screen.getByRole("button", { name: "Fill manually" }),
    );
    expect(nameInput()).not.toBeNull();
    await userEvent.type(nameInput()!, "Test Person");
    expect(nameInput()!.value).toBe("Test Person");
  });

  it("INNOCENCE: Try another photo goes back to the upload zone, not the form", async () => {
    await scanToError();
    await userEvent.click(
      screen.getByRole("button", { name: "Try another photo" }),
    );
    expect(fileInput()).not.toBeNull();
    expect(nameInput()).toBeNull();
  });
});
