import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { translate as tr } from "../_lib/i18n";
import { VISA_ORACLE_RESUME_KEY } from "../_lib/resume-store";
import { OracleShell } from "./OracleShell";

describe("location at entry", () => {
  beforeEach(() => {
    sessionStorage.clear();
    localStorage.clear();
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_MODE", "OFF");
    vi.stubGlobal("fetch", vi.fn());
  });
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    sessionStorage.clear();
    localStorage.clear();
  });
  it("starts with a real, optional choice and takes an explicit answer exactly once", async () => {
    render(<OracleShell />);
    const group = await screen.findByRole("group", {
      name: tr("en", "q.in_indonesia"),
    });
    expect(group.querySelectorAll("input:checked")).toHaveLength(0);
    fireEvent.click(
      screen.getByRole("radio", { name: tr("en", "q.in_indonesia.opt.no") }),
    );
    expect(
      screen.queryByRole("heading", { name: tr("en", "q.holds_stay_permit") }),
    ).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(
      await screen.findByRole("heading", {
        name: tr("en", "q.holds_stay_permit"),
      }),
    ).toBeVisible();
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  });
  it("keeps a suggested location editable, discards the original sentence and stores only an explicit choice", async () => {
    render(<OracleShell />);
    fireEvent.click(
      await screen.findByRole("checkbox", { name: /save my interview/i }),
    );
    fireEvent.click(screen.getByText("Describe your plans"));
    const input = screen.getByRole("textbox");
    const phrase = "I'm in Indonesia now";
    fireEvent.change(input, { target: { value: phrase } });
    const choice = screen.getByRole("radio", {
      name: tr("en", "q.in_indonesia.opt.yes"),
    });
    expect(choice).toBeChecked();
    expect(screen.getByText(/suggested answer/i)).toBeVisible();
    fireEvent.click(
      screen.getByRole("radio", { name: tr("en", "q.in_indonesia.opt.no") }),
    );
    expect(choice).not.toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    await screen.findByRole("heading", {
      name: tr("en", "q.holds_stay_permit"),
    });
    await waitFor(() =>
      expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toContain(
        '"in_indonesia":"no"',
      ),
    );
    expect(
      JSON.stringify([
        localStorage,
        sessionStorage,
        document.body.innerText,
        location.href,
      ]),
    ).not.toContain(phrase);
    expect(fetch).not.toHaveBeenCalled();
  });
  it.each(["en", "id"] as const)(
    "keeps uncertainty explicit through the guided transition in %s",
    async (lang) => {
      render(<OracleShell initialLanguage={lang} />);
      fireEvent.click(await screen.findByRole("checkbox"));
      fireEvent.click(
        screen.getByRole("radio", { name: tr(lang, "notsure.trigger") }),
      );
      fireEvent.click(
        screen.getByRole("button", { name: tr(lang, "framing.cta") }),
      );
      await waitFor(() =>
        expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toContain(
          '"in_indonesia":"unsure"',
        ),
      );
      expect(
        screen.queryByRole("group", { name: tr(lang, "q.in_indonesia") }),
      ).toBeNull();
      expect(fetch).not.toHaveBeenCalled();
    },
  );
  it("keeps a location explicitly picked over a suggestion", async () => {
    render(<OracleShell />);
    fireEvent.click(await screen.findByText("Describe your plans"));
    const input = screen.getByRole("textbox");
    fireEvent.change(input, { target: { value: "I am in Indonesia" } });
    const yes = screen.getByRole("radio", {
      name: tr("en", "q.in_indonesia.opt.yes"),
    });
    expect(yes).toBeChecked();
    fireEvent.click(yes);
    fireEvent.change(input, { target: { value: "I am outside Indonesia" } });
    expect(yes).toBeChecked();
    expect(screen.queryByText(/suggested answer/i)).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("offers a purpose and day count only as hints on their questions", async () => {
    render(<OracleShell />);
    const click = async (name: RegExp) =>
      fireEvent.click(await screen.findByRole("button", { name }));
    fireEvent.click(await screen.findByText("Describe your plans"));
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "I'm outside Indonesia, a 1-day holiday" },
    });
    expect(screen.getByText(/short visit.*1 day$/i)).toBeVisible();
    await click(/^confirm and start$/i);
    await click(/^no$/i);
    fireEvent.change(await screen.findByRole("combobox"), {
      target: { value: "US" },
    });
    await click(/^add country$/i);
    await click(/^continue$/i);
    const date = document.querySelector('input[type="date"]');
    expect(date).toBeVisible();
    fireEvent.change(date!, { target: { value: "1990-01-01" } });
    await click(/see my options/i);
    const status = () =>
      document.querySelector(".oracle-question__hint[role=status]");
    await waitFor(() =>
      expect(status()).toHaveTextContent(tr("en", "q.category.opt.tourism")),
    );
    await click(/tourism.*short visit/i);
    expect(status()).toBeNull();
    await click(/one main purpose/i);
    const field = await screen.findByRole("textbox", { name: /./ });
    expect(status()).toHaveTextContent(/1 day$/);
    expect(field).toHaveValue("");
    expect(fetch).not.toHaveBeenCalled();
    expect(sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
  });

  it("requires confirmation of a local suggestion and withdraws it when the sentence changes", async () => {
    render(<OracleShell initialLanguage="id" />);
    fireEvent.click(await screen.findByText("Jelaskan rencana Anda"));
    const input = screen.getByRole("textbox");
    fireEvent.change(input, {
      target: { value: "Saya di luar Indonesia, liburan 21 hari" },
    });
    expect(
      screen.getByRole("button", { name: "Konfirmasi dan mulai" }),
    ).toBeVisible();
    expect(
      screen.getByRole("radio", { name: tr("id", "q.in_indonesia.opt.no") }),
    ).toBeChecked();
    expect(
      screen.getByText(/Wisata & kunjungan singkat · 21 hari/),
    ).toBeVisible();
    fireEvent.change(input, { target: { value: "Konsultasi pajak" } });
    expect(
      screen.getByRole("link", { name: "Lihat layanan pajak" }),
    ).toHaveAttribute("href", "/services/tax");
    expect(
      screen.getByRole("radio", { name: tr("id", "q.in_indonesia.opt.no") }),
    ).not.toBeChecked();
    fireEvent.change(input, { target: { value: "Saya di Indonesia" } });
    fireEvent.click(
      screen.getByRole("button", { name: "Konfirmasi dan mulai" }),
    );
    expect(
      await screen.findByRole("heading", { name: tr("id", "q.permit_expiry") }),
    ).toBeVisible();
    expect(fetch).not.toHaveBeenCalled();
  });
});
