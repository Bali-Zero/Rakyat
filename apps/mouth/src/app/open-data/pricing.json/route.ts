import { NextResponse } from "next/server";
import rawPricingData from "../../../../data/bali-zero-prices.json";

export async function GET() {
  const {
    _source: _ignoredSource,
    _note: _ignoredNote,
    ...data
  } = rawPricingData as Record<string, unknown>;

  return NextResponse.json(
    {
      schema_version: "1.0",
      license: "CC-BY-4.0",
      entity: "PT BAYU BALI NOL (trading as Bali Zero)",
      currency: "IDR",
      source_url: "https://balizero.com/services",
      ...data,
    },
    {
      headers: {
        "Cache-Control": "public, s-maxage=3600, stale-while-revalidate=86400",
        "Access-Control-Allow-Origin": "*",
        "X-Content-Type-Options": "nosniff",
      },
    },
  );
}
