import { describe, expect, it } from "vitest";
import type { ClientRequiredDocument } from "@/lib/types/required-documents";
import { isAskedOfClient, isOnFile } from "./documentAsk";
const doc: ClientRequiredDocument = {
  id: 1,
  practice_id: 1,
  process_name: "Zz Service",
  process_status: "waiting_documents",
  document_type: "zz_paper",
  document_label: "Zz Paper",
  description: null,
  is_required: true,
  uploaded_by_client: false,
  status: "pending",
  client_notes: null,
};
describe("document predicates", () => {
  it.each([
    ["pending", true, true, false],
    ["pending", false, false, true],
    ["rejected", true, false, true],
    ["rejected", false, false, true],
    ["uploaded", true, false, false],
    ["uploaded", false, false, false],
    ["verified", true, false, false],
    ["verified", false, false, false],
  ] as const)("%s with mark %s", (status, mark, onFile, asked) => {
    const item = {
      ...doc,
      status,
      ...(mark ? { on_file: { from_service: null } } : {}),
    };
    expect(isOnFile(item)).toBe(onFile);
    expect(isAskedOfClient(item)).toBe(asked);
  });
});
