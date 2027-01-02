import type { NextConfig } from "next";
import { expect, it, vi } from "vitest";

import nextConfig from "../../next.config";

vi.mock("@sentry/nextjs/config", () => ({
  withSentryConfig: (config: NextConfig) => config,
}));
vi.mock("@next/bundle-analyzer", () => ({
  default: () => (config: NextConfig) => config,
}));

it("compiles server, edge and browser code in separate processes", () => {
  // Next turns them on by itself only for a config without its own webpack().
  // In one process the Vercel build ran out of memory on 2 January 2027.
  expect(nextConfig.webpack).toBeTypeOf("function");
  expect(nextConfig.experimental?.webpackBuildWorker).toBe(true);
});
