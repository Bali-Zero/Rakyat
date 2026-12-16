import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Practice } from "@/lib/api/crm/crm.types";
import { PracticeHiddenNotice } from "./PracticeHiddenNotice";

const { mockUpdate } = vi.hoisted(() => ({ mockUpdate: vi.fn() }));

vi.mock("@/lib/api", () => ({
  api: { crm: { updatePractice: mockUpdate } },
}));

const NOTE =
  "Linked by the typed e-mail only, to be confirmed. Hidden from the client portal until the team confirms it.";

type Held = Pick<Practice, "id" | "client_visible" | "internal_notes">;
const held = (extra: Partial<Held> = {}): Held => ({ id: 5, ...extra });

describe("PracticeHiddenNotice", () => {
  let confirm: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    vi.clearAllMocks();
    confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
  });
  afterEach(() => confirm.mockRestore());

  it("says it is hidden and shows the note as plain text", () => {
    render(
      <PracticeHiddenNotice
        practice={held({
          client_visible: false,
          internal_notes: `<b>${NOTE}</b>`,
        })}
        canEdit
        onShown={vi.fn()}
      />,
    );
    expect(
      screen.getByRole("heading", { name: "Hidden from the client portal" }),
    ).toBeInTheDocument();
    expect(screen.getByText(`<b>${NOTE}</b>`)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Show it to the client" }),
    ).toBeEnabled();
  });

  it("is still shown without a note", () => {
    render(
      <PracticeHiddenNotice
        practice={held({ client_visible: false, internal_notes: null })}
        canEdit
        onShown={vi.fn()}
      />,
    );
    expect(screen.getByTestId("practice-hidden-notice")).toBeInTheDocument();
    expect(screen.queryByText(/Linked by/)).not.toBeInTheDocument();
  });

  it.each([
    ["true", { client_visible: true }],
    ["null", { client_visible: null }],
    ["absent", {}],
  ])("draws nothing when client_visible is %s", (_n, extra) => {
    const { container } = render(
      <PracticeHiddenNotice
        practice={held({ ...extra, internal_notes: NOTE })}
        canEdit
        onShown={vi.fn()}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("has no button for someone who cannot edit", () => {
    render(
      <PracticeHiddenNotice
        practice={held({ client_visible: false })}
        canEdit={false}
        onShown={vi.fn()}
      />,
    );
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("on yes sends only client_visible and hands the saved practice back", async () => {
    const user = userEvent.setup();
    const onShown = vi.fn();
    mockUpdate.mockResolvedValue({ id: 5, client_visible: true });
    render(
      <PracticeHiddenNotice
        practice={held({ client_visible: false })}
        canEdit
        onShown={onShown}
      />,
    );
    await user.click(
      screen.getByRole("button", { name: "Show it to the client" }),
    );
    expect(confirm).toHaveBeenCalledWith(
      "Show this practice in the client's portal? The client will see it and its next status changes.",
    );
    await waitFor(() => expect(onShown).toHaveBeenCalledTimes(1));
    expect(mockUpdate).toHaveBeenCalledTimes(1);
    expect(mockUpdate).toHaveBeenCalledWith(5, { client_visible: true });
    expect(onShown.mock.calls[0][0].client_visible).toBe(true);
  });

  it("on cancel calls nothing", async () => {
    const user = userEvent.setup();
    confirm.mockReturnValue(false);
    const onShown = vi.fn();
    render(
      <PracticeHiddenNotice
        practice={held({ client_visible: false })}
        canEdit
        onShown={onShown}
      />,
    );
    await user.click(
      screen.getByRole("button", { name: "Show it to the client" }),
    );
    expect(mockUpdate).not.toHaveBeenCalled();
    expect(onShown).not.toHaveBeenCalled();
  });

  it("on failure says so and keeps the notice", async () => {
    const user = userEvent.setup();
    const onShown = vi.fn();
    mockUpdate.mockRejectedValue(new Error("boom"));
    render(
      <PracticeHiddenNotice
        practice={held({ client_visible: false })}
        canEdit
        onShown={onShown}
      />,
    );
    await user.click(
      screen.getByRole("button", { name: "Show it to the client" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not show it to the client",
    );
    expect(onShown).not.toHaveBeenCalled();
    expect(screen.getByTestId("practice-hidden-notice")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Show it to the client" }),
    ).toBeEnabled();
  });

  it("a double click makes one call and the button is disabled meanwhile", async () => {
    const user = userEvent.setup();
    let finish!: (p: Partial<Practice>) => void;
    mockUpdate.mockReturnValue(new Promise((resolve) => (finish = resolve)));
    render(
      <PracticeHiddenNotice
        practice={held({ client_visible: false })}
        canEdit
        onShown={vi.fn()}
      />,
    );
    const button = screen.getByRole("button", {
      name: "Show it to the client",
    });
    await user.dblClick(button);
    expect(mockUpdate).toHaveBeenCalledTimes(1);
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(button).toBeDisabled();
    finish({ id: 5, client_visible: true });
    await waitFor(() => expect(button).toBeEnabled());
  });

  it("moves focus to the practice title, not to the invisible one of the layout, when the notice goes away", async () => {
    const user = userEvent.setup();
    mockUpdate.mockResolvedValue({ id: 5, client_visible: true });
    function Page() {
      const [p, setP] = React.useState<Held>(held({ client_visible: false }));
      return (
        <>
          <h1 id="bz-page-title" className="sr-only">
            Process
          </h1>
          <h1>Title</h1>
          <PracticeHiddenNotice
            practice={p}
            canEdit
            onShown={(u) => setP({ ...p, client_visible: u.client_visible })}
          />
        </>
      );
    }
    render(<Page />);
    await user.click(
      screen.getByRole("button", { name: "Show it to the client" }),
    );
    await waitFor(() =>
      expect(screen.queryByTestId("practice-hidden-notice")).toBeNull(),
    );
    expect(screen.getByRole("heading", { name: "Title" })).toHaveFocus();
  });
});
