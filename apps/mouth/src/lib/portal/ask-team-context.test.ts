import { describe, it, expect } from "vitest";
import { askTeamDraft, askTeamHref } from "./ask-team-context";

describe("ask-team-context", () => {
  it("links each portal page to Messages with its own section", () => {
    expect(askTeamHref("/portal")).toBe("/portal/messages?about=overview");
    expect(askTeamHref("/portal/visa")).toBe("/portal/messages?about=visa");
    expect(askTeamHref("/portal/companies/42")).toBe(
      "/portal/messages?about=companies",
    );
  });

  it("hides the icon on Messages itself and falls back without context", () => {
    expect(askTeamHref("/portal/messages")).toBeNull();
    expect(askTeamHref("/portal/chat")).toBeNull();
    expect(askTeamHref("/portal/unknown-page")).toBe("/portal/messages");
    expect(askTeamHref(null)).toBe("/portal/messages");
  });

  it("turns only known sections into a draft", () => {
    expect(askTeamDraft("visa")).toBe("About the Visa Status page: ");
    expect(askTeamDraft("overview")).toBe("About the Dashboard page: ");
    expect(askTeamDraft("<script>")).toBe("");
    expect(askTeamDraft("messages")).toBe("");
    expect(askTeamDraft(null)).toBe("");
  });
});
