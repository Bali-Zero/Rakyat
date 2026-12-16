import { afterEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

import { formatPrice } from "@/components/maps/mapHelpers";
import { POST } from "./route";

describe("prime chat location context", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("sends the land price in the shared jt form", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ answer: "a" }), { status: 200 }),
    );
    const req = new NextRequest("http://localhost/api/prime/chat", {
      method: "POST",
      body: JSON.stringify({
        message: "x",
        location: { lat: -8.6, lng: 115.1, avgPricePerAre: 45_000_000 },
      }),
    });

    const res = await POST(req);
    expect(res.status).toBe(200);

    const sent = JSON.parse(String(fetchMock.mock.calls[0][1]?.body));
    expect(sent.query).toContain(`Est. land price: ${formatPrice(45_000_000)}`);
    expect(sent.query).not.toMatch(/Rp \d+M/);
  });
});
