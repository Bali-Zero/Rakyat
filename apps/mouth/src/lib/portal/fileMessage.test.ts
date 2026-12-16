import { describe, it, expect } from "vitest";
import { buildFileMessage, fileKind, parseFileMessage } from "./fileMessage";

describe("fileMessage", () => {
  it("round-trips label, file name and note", () => {
    const content = buildFileMessage({
      label: "Passport",
      fileName: "scan 1.pdf",
      note: " for KITAS ",
    });
    expect(parseFileMessage(content)).toEqual({
      label: "Passport",
      fileName: "scan 1.pdf",
      note: "for KITAS",
    });
  });

  it("reads bubbles already sent by #1922 (with and without a note)", () => {
    expect(parseFileMessage("📎 Photo: a.png\n(Saved to Vault)")).toEqual({
      label: "Photo",
      fileName: "a.png",
      note: null,
    });
    expect(
      parseFileMessage(
        "📎 Bank Statement: b.pdf\nline 1\nline 2\n(Saved to Vault)",
      )?.note,
    ).toBe("line 1\nline 2");
  });

  it("leaves ordinary messages alone", () => {
    expect(parseFileMessage("Hello team")).toBeNull();
    expect(parseFileMessage("📎 Passport: a.pdf")).toBeNull();
    expect(parseFileMessage("📎 no separator\n(Saved to Vault)")).toBeNull();
    expect(parseFileMessage("Passport: a.pdf\n(Saved to Vault)")).toBeNull();
  });

  it("picks a thumbnail kind from the extension", () => {
    expect(fileKind("A.PDF")).toBe("pdf");
    expect(fileKind("x.jpeg")).toBe("image");
    expect(fileKind("cv.docx")).toBe("doc");
    expect(fileKind("noext")).toBe("file");
  });
});
