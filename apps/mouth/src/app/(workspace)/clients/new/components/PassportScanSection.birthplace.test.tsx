import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { PassportScanSection } from "./PassportScanSection";

const { extractPassportPreview, extractPassportBirthplace } = vi.hoisted(
  () => ({
    extractPassportPreview: vi.fn(),
    extractPassportBirthplace: vi.fn(),
  }),
);

vi.mock("@/lib/api", () => ({
  api: { crm: { extractPassportPreview, extractPassportBirthplace } },
}));

vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn(), debug: vi.fn() },
}));

/**
 * Progressive birthplace on the new-client scan: the MRZ answer shows at
 * once; when it says birthplace_pending a second call reads the birthplace
 * and the value joins the preview (checked) when it arrives. Synthetic data
 * only (ICAO specimen). jsdom, backend mocked.
 */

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
  warnings: [],
};

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

async function scanToPreview() {
  const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
  await userEvent.upload(
    input,
    new File(["img"], "p.jpg", { type: "image/jpeg" }),
  );
  await userEvent.click(
    await screen.findByRole("button", { name: "Continue" }),
  );
  await screen.findByText("Passport Data Extracted");
}

describe("PassportScanSection — progressive birthplace", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("GUILT: pending flag starts the second call, shows the indicator, then the checked value", async () => {
    extractPassportPreview.mockResolvedValue({
      ...OCR_FAST,
      birthplace_pending: true,
    });
    const slow = deferred<unknown>();
    extractPassportBirthplace.mockReturnValue(slow.promise);
    render(
      <PassportScanSection onFieldsConfirmed={vi.fn()} onDiscarded={vi.fn()} />,
    );
    await scanToPreview();

    await waitFor(() =>
      expect(extractPassportBirthplace).toHaveBeenCalledTimes(1),
    );
    expect(extractPassportBirthplace.mock.calls[0][1]).toBe("image/jpeg");
    expect(extractPassportBirthplace.mock.calls[0]).toHaveLength(2);
    expect(screen.getByText("Reading birthplace…")).toBeInTheDocument();
    expect(screen.getByText("L898902C3")).toBeInTheDocument();

    await act(async () => {
      slow.resolve({
        success: true,
        birthplace: "UTOPIA",
        message: null,
      });
    });
    expect(await screen.findByText("UTOPIA")).toBeInTheDocument();
    expect(screen.queryByText("Reading birthplace…")).not.toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: /birthplace/i })).toBeChecked();
  });

  it("INNOCENCE: without the flag there is no second call", async () => {
    extractPassportPreview.mockResolvedValue(OCR_FAST);
    render(
      <PassportScanSection onFieldsConfirmed={vi.fn()} onDiscarded={vi.fn()} />,
    );
    await scanToPreview();
    expect(extractPassportBirthplace).not.toHaveBeenCalled();
    expect(screen.queryByText("Reading birthplace…")).not.toBeInTheDocument();
  });

  it("INNOCENCE: a failed second call stops the indicator quietly", async () => {
    extractPassportPreview.mockResolvedValue({
      ...OCR_FAST,
      birthplace_pending: true,
    });
    extractPassportBirthplace.mockRejectedValue(new Error("boom"));
    render(
      <PassportScanSection onFieldsConfirmed={vi.fn()} onDiscarded={vi.fn()} />,
    );
    await scanToPreview();
    await waitFor(() =>
      expect(screen.queryByText("Reading birthplace…")).not.toBeInTheDocument(),
    );
    expect(screen.getByText("Passport Data Extracted")).toBeInTheDocument();
    expect(screen.queryByText(/boom/)).not.toBeInTheDocument();
  });

  it("GUILT: Apply is not blocked, and a late birthplace goes to onBirthplaceRead", async () => {
    extractPassportPreview.mockResolvedValue({
      ...OCR_FAST,
      birthplace_pending: true,
    });
    const slow = deferred<unknown>();
    extractPassportBirthplace.mockReturnValue(slow.promise);
    const onFieldsConfirmed = vi.fn();
    const onBirthplaceRead = vi.fn();
    render(
      <PassportScanSection
        onFieldsConfirmed={onFieldsConfirmed}
        onDiscarded={vi.fn()}
        onBirthplaceRead={onBirthplaceRead}
      />,
    );
    await scanToPreview();
    await userEvent.click(
      screen.getByRole("button", { name: "Apply selected" }),
    );
    expect(onFieldsConfirmed).toHaveBeenCalledTimes(1);
    expect(onFieldsConfirmed.mock.calls[0][0]).not.toHaveProperty("birthplace");

    await act(async () => {
      slow.resolve({
        success: true,
        birthplace: "UTOPIA",
        message: null,
      });
    });
    expect(onBirthplaceRead).toHaveBeenCalledWith("UTOPIA");
  });

  it("GUILT: a birthplace that arrived before Apply is applied with the other fields", async () => {
    extractPassportPreview.mockResolvedValue({
      ...OCR_FAST,
      birthplace_pending: true,
    });
    extractPassportBirthplace.mockResolvedValue({
      success: true,
      birthplace: "UTOPIA",
      message: null,
    });
    const onFieldsConfirmed = vi.fn();
    const onBirthplaceRead = vi.fn();
    render(
      <PassportScanSection
        onFieldsConfirmed={onFieldsConfirmed}
        onDiscarded={vi.fn()}
        onBirthplaceRead={onBirthplaceRead}
      />,
    );
    await scanToPreview();
    await screen.findByText("UTOPIA");
    await userEvent.click(
      screen.getByRole("button", { name: "Apply selected" }),
    );
    expect(onFieldsConfirmed.mock.calls[0][0].birthplace).toBe("UTOPIA");
    expect(onBirthplaceRead).not.toHaveBeenCalled();
  });

  it("INNOCENCE: a late answer after Discard all is ignored", async () => {
    extractPassportPreview.mockResolvedValue({
      ...OCR_FAST,
      birthplace_pending: true,
    });
    const slow = deferred<unknown>();
    extractPassportBirthplace.mockReturnValue(slow.promise);
    const onBirthplaceRead = vi.fn();
    render(
      <PassportScanSection
        onFieldsConfirmed={vi.fn()}
        onDiscarded={vi.fn()}
        onBirthplaceRead={onBirthplaceRead}
      />,
    );
    await scanToPreview();
    await userEvent.click(screen.getByRole("button", { name: "Discard all" }));
    await act(async () => {
      slow.resolve({
        success: true,
        birthplace: "UTOPIA",
        message: null,
      });
    });
    expect(onBirthplaceRead).not.toHaveBeenCalled();
    expect(screen.queryByText("UTOPIA")).not.toBeInTheDocument();
  });
});
