import { describe, expect, it } from "vitest";
import type { ClientCompanyLink, ClientProfile } from "@/lib/api/crm/crm.types";
import { buildClientCompanyView } from "./client-company-view";

type Practice = ClientProfile["practices"][number];

const practice = (overrides: Partial<Practice>): Practice => ({
  id: 1,
  status: "in_progress",
  practice_type_code: "ZZ_COMPANY",
  practice_type_name: "Zz company practice",
  ...overrides,
});

const company = (
  companyId: number,
  companyName: string,
): ClientCompanyLink => ({
  link_id: companyId + 100,
  company_id: companyId,
  company_name: companyName,
  company_type: "PT PMA",
  role: "director",
  is_primary: false,
  status: "active",
});

describe("buildClientCompanyView", () => {
  it("GUILT D2: includes company practices and every practice with a subject", () => {
    const view = buildClientCompanyView(
      [
        practice({
          id: 1,
          practice_category: "company",
          subject_company_id: null,
        }),
        practice({
          id: 2,
          practice_category: "tax",
          subject_company_id: 10,
          subject_company_name: "Zz Company A",
        }),
        practice({
          id: 3,
          practice_category: "visa",
          subject_company_id: null,
        }),
      ],
      [company(10, "Zz Company A")],
    );

    expect(view.untied.open.map(({ id }) => id)).toEqual([1]);
    expect(view.byCompany.get(10)?.open.map(({ id }) => id)).toEqual([2]);
    expect(view.notLinked).toEqual([]);
  });

  it("GUILT D4: drops cancelled practices and separates completed and approved ones", () => {
    const view = buildClientCompanyView(
      [
        practice({ id: 1, subject_company_id: 10 }),
        practice({ id: 2, status: "completed", subject_company_id: 10 }),
        practice({ id: 3, status: "approved", subject_company_id: 10 }),
        practice({ id: 4, status: "cancelled", subject_company_id: 10 }),
        practice({ id: 5, status: "canceled", subject_company_id: 10 }),
      ],
      [company(10, "Zz Company A")],
    );

    expect(view.byCompany.get(10)?.open.map(({ id }) => id)).toEqual([1]);
    expect(view.byCompany.get(10)?.completed.map(({ id }) => id)).toEqual([
      2, 3,
    ]);
  });

  it("GUILT: keeps ended links and sorts subjects absent from every link", () => {
    const view = buildClientCompanyView(
      [
        practice({
          id: 4,
          subject_company_id: 40,
          subject_company_name: "Zz Ended Link",
        }),
        practice({
          id: 1,
          subject_company_id: 30,
          subject_company_name: "Zz Beta",
        }),
        practice({
          id: 2,
          subject_company_id: 20,
          subject_company_name: "zz alpha",
        }),
        practice({
          id: 3,
          subject_company_id: 10,
          subject_company_name: "Zz Alpha",
        }),
      ],
      [{ ...company(40, "Zz Ended Link"), status: "inactive" }],
    );

    expect(view.byCompany.get(40)?.open.map(({ id }) => id)).toEqual([4]);
    expect(view.notLinked.map(({ id }) => id)).toEqual([10, 20, 30]);
    expect(view.notLinked.map(({ name }) => name)).toEqual([
      "Zz Alpha",
      "zz alpha",
      "Zz Beta",
    ]);
  });

  it("sorts not-linked companies by name, not by id", () => {
    const view = buildClientCompanyView(
      [
        practice({
          id: 1,
          subject_company_id: 10,
          subject_company_name: "Zz Zulu",
        }),
        practice({
          id: 2,
          subject_company_id: 20,
          subject_company_name: "Zz Mike",
        }),
        practice({
          id: 3,
          subject_company_id: 30,
          subject_company_name: "Zz Alpha",
        }),
      ],
      [],
    );

    expect(view.notLinked.map(({ id }) => id)).toEqual([30, 20, 10]);
  });

  it("calls a not-linked company with a NULL or blank name by its id", () => {
    const view = buildClientCompanyView(
      [
        practice({
          id: 1,
          subject_company_id: 5,
          subject_company_name: "Zz Named",
        }),
        practice({
          id: 2,
          subject_company_id: 9,
          subject_company_name: "   ",
        }),
        practice({
          id: 3,
          subject_company_id: 8,
          subject_company_name: null,
        }),
      ],
      [],
    );

    expect(view.notLinked.map(({ name }) => name)).toEqual([
      "Company #8",
      "Company #9",
      "Zz Named",
    ]);
  });

  it("INNOCENCE: an older profile without the subject key draws nothing", () => {
    const view = buildClientCompanyView(
      [practice({ id: 1, practice_category: "company" })],
      [company(10, "Zz Company A")],
    );

    expect(view.supported).toBe(false);
    expect(view.byCompany.size).toBe(0);
    expect(view.notLinked).toEqual([]);
    expect(view.untied).toEqual({ open: [], completed: [] });
  });
});
