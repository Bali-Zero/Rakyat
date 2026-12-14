import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";
import FileMessageCard from "./FileMessageCard";

describe("FileMessageCard", () => {
  it("shows a type thumbnail, the file name, the document type and links to the Vault", () => {
    render(
      <FileMessageCard
        onWarm
        file={{
          label: "Passport",
          fileName: "passport.pdf",
          note: "for KITAS",
        }}
      />,
    );
    const card = screen.getByTestId("chat-file-card");
    expect(card.querySelector("a")?.getAttribute("href")).toBe("/portal/vault");
    expect(screen.getByTestId("chat-file-thumb")).toBeTruthy();
    expect(screen.getByTestId("chat-file-name").textContent).toBe(
      "passport.pdf",
    );
    expect(screen.getByTestId("chat-file-type").textContent).toContain(
      "Passport",
    );
    expect(card.querySelectorAll("p")).toHaveLength(1);
  });

  it("has no note paragraph when there is no note", () => {
    render(
      <FileMessageCard
        onWarm={false}
        file={{ label: "Photo", fileName: "a.png", note: null }}
      />,
    );
    expect(
      screen.getByTestId("chat-file-card").querySelectorAll("p"),
    ).toHaveLength(0);
  });
});
