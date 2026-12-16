import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AccountingCompany } from "@/lib/api/workspace/accounting.api";
import {
  AccountingPeriodContext,
  OCTOBER_PERIOD,
  SINCE_NOVEMBER,
} from "../_components/accountingPeriod";
import {
  companyCount,
  companyCoverage,
  CompanyStrip,
  type CompaniesState,
} from "../_components/CompanyStrip";

const row = (over: Partial<AccountingCompany>): AccountingCompany => ({
  key: "satu",
  company_name: "PT CONTOH SATU",
  bank_name: "BANK SATU",
  account_number: "000111",
  data_through: "2026-12-03",
  statements: 1,
  to_reconcile: 13,
  ...over,
});
const LONG = "PT CONTOH NAMA PERUSAHAAN YANG SANGAT PANJANG SEKALI INDONESIA";
const state = (...rows: AccountingCompany[]): CompaniesState => ({
  status: "ok",
  rows,
});
const draw = (
  companies: CompaniesState,
  props: Partial<Parameters<typeof CompanyStrip>[0]> = {},
  period?: typeof SINCE_NOVEMBER,
) =>
  render(
    <AccountingPeriodContext.Provider value={period}>
      <CompanyStrip
        companies={companies}
        selected={null}
        onSelect={vi.fn()}
        {...props}
      />
    </AccountingPeriodContext.Provider>,
  );
const card = (key: string) => screen.getByTestId(`cc-company-${key}`);
const count = (key: string) => screen.queryByTestId(`cc-company-count-${key}`);

describe("CompanyStrip card", () => {
  it("shows the count and the day for a company with data and work", () => {
    draw(state(row({})), {}, SINCE_NOVEMBER);
    expect(count("satu")).toHaveTextContent(/^13 to do$/);
    expect(card("satu")).toHaveTextContent("Data through Thu 3 Dec");
    expect(card("satu")).not.toHaveTextContent("reconcile");
  });

  it("says All done when every date is shown and nothing waits", () => {
    draw(state(row({ to_reconcile: 0 })));
    expect(count("satu")).toHaveTextContent(/^All done$/);
  });

  it("says nothing to do in a chosen period when nothing waits", () => {
    draw(state(row({ to_reconcile: 0 })), {}, SINCE_NOVEMBER);
    expect(count("satu")).toHaveTextContent(/^Nothing to do in this period$/);
    expect(count("all")).toHaveTextContent(/^Nothing to do in this period$/);
  });

  it("shows the count and the no-statement line when transfers wait with no statement", () => {
    draw(state(row({ data_through: null })), {}, OCTOBER_PERIOD);
    expect(count("satu")).toHaveTextContent(/^13 to do$/);
    expect(card("satu")).toHaveTextContent("No statement in this period");
  });

  it("names the period when one is chosen and has no count when nothing waits", () => {
    draw(state(row({ data_through: null, to_reconcile: 0 })), {}, OCTOBER_PERIOD);
    expect(card("satu")).toHaveTextContent("No statement in this period");
    expect(count("satu")).toBeNull();
  });

  it("says No statement yet when every date is shown", () => {
    draw(state(row({ data_through: null, to_reconcile: 0 })));
    expect(card("satu")).toHaveTextContent("No statement yet");
    expect(count("satu")).toBeNull();
  });

  it("never cuts the name and cuts only the bank line", () => {
    draw(state(row({ company_name: LONG })));
    const name = screen.getByTestId("cc-company-satu-name");
    expect(name).toHaveTextContent(LONG);
    expect(name.className).not.toMatch(/truncate/);
    const bank = within(card("satu")).getByTitle("BANK SATU · 000111");
    expect(bank).toHaveTextContent("BANK SATU · 000111");
    expect(bank.className).toMatch(/truncate/);
    expect(count("satu")?.className).not.toMatch(/truncate/);
  });

  it("has no bank line when bank and account are missing", () => {
    draw(state(row({ bank_name: null, account_number: null })));
    expect(card("satu").querySelector("[title]")).toBeNull();
  });
});

describe("CompanyStrip All card", () => {
  it("shows the name, the sum and the number of accounts", () => {
    draw(state(row({}), row({ key: "dua", to_reconcile: 2 })));
    expect(card("all")).toHaveTextContent("All companies");
    expect(count("all")).toHaveTextContent(/^15 to do$/);
    expect(card("all")).toHaveTextContent("2 bank accounts");
  });

  it("says All done when every date is shown and the sum is 0", () => {
    draw(state(row({ to_reconcile: 0 })));
    expect(count("all")).toHaveTextContent(/^All done$/);
  });

  it("claims no zero when no company has a statement", () => {
    const none = state(
      row({ to_reconcile: 0, data_through: null }),
      row({ key: "dua", to_reconcile: 0, data_through: null }),
    );
    const { unmount } = draw(none, {}, OCTOBER_PERIOD);
    expect(count("all")).toBeNull();
    expect(card("all")).toHaveTextContent("2 bank accounts");
    unmount();
    draw(none);
    expect(count("all")).toBeNull();
  });

  it("says its zero as soon as one company has a statement", () => {
    const one = state(
      row({ to_reconcile: 0 }),
      row({ key: "dua", to_reconcile: 0, data_through: null }),
    );
    const { unmount } = draw(one, {}, OCTOBER_PERIOD);
    expect(count("all")).toHaveTextContent(/^Nothing to do in this period$/);
    unmount();
    draw(one);
    expect(count("all")).toHaveTextContent(/^All done$/);
  });

  it("shows the sum when transfers wait and no company has a statement", () => {
    draw(state(row({ data_through: null })), {}, OCTOBER_PERIOD);
    expect(count("all")).toHaveTextContent(/^13 to do$/);
  });
});

describe("CompanyStrip pick", () => {
  it("reserves a radio mark in every card and dots the selected card only", () => {
    draw(state(row({}), row({ key: "dua" })), { selected: "dua" });
    expect(screen.getAllByTestId("cc-company-mark")).toHaveLength(3);
    expect(screen.getAllByTestId("cc-company-dot")).toHaveLength(1);
    expect(within(card("dua")).getByTestId("cc-company-dot")).toBeInTheDocument();
    expect(screen.queryByTestId("cc-company-tick")).toBeNull();
    expect(card("dua")).toHaveAttribute("aria-checked", "true");
    expect(card("satu")).toHaveAttribute("aria-checked", "false");
  });

  it("carries the palette class on its root", () => {
    draw(state(row({})));
    expect(screen.getByTestId("cc-companies")).toHaveClass("cc-root");
  });

  it("disables every card while locked", () => {
    draw(state(row({})), { locked: true });
    expect(card("all")).toBeDisabled();
    expect(card("satu")).toBeDisabled();
  });

  it("passes the key on a click", () => {
    const onSelect = vi.fn();
    draw(state(row({})), { onSelect });
    fireEvent.click(card("satu"));
    expect(onSelect).toHaveBeenCalledWith("satu");
  });

  it("does not clear the selected company without an All card", () => {
    const onSelect = vi.fn();
    draw(state(row({})), { allowAll: false, selected: "satu", onSelect });
    fireEvent.click(card("satu"));
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("selects another company without an All card", () => {
    const onSelect = vi.fn();
    draw(
      state(row({}), row({ key: "dua" })),
      { allowAll: false, selected: "satu", onSelect },
    );
    fireEvent.click(card("dua"));
    expect(onSelect).toHaveBeenCalledWith("dua");
  });

  it("clears the selected company when an All card is available", () => {
    const onSelect = vi.fn();
    draw(state(row({})), { selected: "satu", onSelect });
    fireEvent.click(card("satu"));
    expect(onSelect).toHaveBeenCalledWith(null);
  });
});

describe("CompanyStrip options", () => {
  it("count false leaves no count element", () => {
    draw(state(row({})), { count: false });
    expect(count("satu")).toBeNull();
    expect(count("all")).toBeNull();
  });

  it("namesOnly leaves the company name as each card's text", () => {
    draw(state(row({}), row({ key: "dua", company_name: "CV CONTOH DUA" })), {
      namesOnly: true,
      allowAll: false,
    });
    expect(card("satu").textContent).toBe("PT CONTOH SATU");
    expect(card("dua").textContent).toBe("CV CONTOH DUA");
  });

  it("does not constrain the company name to one line", () => {
    draw(state(row({ company_name: LONG })), { allowAll: false, namesOnly: true });
    expect(screen.getByTestId("cc-company-satu-name").className).not.toMatch(
      /truncate|whitespace-nowrap|text-ellipsis|overflow-hidden|line-clamp/,
    );
  });

  it("names the radiogroup Company by default and by labelledBy when given", () => {
    const { unmount } = draw(state(row({})));
    expect(screen.getByRole("radiogroup", { name: "Company" })).toHaveAttribute(
      "aria-label",
      "Company",
    );
    unmount();
    render(
      <>
        <p id="cash-company-question">Which company received the cash?</p>
        <CompanyStrip
          companies={state(row({}))}
          selected={null}
          labelledBy="cash-company-question"
          onSelect={vi.fn()}
        />
      </>,
    );
    expect(
      screen.getByRole("radiogroup", { name: "Which company received the cash?" }),
    ).not.toHaveAttribute("aria-label");
  });
});

describe("companyCount and companyCoverage", () => {
  it("follow the rules of the card", () => {
    expect(companyCount(row({}))).toBe("13 to do");
    expect(companyCount(row({ to_reconcile: 0 }), SINCE_NOVEMBER)).toBe(
      "Nothing to do in this period",
    );
    expect(companyCount(row({ to_reconcile: 0 }), OCTOBER_PERIOD)).toBe(
      "Nothing to do in this period",
    );
    expect(companyCount(row({ to_reconcile: 0 }), undefined)).toBe("All done");
    expect(companyCount(row({ data_through: null }))).toBe("13 to do");
    expect(companyCount(row({ data_through: null, to_reconcile: 0 }), SINCE_NOVEMBER)).toBeNull();
    expect(companyCoverage(row({}), undefined)).toBe("Data through Thu 3 Dec");
    expect(companyCoverage(row({ data_through: null }), OCTOBER_PERIOD)).toBe(
      "No statement in this period",
    );
    expect(companyCoverage(row({ data_through: null }), undefined)).toBe(
      "No statement yet",
    );
  });
});

describe("CompanyStrip fold on a phone", () => {
  const two = () =>
    state(
      row({}),
      row({ key: "dua", company_name: "PT CONTOH DUA", to_reconcile: 2 }),
    );
  const fold = () => screen.getByTestId("cc-companies-fold");
  const strip = () => screen.getByTestId("cc-companies");

  it("folds the cards into one line under md: the picked company and its count", () => {
    draw(two(), { foldOnPhone: true }, SINCE_NOVEMBER);
    expect(fold()).toHaveClass("md:hidden");
    expect(fold()).toHaveTextContent("All companies · 15 to do");
    expect(fold()).toHaveAttribute("aria-expanded", "false");
    expect(fold()).toHaveAttribute("aria-controls", "cc-companies");
    expect(strip()).toHaveAttribute("id", "cc-companies");
    expect(strip()).toHaveClass("max-md:hidden");
  });

  it("a tap opens the cards, a pick folds them again on the picked company", () => {
    const onSelect = vi.fn();
    const view = draw(two(), { foldOnPhone: true, onSelect }, SINCE_NOVEMBER);
    fireEvent.click(fold());
    expect(fold()).toHaveAttribute("aria-expanded", "true");
    expect(strip()).not.toHaveClass("max-md:hidden");
    fireEvent.click(card("dua"));
    expect(onSelect).toHaveBeenCalledWith("dua");
    expect(fold()).toHaveAttribute("aria-expanded", "false");
    expect(strip()).toHaveClass("max-md:hidden");
    view.rerender(
      <AccountingPeriodContext.Provider value={SINCE_NOVEMBER}>
        <CompanyStrip
          companies={two()}
          selected="dua"
          foldOnPhone
          onSelect={onSelect}
        />
      </AccountingPeriodContext.Provider>,
    );
    expect(fold()).toHaveTextContent("PT CONTOH DUA · 2 to do");
  });

  it("claims no zero the All card does not claim", () => {
    draw(
      state(row({ data_through: null, to_reconcile: 0 })),
      { foldOnPhone: true },
      SINCE_NOVEMBER,
    );
    expect(fold()).toHaveTextContent("All companies");
    expect(fold()).not.toHaveTextContent(/to do|All done/);
  });

  it("a picked company with no statement folds with the card's own words", () => {
    draw(
      state(
        row({}),
        row({
          key: "dua",
          company_name: "PT CONTOH DUA",
          data_through: null,
          to_reconcile: 0,
        }),
      ),
      { foldOnPhone: true, selected: "dua" },
      SINCE_NOVEMBER,
    );
    expect(count("dua")).toBeNull();
    expect(fold()).toHaveTextContent(/^Company: PT CONTOH DUA\u25BE$/);
    expect(fold()).not.toHaveTextContent(/to do|Nothing|All done/);
  });

  it("is read as the company line, and a pick puts the focus back on it", () => {
    draw(two(), { foldOnPhone: true }, SINCE_NOVEMBER);
    expect(
      screen.getByRole("button", {
        name: /^Company: All companies · 15 to do/,
      }),
    ).toBe(fold());
    fireEvent.click(fold());
    card("dua").focus();
    fireEvent.click(card("dua"));
    expect(fold()).toHaveFocus();
  });

  it("cannot open while locked", () => {
    draw(two(), { foldOnPhone: true, locked: true });
    expect(fold()).toBeDisabled();
  });

  it("without foldOnPhone there is no fold and the cards never hide", () => {
    draw(two());
    expect(screen.queryByTestId("cc-companies-fold")).toBeNull();
    expect(strip()).not.toHaveClass("max-md:hidden");
    expect(strip()).not.toHaveAttribute("id");
  });
});
