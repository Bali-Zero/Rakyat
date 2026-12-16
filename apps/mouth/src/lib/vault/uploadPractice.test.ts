import { describe, it, expect } from "vitest";
import {
  activeMatters,
  resolveUploadPractice,
  uploadNeedsPractice,
} from "./uploadPractice";

const m = (id: number, status: string) => ({ id, status });

describe("uploadPractice", () => {
  it("drops completed, cancelled and rejected services", () => {
    const all = [
      m(1, "completed"),
      m(2, "Cancelled"),
      m(6, "rejected"),
      m(3, "on_process"),
      m(4, "approved"),
      m(5, "waiting_documents"),
    ];
    expect(activeMatters(all).map((x) => x.id)).toEqual([3, 4, 5]);
  });

  it("preselects only the single active practice", () => {
    expect(resolveUploadPractice([m(7, "inquiry")], undefined)).toBe("7");
    expect(resolveUploadPractice([], undefined)).toBeNull();
    expect(
      resolveUploadPractice([m(1, "inquiry"), m(2, "inquiry")], undefined),
    ).toBeNull();
  });

  it("a client choice, including 'no practice', beats the default", () => {
    expect(resolveUploadPractice([m(7, "inquiry")], null)).toBeNull();
    expect(resolveUploadPractice([m(1, "inquiry"), m(2, "inquiry")], "2")).toBe(
      "2",
    );
  });

  it("drops a pick that left the active list, back to the default", () => {
    const one = [m(7, "inquiry")];
    expect(resolveUploadPractice(one, "9")).toBe(
      resolveUploadPractice(one, undefined),
    );
    expect(resolveUploadPractice(one, "9")).toBe("7");
    expect(
      resolveUploadPractice([m(1, "inquiry"), m(2, "inquiry")], "9"),
    ).toBeNull();
  });

  it("blocks upload only for 2+ active practices with none chosen", () => {
    const two = [m(1, "inquiry"), m(2, "inquiry")];
    expect(uploadNeedsPractice(two, null)).toBe(true);
    expect(uploadNeedsPractice(two, "1")).toBe(false);
    expect(uploadNeedsPractice([m(1, "inquiry")], null)).toBe(false);
    expect(uploadNeedsPractice([], null)).toBe(false);
  });
});

it("does not target closed VOA matters even before the CRM workflow is closed", () => {
  const rows = (["delivered", "rejected", "refunded"] as const).map(
    (voa_stage, i) => ({
      id: i + 1,
      status: "on_process",
      voa_stage,
    }),
  );
  expect(activeMatters(rows)).toEqual([]);
  expect(
    activeMatters([
      ...rows,
      { id: 7, status: "waiting_documents", voa_stage: "blocked" as const },
    ]).map((x) => x.id),
  ).toEqual([7]);
});
