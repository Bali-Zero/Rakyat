import { describe, expect, it } from "vitest";
import type { ClientRequiredDocument } from "@/lib/types/required-documents";
import {
  comesFromCase,
  comesFromText,
  isAskedOfClient,
  isOnFile,
  waitingText,
} from "./documentAsk";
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
describe("papers that come out of the case", () => {
  const from = { service: "Zz Permit", person: "Zz Client", is_client: true };
  it.each([
    ["pending", null, true, true, false],
    ["pending", { from_service: null }, true, false, false],
    ["rejected", null, true, false, true],
    ["uploaded", null, true, false, false],
    ["verified", null, true, false, false],
    ["pending", null, false, false, true],
  ] as const)(
    "%s, on file %o, waiting %s",
    (status, on_file, waiting, comes, asked) => {
      const item = {
        ...doc,
        status,
        on_file,
        comes_from: waiting ? from : null,
      };
      expect(comesFromCase(item)).toBe(comes);
      expect(isAskedOfClient(item)).toBe(asked);
    },
  );
  it.each([
    [from, "your Zz Permit"],
    [
      { ...from, is_client: false, person: "Zz Spouse" },
      "Zz Spouse's Zz Permit",
    ],
    [{ ...from, is_client: false, person: null }, "the Zz Permit in your case"],
    [{ ...from, service: null }, "another service in your case"],
  ])("names %o as %s", (comes_from, words) => {
    expect(comesFromText({ ...doc, comes_from })).toBe(words);
  });
  it("names one source, or says other services", () => {
    const one = { ...doc, comes_from: from };
    const other = {
      ...doc,
      id: 2,
      comes_from: { ...from, service: "Zz Stay Permit" },
    };
    const asked = { ...doc, id: 3 };
    expect(waitingText([one, { ...one, id: 4 }, asked])).toBe(
      "Waiting for your Zz Permit",
    );
    expect(waitingText([one, other])).toBe(
      "Waiting for other services in your case",
    );
    const notWaiting = [
      { ...other, id: 5, status: "uploaded" as const },
      { ...other, id: 6, on_file: { from_service: null } },
    ];
    expect(waitingText([one, ...notWaiting])).toBe(
      "Waiting for your Zz Permit",
    );
  });
});
