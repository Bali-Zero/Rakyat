import type { OutcomeCandidate, OutcomeSource } from "./outcome-view-model";

const catalogue = "6f5135f2-1f77-571f-88ed-26d1d2b9efba";
const visitLaw = "e76bf823-2b36-522f-b2f7-e51eb7715e44";

// Additional reading for the two documents explicitly named in the
// record. BPK dates checked on 2026-12-29. No change to decision refs.
const register = [
  {
    id: "UU 6/2011",
    url: "https://peraturan.bpk.go.id/Details/39140/uu-no-6-tahun-2011",
    from: "2011-05-05",
  },
  {
    id: "UU 63/2024",
    url: "https://peraturan.bpk.go.id/Details/304897/uu-no-63-tahun-2024",
    from: "2024-10-17",
  },
] as const;

// The engine joins evidence across an entire rule. The same record may
// support a condition on several visas without being a page for all of them.
function pageCode(source: OutcomeSource) {
  if (!source.primary || source.freshness !== "CURRENT") return;
  if (source.id === catalogue) {
    // A canonical URL that already ends in a visa code is insufficient.
    // The adapter must have resolved the matching PAGE locator itself.
    const code =
      /^https:\/\/www\.imigrasi\.go\.id\/wna\/daftar-visa-indonesia\/(B1|C1|C2|C6)$/.exec(
        source.url,
      )?.[1];
    return code === source.cataloguePageCode ? code : undefined;
  }
  if (source.authority !== "OFFICIAL_PORTAL") return;
  const code =
    /^https:\/\/www\.imigrasi\.go\.id\/id\/detail-visa\/([a-z]\d{1,2}[a-z]?)-[a-z0-9]+(?:-[a-z0-9]+)*\/?$/
      .exec(source.url)?.[1]
      .toUpperCase();
  const labels = source.title.match(/\([A-Z]\d{1,2}[A-Z]?\)/gi);
  return code && labels?.length === 1 && labels[0] === "(" + code + ")"
    ? code
    : undefined;
}

export function sourceList(
  sources: readonly OutcomeSource[],
  visible: readonly OutcomeCandidate[],
) {
  return sources
    .map((source) => {
      const code = pageCode(source);
      const cites = (c: OutcomeCandidate) =>
        c.decisionReasons.some((r) => r.sourceIds.includes(source.id));
      const shared =
        source.id === catalogue && visible.filter(cites).length !== 1;
      const index =
        code && !shared
          ? visible.findIndex((c) => c.code === code && cites(c))
          : -1;
      // The title still identifies the authority. Its former directory
      // redirected to a missing page on 29 December 2026.
      const unavailable =
        source.id === visitLaw &&
        /^https:\/\/www\.imigrasi\.go\.id\/id\/visa-kunjungan\/?$/.test(
          source.url,
        );
      return {
        source,
        code: index >= 0 ? code : undefined,
        catalogue: source.id === catalogue,
        unavailable,
        // A current rule-pack record is not a successful link check.
        dateKey: unavailable
          ? ("outcome.source_archive_dates" as const)
          : ("outcome.source_dates" as const),
        statusKey: unavailable
          ? (`outcome.source_record.${source.freshness}` as const)
          : (`outcome.freshness.${source.freshness}` as const),
        documents:
          unavailable &&
          source.primary &&
          source.authority === "PRIMARY_LAW" &&
          /^UU 6\/2011 jo\. UU 63\/2024 tentang Keimigrasian(?:$| — )/.test(
            source.title,
          )
            ? register
            : [],
        order: index < 0 ? visible.length : index,
      };
    })
    .sort((a, b) => a.order - b.order);
}
