import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import FileSendFlow from "./FileSendFlow";

const upload = vi.hoisted(() => vi.fn());

vi.mock("@/hooks/useVaultUpload", () => ({
  useVaultUpload: () => ({
    state: { status: "idle" },
    upload,
    reset: vi.fn(),
    retry: vi.fn(),
    canRetry: false,
  }),
}));

vi.mock("@/lib/api", () => ({
  api: {
    portal: {
      listMatters: async () => ({
        matters: [{ id: 7, status: "waiting_documents", title: "Visit" }],
      }),
    },
  },
}));

async function attachment() {
  const user = userEvent.setup();
  render(<FileSendFlow practiceId={7} onSubmitMessage={vi.fn()} />);
  await user.upload(
    screen.getByTestId("chat-attach-input"),
    new File(["synthetic"], "example.pdf", { type: "application/pdf" }),
  );
  const type = await screen.findByTestId("doc-type-photo");
  return { user, type };
}

describe("Chat attachment keyboard controls", () => {
  beforeEach(() => upload.mockReset());

  it("activates the focused type and Back without sending the document", async () => {
    const { user, type } = await attachment();
    type.focus();
    await user.keyboard("{Enter}");
    expect(screen.getByTestId("step-note")).toBeTruthy();
    screen.getByRole("button", { name: /Back/ }).focus();
    await user.keyboard("{Enter}");
    expect(upload).not.toHaveBeenCalled();
    expect(screen.getByTestId("step-type")).toBeTruthy();
  });

  it("does not turn Enter on Back into Send after a pointer selection", async () => {
    const { user, type } = await attachment();
    await user.click(type);
    screen.getByRole("button", { name: /Back/ }).focus();
    await user.keyboard("{Enter}");
    expect(upload).not.toHaveBeenCalled();
    expect(screen.getByTestId("step-type")).toBeTruthy();
  });

  it("sends once from the note field after text composition has ended", async () => {
    const { user, type } = await attachment();
    await user.click(type);
    const note = screen.getByRole("textbox");
    await user.type(note, "Requested file");
    fireEvent.keyDown(note, { key: "Enter", isComposing: true });
    fireEvent.keyDown(note, { key: "Enter", repeat: true });
    await user.keyboard("{Shift>}{Enter}{/Shift}");
    expect(upload).not.toHaveBeenCalled();
    await user.keyboard("{Enter}");
    expect(upload).toHaveBeenCalledTimes(1);
    expect(upload).toHaveBeenCalledWith(expect.any(File), {
      documentType: "photo",
      practiceId: 7,
      purpose: "Requested file",
    });
  });
});
