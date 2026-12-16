import { describe, expect, it, vi } from "vitest";

const redirectMock = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ redirect: redirectMock }));

import HrPage from "../page";

describe("/hr redirect", () => {
  it("keeps and encodes the selected person", async () => {
    await HrPage({
      searchParams: Promise.resolve({ person: "member/id" }),
    });

    expect(redirectMock).toHaveBeenCalledWith("/hr/me?person=member%2Fid");
  });

  it("redirects to the single My HR page without a selection", async () => {
    await HrPage({ searchParams: Promise.resolve({}) });

    expect(redirectMock).toHaveBeenCalledWith("/hr/me");
  });
});
