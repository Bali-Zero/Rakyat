import React from "react";
import {
  act,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  DESK_MEMBERS_PATH,
  MemberDeskPicker,
  useMemberDeskView,
} from "./MemberDeskPicker";

const mocks = vi.hoisted(() => ({
  identity: { sub: "viewer", epoch: 1 } as {
    sub: string;
    epoch: number;
  } | null,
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
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.identity = { sub: "viewer", epoch: 1 };
  });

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

  it("drops the list the moment the session ends or changes", async () => {
    mocks.request.mockResolvedValue(answer());
    const { container, rerender } = render(
      <MemberDeskPicker selected={null} onSelect={vi.fn()} />,
    );
    await screen.findByLabelText("Whose desk to show");
    mocks.request.mockReturnValue(new Promise(() => {}));
    mocks.identity = { sub: "other", epoch: 2 };
    rerender(<MemberDeskPicker selected={null} onSelect={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
    mocks.identity = null;
    rerender(<MemberDeskPicker selected={null} onSelect={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("useMemberDeskView", () => {
  const caps = (value: unknown, sentSub = "viewer") => ({
    sentSub,
    data: { member_desk_view: value },
  });
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.identity = { sub: "viewer", epoch: 1 };
  });

  it("grants nothing while pending, on failure, or for anything but true", async () => {
    mocks.request.mockRejectedValueOnce(new Error("500"));
    const failed = renderHook(() => useMemberDeskView());
    expect(failed.result.current.canView).toBe(false);
    await waitFor(() => expect(mocks.request).toHaveBeenCalledTimes(1));
    expect(failed.result.current.canView).toBe(false);

    mocks.request.mockResolvedValueOnce(caps("yes"));
    const odd = renderHook(() => useMemberDeskView());
    await waitFor(() => expect(mocks.request).toHaveBeenCalledTimes(2));
    expect(odd.result.current.canView).toBe(false);
  });

  it("ignores an answer that was not read for this session", async () => {
    mocks.request.mockResolvedValue(caps(true, "someone-else"));
    const { result } = renderHook(() => useMemberDeskView());
    await waitFor(() => expect(mocks.request).toHaveBeenCalled());
    expect(result.current.canView).toBe(false);
  });

  it("keeps the pick only for the session that made it and may view", async () => {
    mocks.request.mockResolvedValue(caps(true));
    const { result, rerender } = renderHook(() => useMemberDeskView());
    await waitFor(() => expect(result.current.canView).toBe(true));
    act(() => result.current.select({ id: "m1", name: "Abe" }));
    expect(result.current.member).toEqual({ id: "m1", name: "Abe" });

    // Another account signs in on the same mounted page: nothing carries over,
    // not even for the render before its own (negative) answer arrives.
    mocks.request.mockResolvedValue(caps(false, "other"));
    mocks.identity = { sub: "other", epoch: 2 };
    rerender();
    expect(result.current.canView).toBe(false);
    expect(result.current.member).toBeNull();
    await waitFor(() => expect(mocks.request).toHaveBeenCalledTimes(2));
    expect(result.current.canView).toBe(false);
    expect(result.current.member).toBeNull();
  });
});
