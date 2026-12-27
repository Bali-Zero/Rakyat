import { captureRequestError } from "@sentry/nextjs";

export async function register() {
  if (process.env.NEXT_RUNTIME === "nodejs") {
    await import("../sentry.server.config");
  }

  if (process.env.NEXT_RUNTIME === "edge") {
    await import("../sentry.edge.config");
  }
}

// Next.js calls this for an error it caught itself while it rendered a page or ran a route or a
// Server Action. Without it such an error never reaches Sentry. The event passes the `beforeSend`
// of the server and edge configurations, like every other one.
export const onRequestError = captureRequestError;
