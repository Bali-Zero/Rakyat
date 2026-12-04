import type { ClientRequiredDocument } from "@/lib/types/required-documents";

export function isOnFile(doc: ClientRequiredDocument): boolean {
  return (
    doc.status === "pending" &&
    typeof doc.on_file === "object" &&
    doc.on_file !== null
  );
}

export function isAskedOfClient(doc: ClientRequiredDocument): boolean {
  return (
    doc.status === "rejected" || (doc.status === "pending" && !isOnFile(doc))
  );
}
