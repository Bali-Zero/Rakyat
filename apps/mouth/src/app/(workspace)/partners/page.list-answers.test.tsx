import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";

// The page runs over the real partners client: only the HTTP layer is a
// stand-in, so the address asserted below is the one the server would get.
const api = vi.hoisted(() => ({ get: vi.fn(), isAdmin: () => false }));
const navigation = vi.hoisted(() => ({ search: "" }));

vi.mock("@/lib/api", () => ({ api }));
vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn() }),
}));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));
vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => ({
    options: [{ value: "member-a", label: "Member A" }],
  }),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), back: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(navigation.search),
}));

import PartnersPage from "./page";

function answer(name: string, total: number) {
  return {
    partners: [
      {
        id: name,
        full_name: name,
        email: "partner@example.test",
        onboarding_status: "active",
      },
    ],
    total,
    page: 1,
    page_size: 50,
  };
}

function held() {
  let resolve!: (value: unknown) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  api.get.mockReturnValueOnce(promise);
  return {
    resolve: (value: unknown) => act(async () => resolve(value)),
    reject: () => act(async () => reject(new Error("unavailable"))),
  };
}

function lastQuery(): Record<string, string> {
  const calls = api.get.mock.calls;
  const url = new URL(calls[calls.length - 1][0] as string, "http://kita.test");
  expect(url.pathname).toBe("/api/partners");
  return Object.fromEntries(url.searchParams);
}

const statusSelect = () =>
  screen.getByRole("option", { name: "All statuses" })
    .parentElement as HTMLSelectElement;
const assigneeSelect = () =>
  screen.getByRole("option", { name: "All assignees" })
    .parentElement as HTMLSelectElement;
const orphanedBox = () => screen.getByRole("checkbox") as HTMLInputElement;
const choose = (select: HTMLSelectElement, value: string) =>
  fireEvent.change(select, { target: { value } });

/** Loads the page, then leaves two overlapping requests unanswered. */
async function twoRequests() {
  render(<PartnersPage />);
  await screen.findByText("Partner First");
  const older = held();
  const newest = held();
  choose(statusSelect(), "active");
  choose(statusSelect(), "inactive");
  expect(api.get).toHaveBeenCalledTimes(3);
  return { older, newest };
}

beforeEach(() => {
  navigation.search = "";
  api.get.mockReset();
  api.get.mockResolvedValue(answer("Partner First", 1));
});

describe("the partners list answers the filters on screen", () => {
  it("ignores an older answer that arrives last", async () => {
    const { older, newest } = await twoRequests();

    await newest.resolve(answer("Partner Newest", 2));
    await older.resolve(answer("Partner Older", 7));

    expect(screen.getByText("Partner Newest")).toBeInTheDocument();
    expect(screen.queryByText("Partner Older")).not.toBeInTheDocument();
    expect(screen.getByText("2 partners total")).toBeInTheDocument();
  });

  it("keeps waiting when only the older answer has arrived", async () => {
    const { older, newest } = await twoRequests();

    await older.resolve(answer("Partner Older", 7));

    expect(screen.queryByText("Partner Older")).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();

    await newest.resolve(answer("Partner Newest", 2));
    expect(screen.getByText("Partner Newest")).toBeInTheDocument();
  });

  it("ignores an older failure that arrives last", async () => {
    const { older, newest } = await twoRequests();

    await newest.resolve(answer("Partner Newest", 2));
    await older.reject();

    expect(screen.getByText("Partner Newest")).toBeInTheDocument();
    expect(screen.queryByText(/Failed to load/)).not.toBeInTheDocument();
  });

  it("shows an error and nothing older when the latest request fails", async () => {
    const { older, newest } = await twoRequests();

    await newest.reject();
    await older.resolve(answer("Partner Older", 7));

    expect(screen.getByText(/Failed to load partners/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.queryByText(/partners? total/)).not.toBeInTheDocument();
  });
});

describe("the filters the partners list sends", () => {
  async function loaded() {
    render(<PartnersPage />);
    await screen.findByText("Partner First");
  }

  it("sends the searched text", async () => {
    await loaded();
    const input = screen.getByPlaceholderText("Search name, email...");

    fireEvent.change(input, { target: { value: "acme" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => expect(api.get).toHaveBeenCalledTimes(2));
    expect(lastQuery()).toEqual({ search: "acme", page: "1", page_size: "50" });
  });

  it("sends the chosen assignee", async () => {
    await loaded();

    choose(assigneeSelect(), "member-a");

    await waitFor(() => expect(api.get).toHaveBeenCalledTimes(2));
    expect(lastQuery()).toEqual({
      assigned_to: "member-a",
      page: "1",
      page_size: "50",
    });
  });

  it("drops the assignee when Orphaned is ticked", async () => {
    await loaded();
    choose(assigneeSelect(), "member-a");

    fireEvent.click(orphanedBox());

    await waitFor(() => expect(api.get).toHaveBeenCalledTimes(3));
    expect(lastQuery()).toEqual({
      orphaned: "true",
      page: "1",
      page_size: "50",
    });
    expect(assigneeSelect().value).toBe("__orphaned__");
  });

  it("drops Orphaned when an assignee is chosen", async () => {
    await loaded();
    fireEvent.click(orphanedBox());

    choose(assigneeSelect(), "member-a");

    await waitFor(() => expect(api.get).toHaveBeenCalledTimes(3));
    expect(lastQuery()).toEqual({
      assigned_to: "member-a",
      page: "1",
      page_size: "50",
    });
    expect(orphanedBox().checked).toBe(false);
  });

  it("sends only Orphaned when the page address names both", async () => {
    navigation.search = "assigned_to=member-a&orphaned=true";

    await loaded();

    expect(lastQuery()).toEqual({
      orphaned: "true",
      page: "1",
      page_size: "50",
    });
  });
});
