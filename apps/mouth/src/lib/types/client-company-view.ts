import type { ClientCompanyLink, ClientProfile } from "@/lib/api/crm/crm.types";

export type CompanyViewPractice = ClientProfile["practices"][number];

export interface CompanyPracticeGroup {
  open: CompanyViewPractice[];
  completed: CompanyViewPractice[];
}

export interface NotLinkedCompany extends CompanyPracticeGroup {
  id: number;
  name: string;
}

export interface ClientCompanyView {
  supported: boolean;
  byCompany: Map<number, CompanyPracticeGroup>;
  notLinked: NotLinkedCompany[];
  untied: CompanyPracticeGroup;
}

const group = (): CompanyPracticeGroup => ({ open: [], completed: [] });

const add = (target: CompanyPracticeGroup, practice: CompanyViewPractice) => {
  if (["completed", "approved"].includes(practice.status.toLowerCase()))
    target.completed.push(practice);
  else target.open.push(practice);
};

export function buildClientCompanyView(
  practices: ClientProfile["practices"],
  companyLinks: ClientCompanyLink[],
): ClientCompanyView {
  const supported = practices.some((practice) =>
    Object.prototype.hasOwnProperty.call(practice, "subject_company_id"),
  );
  const empty: ClientCompanyView = {
    supported,
    byCompany: new Map<number, CompanyPracticeGroup>(),
    notLinked: [],
    untied: group(),
  };
  if (!supported) return empty;

  const linked = new Set(companyLinks.map(({ company_id }) => company_id));
  const noLongerLinked = new Map<number, NotLinkedCompany>();

  for (const practice of practices) {
    if (["cancelled", "canceled"].includes(practice.status.toLowerCase()))
      continue;
    const subjectId = practice.subject_company_id;
    if (subjectId == null && practice.practice_category !== "company") continue;
    if (subjectId == null) {
      add(empty.untied, practice);
      continue;
    }
    if (linked.has(subjectId)) {
      const target = empty.byCompany.get(subjectId) ?? group();
      add(target, practice);
      empty.byCompany.set(subjectId, target);
      continue;
    }
    const target = noLongerLinked.get(subjectId) ?? {
      id: subjectId,
      name: practice.subject_company_name?.trim() || `Company #${subjectId}`,
      ...group(),
    };
    add(target, practice);
    noLongerLinked.set(subjectId, target);
  }

  empty.notLinked = Array.from(noLongerLinked.values()).sort((a, b) => {
    const byName = a.name.toLowerCase().localeCompare(b.name.toLowerCase());
    return byName || a.id - b.id;
  });
  return empty;
}
