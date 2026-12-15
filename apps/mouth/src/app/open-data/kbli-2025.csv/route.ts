import { NextRequest, NextResponse } from "next/server";
import { GET as getKbliJson } from "../kbli-2025.json/route";
import {
  formatKbliCsv,
  type KbliOpenDataRow,
} from "@/lib/kbli-open-data-csv";

export async function GET(request: NextRequest) {
  const jsonUrl = new URL(request.url);
  jsonUrl.searchParams.delete("limit");
  const jsonResponse = await getKbliJson(new NextRequest(jsonUrl));
  const payload = (await jsonResponse.json()) as { data: KbliOpenDataRow[] };

  return new NextResponse(formatKbliCsv(payload.data), {
    headers: {
      "Content-Type": "text/csv; charset=utf-8",
      "Content-Disposition":
        'attachment; filename="bali-zero-kbli-2025-index.csv"',
      "Cache-Control": "public, s-maxage=3600, stale-while-revalidate=86400",
      "Access-Control-Allow-Origin": "*",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
