import type { ClientStay } from "@/lib/api/crm/crm.types";

/** What the client page says about the end of a stay: the server's word, never a paper's. */
export const stayEnd = (stay: ClientStay) =>
  stay.state === "known" ? stay.end : null;

export const staySource = (stay: ClientStay) =>
  stay.document_id === null
    ? "from the client card"
    : "from the permit on file";

/** The sentence for a stay with no end. `date` formats the one that is no longer it. */
export function stayWords(
  stay: ClientStay,
  date: (day: string) => string | null,
): { text: string; was: string | null } {
  const old = stay.old_date ? date(stay.old_date) : null;
  if (stay.state === "renewed")
    return {
      text: "Renewed: add the new permit",
      was: old && `was ${old}`,
    };
  if (stay.state === "closed") return { text: "Left Indonesia", was: null };
  if (stay.state === "entry")
    return {
      text: old
        ? `Last day to enter ${old}: add the arrival stamp`
        : "Add the arrival stamp",
      was: null,
    };
  if (stay.state === "misfiled")
    return { text: "The dated paper names someone else", was: null };
  return { text: "No date on file", was: null };
}
