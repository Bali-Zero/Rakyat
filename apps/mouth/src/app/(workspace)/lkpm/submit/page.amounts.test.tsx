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

// The exact strings the page renders inline under a field that does not parse.
const DECIMAL_MESSAGE = "Whole rupiah only: remove the decimal part";
const INVALID_MESSAGE =
  "Enter a whole rupiah amount, e.g. 1500000 or 1.500.000";
const WORKER_DECIMAL_MESSAGE = "Whole numbers only: remove the decimal part";
const WORKER_INVALID_MESSAGE = "Enter a whole number of workers";

function amountInputs(container: HTMLElement) {
  return Array.from(
    container.querySelectorAll<HTMLInputElement>('input[inputmode="numeric"]'),
  );
}

function submitButton() {
  return screen.getByRole("button", { name: /kirim data/i });
}

async function chooseCompany() {
  const user = userEvent.setup();
  await user.type(
    screen.getByPlaceholderText(/search company by name/i),
    "Contoh",
  );
  await user.click(await screen.findByText(CHOSEN.company_name));
}

async function submitAndReadPayload(container: HTMLElement) {
  const form = container.querySelector("form");
  expect(form).not.toBeNull();
  fireEvent.submit(form as Element);
  await waitFor(() => expect(postMock).toHaveBeenCalledTimes(1));
  return postMock.mock.calls[0][1] as Record<string, number>;
}

function forceSubmit(container: HTMLElement) {
  const form = container.querySelector("form");
  expect(form).not.toBeNull();
  // fireEvent.submit bypasses the disabled button, exercising the handler's
  // own refusal.
  fireEvent.submit(form as Element);
}

// A handler that does not refuse an invalid form reaches the network
// asynchronously; give it every chance before asserting it did not.
async function forceSubmitAndSettle(container: HTMLElement) {
  forceSubmit(container);
  await new Promise((resolve) => {
    setTimeout(resolve, 50);
  });
}

// Types one keystroke at a time and pins the field to the raw prefix after
// each one: nothing is reformatted or refused away while typing.
async function typeKeystrokeByKeystroke(input: HTMLElement, typed: string) {
  const user = userEvent.setup();
  await user.click(input);
  let prefix = "";
  for (const char of typed) {
    prefix += char;
    // eslint-disable-next-line no-await-in-loop
    await user.keyboard(char);
    expect(input).toHaveValue(prefix);
  }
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
    ["1.500.000"],
    ["1500000"],
    ["1,500,000"],
    ["Rp 1.500.000"],
    ["1500000 IDR"],
  ])(
    "typed %j keystroke by keystroke stays on screen and submits 1500000",
    async (typed) => {
      const { container } = render(<WorkspaceLKPMSubmitPage />);
      const investment = amountInputs(container)[0];

      await typeKeystrokeByKeystroke(investment, typed);

      expect(investment).toHaveValue(typed);
      expect(screen.queryByRole("alert")).toBeNull();
      await chooseCompany();
      expect(submitButton()).toBeEnabled();
      expect(await submitAndReadPayload(container)).toMatchObject({
        building_domestic: 1500000,
      });
    },
  );
});

describe("LKPM submit amounts: refused forms block the submit", () => {
  it.each([
    ["1500000,50", DECIMAL_MESSAGE],
    ["1.500.000,50", DECIMAL_MESSAGE],
    ["1500000.5", DECIMAL_MESSAGE],
    ["1.500.000,00", DECIMAL_MESSAGE],
    ["1e6", INVALID_MESSAGE],
    ["-5", INVALID_MESSAGE],
    ["12abc", INVALID_MESSAGE],
  ])(
    "typed %j keeps its text, shows %j, disables Submit and a forced submit sends nothing",
    async (typed, message) => {
      const { container } = render(<WorkspaceLKPMSubmitPage />);
      const investment = amountInputs(container)[0];
      await chooseCompany();

      await userEvent.setup().type(investment, typed);

      expect(investment).toHaveValue(typed);
      expect(screen.getByText(message)).toBeInTheDocument();
      expect(submitButton()).toBeDisabled();
      await forceSubmitAndSettle(container);
      expect(postMock).not.toHaveBeenCalled();
    },
  );

  it.each(
    ["1.500,000", "1500.000", "1500000,500", "9007199254740992"].flatMap(
      (text) => [
        ["typed", text],
        ["pasted", text],
      ],
    ),
  )(
    "%s %j (mixed or misplaced separators, or unsafe integer) is refused and nothing is sent",
    async (how, text) => {
      const { container } = render(<WorkspaceLKPMSubmitPage />);
      const investment = amountInputs(container)[0];
      await chooseCompany();

      const user = userEvent.setup();
      if (how === "typed") {
        await user.type(investment, text);
      } else {
        await user.click(investment);
        await user.paste(text);
      }

      expect(investment).toHaveValue(text);
      expect(screen.getByText(INVALID_MESSAGE)).toBeInTheDocument();
      expect(submitButton()).toBeDisabled();
      await forceSubmitAndSettle(container);
      expect(postMock).not.toHaveBeenCalled();
    },
  );

  it("pasted 1.500.000,00 keeps its text, shows the message and blocks the submit", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];
    await chooseCompany();

    const user = userEvent.setup();
    await user.click(investment);
    await user.paste("1.500.000,00");

    expect(investment).toHaveValue("1.500.000,00");
    expect(screen.getByText(DECIMAL_MESSAGE)).toBeInTheDocument();
    expect(submitButton()).toBeDisabled();
    await forceSubmitAndSettle(container);
    expect(postMock).not.toHaveBeenCalled();
  });

  it("correcting an invalid amount re-enables Submit and sends the corrected value", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];
    const user = userEvent.setup();
    await chooseCompany();
    await user.type(investment, "1500000,50");
    expect(screen.getByText(DECIMAL_MESSAGE)).toBeInTheDocument();
    expect(submitButton()).toBeDisabled();

    await user.clear(investment);
    await user.type(investment, "1500000");

    expect(screen.queryByRole("alert")).toBeNull();
    expect(submitButton()).toBeEnabled();
    expect(await submitAndReadPayload(container)).toMatchObject({
      building_domestic: 1500000,
    });
  });
});

describe("LKPM submit amounts: deletion and blur act on the text on screen", () => {
  it("Backspace on a typed 1.500.000: the number on screen is the number sent", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];
    const user = userEvent.setup();
    await user.type(investment, "1.500.000");
    expect(investment).toHaveValue("1.500.000");

    await user.keyboard("{Backspace>4}");

    expect(investment).toHaveValue("1.500");
    expect(screen.queryByRole("alert")).toBeNull();
    await chooseCompany();
    expect(await submitAndReadPayload(container)).toMatchObject({
      building_domestic: 1500,
    });
  });

  it("an amount that parses is reformatted with thousands separators on blur", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];

    await userEvent.setup().type(investment, "1500000");
    expect(investment).toHaveValue("1500000");

    fireEvent.blur(investment);

    expect(investment).toHaveValue("1.500.000");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("an amount that does not parse keeps its text on blur", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];

    await userEvent.setup().type(investment, "1500000,50");
    fireEvent.blur(investment);

    expect(investment).toHaveValue("1500000,50");
    expect(screen.getByText(DECIMAL_MESSAGE)).toBeInTheDocument();
  });
});

describe("LKPM submit worker counts: whole numbers only", () => {
  it.each([
    ["12,5", WORKER_DECIMAL_MESSAGE],
    ["1e3", WORKER_INVALID_MESSAGE],
    ["-1", WORKER_INVALID_MESSAGE],
  ])(
    "TKI typed %j keeps its text, shows %j, disables Submit and a forced submit sends nothing",
    async (typed, message) => {
      const { container } = render(<WorkspaceLKPMSubmitPage />);
      const tki = screen.getByPlaceholderText("Jumlah karyawan lokal");
      await chooseCompany();

      await userEvent.setup().type(tki, typed);

      expect(tki).toHaveValue(typed);
      expect(screen.getByText(message)).toBeInTheDocument();
      expect(submitButton()).toBeDisabled();
      await forceSubmitAndSettle(container);
      expect(postMock).not.toHaveBeenCalled();
    },
  );

  it("TKI typed 12 keystroke by keystroke submits 12", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const tki = screen.getByPlaceholderText("Jumlah karyawan lokal");
    // A text field, so the exact typed text is what state holds.
    expect(tki).toHaveAttribute("type", "text");

    await userEvent.setup().type(tki, "12");

    expect(tki).toHaveValue("12");
    expect(screen.queryByRole("alert")).toBeNull();
    await chooseCompany();
    expect(submitButton()).toBeEnabled();
    expect(await submitAndReadPayload(container)).toMatchObject({ tki: 12 });
  });
});

describe("LKPM submit amounts: a paste with more than one line is never joined", () => {
  it.each([
    ["an amount field", () => amountInputs(document.body)[0]],
    [
      "a revenue field",
      () =>
        screen
          .getByText("Pendapatan Triwulan")
          .parentElement!.querySelector("input")!,
    ],
  ])(
    "two lines pasted into %s are refused and nothing is sent",
    async (_name, field) => {
      const { container } = render(<WorkspaceLKPMSubmitPage />);
      const input = field();
      await chooseCompany();

      const user = userEvent.setup();
      await user.click(input);
      await user.paste("1500000\n2000000");

      expect(input).toHaveValue("");
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Paste one amount only",
      );
      expect(submitButton()).toBeDisabled();
      await forceSubmitAndSettle(container);
      expect(postMock).not.toHaveBeenCalled();
    },
  );

  it("two lines pasted into TKI are refused, the old count stays and nothing is sent", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const tki = screen.getByPlaceholderText("Jumlah karyawan lokal");
    await chooseCompany();

    const user = userEvent.setup();
    await user.type(tki, "3");
    await user.paste("12\r\n5");

    expect(tki).toHaveValue("3");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Paste one number only",
    );
    expect(submitButton()).toBeDisabled();
    await forceSubmitAndSettle(container);
    expect(postMock).not.toHaveBeenCalled();
  });

  it("a single-line paste after a refused one clears the message and sends 1500000", async () => {
    const { container } = render(<WorkspaceLKPMSubmitPage />);
    const investment = amountInputs(container)[0];
    await chooseCompany();

    const user = userEvent.setup();
    await user.click(investment);
    await user.paste("1500000\n2000000");
    expect(investment).toHaveValue("");

    await user.paste("1.500.000\n");

    expect(investment).toHaveValue("1.500.000");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(await submitAndReadPayload(container)).toMatchObject({
      building_domestic: 1500000,
    });
  });
});
