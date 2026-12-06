/**
 * V8a: a note that names a catalogue service is offered that service's type.
 * Pure and local: the note never leaves the browser. The terms come from the backend
 * (`match_terms` of each catalogue service); the normalisation is the backend's, rule for rule.
 */

export const MAX_SUGGESTIONS = 4;

export interface SuggestCatalog {
  code: string;
  services: Array<{ code: string; name: string; match_terms?: string[] }>;
}

export interface TypeCandidate {
  code: string;
  name: string;
  categoryCode: string;
  term: string;
}

export interface TypeSuggestion {
  candidates: TypeCandidate[];
  tooMany: string | null;
}

export function normalise(text: string): string {
  return text
    .toLowerCase()
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

const NONE: TypeSuggestion = { candidates: [], tooMany: null };

export function suggestTypes(
  note: string,
  catalog: SuggestCatalog[],
): TypeSuggestion {
  const haystack = ` ${normalise(note)} `;
  if (haystack === "  ") return NONE;

  const found: TypeCandidate[] = [];
  for (const category of catalog) {
    for (const service of category.services) {
      let best = "";
      for (const raw of service.match_terms ?? []) {
        const term = normalise(raw);
        if (term.length > best.length && haystack.includes(` ${term} `)) {
          best = term;
        }
      }
      if (best) {
        found.push({
          code: service.code,
          name: service.name,
          categoryCode: category.code,
          term: best,
        });
      }
    }
  }

  const kept = found
    .filter(
      (c) =>
        !found.some(
          (o) =>
            o.term.length > c.term.length &&
            ` ${o.term} `.includes(` ${c.term} `),
        ),
    )
    .sort(
      (a, b) => b.term.length - a.term.length || a.name.localeCompare(b.name),
    );

  if (kept.length > MAX_SUGGESTIONS) {
    return { candidates: [], tooMany: kept[0].term };
  }
  return { candidates: kept, tooMany: null };
}
