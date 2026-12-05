import type { ClientRequiredDocument } from "@/lib/types/required-documents";

export function isOnFile(doc: ClientRequiredDocument): boolean {
  return (
    doc.status === "pending" &&
    typeof doc.on_file === "object" &&
    doc.on_file !== null
  );
}

/** A pending paper that comes out of another practice of the case; a paper on file is checked first. */
export function comesFromCase(doc: ClientRequiredDocument): boolean {
  return (
    doc.status === "pending" &&
    !isOnFile(doc) &&
    typeof doc.comes_from === "object" &&
    doc.comes_from !== null
  );
}

export function isAskedOfClient(doc: ClientRequiredDocument): boolean {
  return (
    doc.status === "rejected" ||
    (doc.status === "pending" && !isOnFile(doc) && !comesFromCase(doc))
  );
}

/** The service a waiting paper comes out of, in the client's words. */
export function comesFromText(doc: ClientRequiredDocument): string {
  const service = doc.comes_from?.service?.trim();
  if (!service) return "another service in your case";
  if (doc.comes_from?.is_client) return `your ${service}`;
  const person = doc.comes_from?.person?.trim();
  return person ? `${person}'s ${service}` : `the ${service} in your case`;
}

/** What a practice waits for when every paper still missing comes out of the case. */
export function waitingText(docs: ClientRequiredDocument[]): string {
  const sources = new Set(docs.filter(comesFromCase).map(comesFromText));
  return sources.size === 1
    ? `Waiting for ${[...sources][0]}`
    : "Waiting for other services in your case";
}
