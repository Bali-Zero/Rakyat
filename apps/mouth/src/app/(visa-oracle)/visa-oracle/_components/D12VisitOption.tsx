import { ExternalLink } from "lucide-react";
import { mapStayDays } from "../_lib/fact-mapper";
import { D12_MAX_STAY_DAYS, type Language } from "../_lib/flow";
import { translate } from "../_lib/i18n";
import { CATEGORY_KEYS, type OracleFacts } from "../_lib/tree";

export function D12VisitOption({
  language,
  facts,
  onSelectCategory,
}: {
  language: Language;
  facts: OracleFacts;
  onSelectCategory?: (category: string) => void;
}) {
  const stay = mapStayDays(facts);
  if (
    stay.status !== "KNOWN" ||
    stay.value <= 100 ||
    !CATEGORY_KEYS.some((key) => key !== "tourism" && key === facts.category)
  ) {
    return null;
  }

  return (
    <aside aria-labelledby="oracle-d12-visit-title">
      <h2 id="oracle-d12-visit-title" className="oracle-outcome__section-title">
        {translate(language, "d12_visit.title")}
      </h2>
      <p>{translate(language, "d12_visit.scope")}</p>
      {stay.value > D12_MAX_STAY_DAYS && (
        <p>{translate(language, "d12_visit.over_max")}</p>
      )}
      <ul className="oracle-source-list">
        <li>
          <a
            href="https://www.imigrasi.go.id/wna/daftar-visa-indonesia/D12"
            target="_blank"
            rel="noopener noreferrer"
          >
            {translate(language, "d12_visit.link")}{" "}
            <ExternalLink aria-hidden="true" size={14} />
          </a>
        </li>
      </ul>
      {onSelectCategory && (
        <button
          type="button"
          className="oracle-question__back"
          onClick={() => onSelectCategory("business")}
        >
          {translate(language, "d12_visit.reassess")}
        </button>
      )}
    </aside>
  );
}
