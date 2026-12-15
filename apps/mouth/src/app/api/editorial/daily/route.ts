import { NextResponse } from "next/server";
import { getLatestDailyEditorial } from "@/lib/editorial/daily";

export const revalidate = 60;

export async function GET() {
  const editorial = getLatestDailyEditorial();
  return NextResponse.json(editorial, {
    headers: {
      "Cache-Control": "public, s-maxage=60, stale-while-revalidate=300",
    },
  });
}
