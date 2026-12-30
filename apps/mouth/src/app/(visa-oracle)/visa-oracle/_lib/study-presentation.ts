import type { OutcomeViewModel } from "./outcome-view-model";
import type { OracleFacts } from "./tree";

const classification =
  "https://kemenimipas.go.id/attachments/2025/peraturan/20250813_09_Kepmen_No_M.IP-08.GR.01.01_Th_2025_Tentang_Klasifikasi_Visa.pdf";

const programmes = [
  {
    question: "study_kek_campus",
    title: "education.e30e.title",
    clarification: "education.e30e.unknown",
    documents: "education.e30e.documents",
    decree: classification + "#page=59",
    rule: "https://www.peraturan.go.id/files/bn959-2021.pdf#page=15",
    ruleTitle: "education.kek_rule",
  },
  {
    question: "study_formal_exchange",
    title: "education.e30f.title",
    clarification: "education.e30f.unknown",
    documents: "education.e30f.documents",
    decree: classification + "#page=60",
    rule: "https://www.peraturan.go.id/files/permenkumham-no-22-tahun-2023.pdf#page=29",
    ruleTitle: "education.study_rule",
  },
] as const;

// State, reasons, assessment reference and notices still belong to the engine.
// An ordinary school/university candidate cannot price a specialised programme.
export function getStudyPresentation(
  outcome: OutcomeViewModel,
  facts: OracleFacts,
) {
  const items = programmes
    .filter(
      ({ question }) =>
        facts.category === "study" &&
        ["yes", "unknown"].includes(facts[question]),
    )
    .map((item) => ({
      ...item,
      needsClarification: facts[item.question] === "unknown",
    }));
  const eligible = items.length
    ? outcome.candidates.filter(
        ({ code }) => !["E30", "E30A", "E30B"].includes(code),
      )
    : outcome.candidates;
  // Consumers share this list, including print and the copied summary.
  // Keep the signed candidate list intact on the assessment itself.
  const familyCheck =
    outcome.state === "SUPPORTED_CANDIDATES" ? outcome.familyCheck : undefined;
  const candidates = familyCheck
    ? eligible.filter((c) => c.code === "C1")
    : eligible;
  const primary =
    outcome.state === "SUPPORTED_CANDIDATES" &&
    items.length > 0 &&
    candidates.length === 0;
  return { items, candidates, primary, familyCheck };
}
