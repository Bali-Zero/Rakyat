// Keep one gated journey on the visitor's current origin, including behind a proxy.
export const dynamic = "force-dynamic";

export function GET(request: Request) {
  return new Response(null, {
    status: 308,
    headers: { Location: "/visa/voa" + new URL(request.url).search },
  });
}
