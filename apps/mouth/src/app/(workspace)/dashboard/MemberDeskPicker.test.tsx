import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DESK_MEMBERS_PATH, MemberDeskPicker } from "./MemberDeskPicker";

const mocks = vi.hoisted(() => ({
  identity: { sub: "viewer", epoch: 1 },
  request: vi.fn(),
}));
vi.mock("@/lib/auth/session-identity", () => ({
  useSessionIdentity: () => mocks.identity,
  acceptResponse: (
    res: { sentSub: string },
    identity: { sub: string },
    owner?: string,
  ) => res.sentSub === identity.sub && (!owner || owner === identity.sub),
}));
vi.mock("@/lib/api", () => ({ api: { requestWithCredential: mocks.request } }));

const answer = (viewer = "viewer") => ({
  sentSub: "viewer",
  data: {
    viewer_team_member_id: viewer,
    members: [
      { team_member_id: "m2", name: "Zed", role: "Consultant" },
      { team_member_id: "viewer", name: "Me Myself", role: "Owner" },
      { team_member_id: "m1", name: "Abe", role: null },
      { team_member_id: "m3", name: null, role: null },
    ],
  },
});

describe("MemberDeskPicker", () => {
  beforeEach(() => vi.clearAllMocks());

  it("lists the other members by name and reports the pick", async () => {
    mocks.request.mockResolvedValue(answer());
    const onSelect = vi.fn();
    render(<MemberDeskPicker selected={null} onSelect={onSelect} />);
    const select = await screen.findByLabelText("Whose desk to show");
    expect(mocks.request).toHaveBeenCalledWith(DESK_MEMBERS_PATH);
    expect(
      Array.from(select.querySelectorAll("option")).map((o) => o.textContent),
    ).toEqual(["Me", "Abe", "Unnamed member", "Zed"]);
    fireEvent.change(select, { target: { value: "m1" } });
    expect(onSelect).toHaveBeenCalledWith({ id: "m1", name: "Abe" });
    fireEvent.change(select, { target: { value: "" } });
    expect(onSelect).toHaveBeenLastCalledWith(null);
  });

  it("marks the view read-only and offers the way back", async () => {
    mocks.request.mockResolvedValue(answer());
    const onSelect = vi.fn();
    render(
      <MemberDeskPicker
        selected={{ id: "m1", name: "Abe" }}
        onSelect={onSelect}
      />,
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Viewing Abe · read-only",
    );
    fireEvent.click(screen.getByRole("button", { name: "Back to my desk" }));
    expect(onSelect).toHaveBeenCalledWith(null);
  });

  it("renders nothing for a refused read", async () => {
    mocks.request.mockRejectedValue(new Error("403"));
    const { container } = render(
      <MemberDeskPicker selected={null} onSelect={vi.fn()} />,
    );
    await waitFor(() => expect(mocks.request).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing for a list read for another session", async () => {
    mocks.request.mockResolvedValue(answer("someone-else"));
    const { container } = render(
      <MemberDeskPicker selected={null} onSelect={vi.fn()} />,
    );
    await waitFor(() => expect(mocks.request).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
