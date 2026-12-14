import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api";
import WorkspaceLKPMSubmitPage from "./page";

const toastSuccess = vi.hoisted(() => vi.fn());
const toastError = vi.hoisted(() => vi.fn());

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock("@/lib/api", () => ({
  api: { get: vi.fn(), post: vi.fn() },
}));

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ success: toastSuccess, error: toastError }),
}));

vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn() },
}));

const getMock = vi.mocked(api.get);
const postMock = vi.mocked(api.post);

const CHOSEN = { id: 900002, company_name: "PT Contoh Dua" };

// The exact strings the page renders inline on a refused edit.
const DECIMAL_MESSAGE = "Whole rupiah only: remove the decimal part";
const INVALID_MESSAGE =
  "Enter a whole rupiah amount, e.g. 1500000 or 1.500.000";
const WORKER_DECIMAL_MESSAGE = "Whole numbers only: remove the decimal part";

function amountInputs(container: HTMLElement) {
  return Array.from(
    container.querySelectorAll<HTMLInputElement>('input[inputmode="numeric"]'),
  );
}

function paste(input: HTMLInputElement, value: string) {
  fireEvent.paste(input, {
    clipboardData: { getData: () => value },
  });
}

async function submitForChosenCompany(container: HTMLElement) {
  const user = userEvent.setup();
  await user.type(
    screen.getByPlaceholderText(/search company by name/i),
    "Contoh",
  );
  await user.click(await screen.findByText(CHOSEN.company_name));
  const form = container.querySelector("form");
  expect(form).not.toBeNull();
  fireEvent.submit(form as Element);
  await waitFor(() => expect(postMock).toHaveBeenCalledTimes(1));
  return postMock.mock.calls[0][1] as Record<string, number>;
}

beforeEach(() => {
  vi.clearAllMocks();
  getMock.mockImplementation(async (url: string) => {
    if (url.startsWith("/api/crm/companies?")) return [CHOSEN];
    if (url === `/api/crm/companies/${CHOSEN.id}`) {
      return {
        id: CHOSEN.id,
        associates: [{ client_id: 900010, is_primary: true, role: "director" }],
      };
    }
    throw new Error(`unexpected GET ${url}`);
  });
  postMock.mockResolvedValue({
    success: true,
    draft_id: 900100,
    quarter: "Q1",
    year: 2026,
    realized_total: 0,
  });
});

describe("LKPM submit amounts: accepted whole-rupiah forms", () => {
  it.each([
    ["1500000", "1.500.000"],
    ["1.500.000", "1.500.000"],
    ["1,500,000", "1.500.000"],
    ["Rp 1.500.000", "1.500.000"],
    ["rp1.500.000", "1.500.000"],
    ["IDR 1.500.000", "1.500.000"],
    ["1.500.000 IDR", "1.500.000"],
    ["1.500.000idr", "1.500.000"],
    ["  1.500.000  ", "1.500.000"],
    ["1.500", "1.500"],
  ])(
    "entering %j as one change shows %j and submits 1500000",
    async (entered, shown) => {
      const { container } = render(<WorkspaceLKPMSubmitPage />);
      const investment = amountInputs(container)[0];

      fireEvent.change(investment, { target: { value: entered } });

      const expected =
        entered === "1.500" ? 1500 : 1500000;
      expect(investment).toHaveValue(shown);
      expect(screen.queryByRole("alert")).toBeNull();
      expect(await submitForChosenCompany(container)).toMatchObject({
        building_domestic: expected,
      });
    },
  );

  it.each([
    ["1500000", 1500000],
    ["1.500.000", 1500000],
    ["1,500,000", 1500000],
    ["Rp 1.500.000", 1500000],
    ["1.500.000 IDR", 1500000],
  ])("pasting %j into investment submits %i", async (pasted, amount) => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];

    paste(investment, pasted);

    expect(investment).toHaveValue("1.500.000");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(await submitForChosenCompany(container)).toMatchObject({
      building_domestic: amount,
    });
  });

  it("pastes a whole amount into every amount input", () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const inputs = amountInputs(container);
    expect(inputs.length).toBeGreaterThan(2);
    for (const input of inputs) {
      paste(input, "1.250.000");
      expect(input).toHaveValue("1.250.000");
    }
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("LKPM submit amounts: refused forms leave the field unchanged", () => {
  it.each([
    ["1500000,50", DECIMAL_MESSAGE],
    ["1.500.000,00", DECIMAL_MESSAGE],
    ["1,500,000.00", DECIMAL_MESSAGE],
    ["1500000.5", DECIMAL_MESSAGE],
    ["1.5E+06", INVALID_MESSAGE],
    ["1,50E+06", INVALID_MESSAGE],
    ["Rp 1.500.000,00.", INVALID_MESSAGE],
    ["(1.500.000,00)", INVALID_MESSAGE],
    ["-5000", INVALID_MESSAGE],
    ["1500000\t2000000", INVALID_MESSAGE],
    ["1.500,000", INVALID_MESSAGE],
    ["1,500.000", INVALID_MESSAGE],
    ["9007199254740993", INVALID_MESSAGE],
    ["n/a", INVALID_MESSAGE],
  ])(
    "entering %j as one change keeps the value and shows %j",
    (entered, message) => {
      const { container } = render(<WorkspaceLKPMSubmitPage />);
      const investment = amountInputs(container)[0];
      fireEvent.change(investment, { target: { value: "1250000" } });
      expect(investment).toHaveValue("1.250.000");

      fireEvent.change(investment, { target: { value: entered } });

      expect(investment).toHaveValue("1.250.000");
      expect(screen.getByText(message)).toBeInTheDocument();
    },
  );

  it.each([
    ["1500000,50", DECIMAL_MESSAGE],
    ["1.500.000,00", DECIMAL_MESSAGE],
    ["1,500,000.00", DECIMAL_MESSAGE],
    ["1.5E+06", INVALID_MESSAGE],
    ["(1.500.000,00)", INVALID_MESSAGE],
    ["-5000", INVALID_MESSAGE],
    ["1500000\t2000000", INVALID_MESSAGE],
    ["1500000\n2000000", INVALID_MESSAGE],
    ["1.500,000", INVALID_MESSAGE],
    ["1.50.000", INVALID_MESSAGE],
    ["9007199254740993", INVALID_MESSAGE],
    ["n/a", INVALID_MESSAGE],
  ])("pasting %j keeps the value and shows %j", (pasted, message) => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];
    fireEvent.change(investment, { target: { value: "1250000" } });

    paste(investment, pasted);

    expect(investment).toHaveValue("1.250.000");
    expect(screen.getByText(message)).toBeInTheDocument();
  });

  it.each([
    ["1500000,50", DECIMAL_MESSAGE],
    ["1.5E+06", INVALID_MESSAGE],
  ])("a refused revenue paste of %j keeps the value and shows %j", (
    pasted,
    message,
  ) => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const inputs = amountInputs(container);
    const revenue = inputs[inputs.length - 2];
    fireEvent.change(revenue, { target: { value: "1250000" } });

    paste(revenue, pasted);

    expect(revenue).toHaveValue("1.250.000");
    expect(screen.getByText(message)).toBeInTheDocument();
  });

  it("a refused edit never reaches the submitted payload", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];

    fireEvent.change(investment, { target: { value: "1500000,50" } });

    expect(investment).toHaveValue("");
    expect(screen.getByText(DECIMAL_MESSAGE)).toBeInTheDocument();
    expect(await submitForChosenCompany(container)).toMatchObject({
      building_domestic: 0,
    });
  });
});

describe("LKPM submit amounts: typing and deletion work on the displayed digits", () => {
  it("typing digits auto-groups and submits the typed number", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];

    await userEvent.setup().type(investment, "1500000");

    expect(investment).toHaveValue("1.500.000");
    expect(await submitForChosenCompany(container)).toMatchObject({
      building_domestic: 1500000,
    });
  });

  it("Backspace on 1.500.000 gives 150.000 and submits 150000", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];
    const user = userEvent.setup();
    await user.type(investment, "1500000");
    expect(investment).toHaveValue("1.500.000");

    await user.keyboard("{Backspace}");

    expect(investment).toHaveValue("150.000");
    expect(await submitForChosenCompany(container)).toMatchObject({
      building_domestic: 150000,
    });
  });

  it("deleting the leading digit of 1.500.000 gives 500.000 and submits 500000", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];
    const user = userEvent.setup();
    await user.type(investment, "1500000");
    expect(investment).toHaveValue("1.500.000");

    investment.focus();
    await user.keyboard("{Home}{Delete}");

    expect(investment).toHaveValue("500.000");
    expect(await submitForChosenCompany(container)).toMatchObject({
      building_domestic: 500000,
    });
  });

  it("deleting from formatted investment keeps digit semantics", () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];

    fireEvent.change(investment, { target: { value: "1250000" } });
    expect(investment).toHaveValue("1.250.000");

    fireEvent.change(investment, { target: { value: "1.250.00" } });
    expect(investment).toHaveValue("125.000");
  });

  it("a typed decimal separator is refused and the field shows what it submits", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];
    const user = userEvent.setup();
    await user.type(investment, "1500000");
    expect(investment).toHaveValue("1.500.000");

    await user.type(investment, ",");

    expect(investment).toHaveValue("1.500.000");
    expect(screen.getByText(INVALID_MESSAGE)).toBeInTheDocument();

    // Further digits extend the shown number; display and payload stay equal.
    await user.type(investment, "5");
    expect(investment).toHaveValue("15.000.005");
    const payload = await submitForChosenCompany(container);
    expect(payload.building_domestic).toBe(15000005);
  });
});

describe("LKPM submit worker counts: whole numbers only", () => {
  it("accepts a whole TKI count and submits it", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const tki = screen.getByPlaceholderText("Jumlah karyawan lokal");

    fireEvent.change(tki, { target: { value: "12" } });

    expect(tki).toHaveValue(12);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(await submitForChosenCompany(container)).toMatchObject({ tki: 12 });
  });

  it("refuses a fractional TKI count and keeps the whole number", () => {
    render(<WorkspaceLKPMSubmitPage />);
    const tki = screen.getByPlaceholderText("Jumlah karyawan lokal");
    fireEvent.change(tki, { target: { value: "12" } });

    fireEvent.change(tki, { target: { value: "12.5" } });

    expect(tki).toHaveValue(12);
    expect(screen.getByText(WORKER_DECIMAL_MESSAGE)).toBeInTheDocument();
  });

  it("refuses a fractional TKA count and keeps the whole number", () => {
    render(<WorkspaceLKPMSubmitPage />);
    const tka = screen.getByPlaceholderText("Pemegang KITAS");
    fireEvent.change(tka, { target: { value: "3" } });

    fireEvent.change(tka, { target: { value: "3.5" } });

    expect(tka).toHaveValue(3);
    expect(screen.getByText(WORKER_DECIMAL_MESSAGE)).toBeInTheDocument();
  });
});
