import type { NextConfig } from "next";
import { describe, expect, it, vi } from "vitest";

import nextConfig from "../../next.config";

// Inspect the production hook independently of reporting and analysis settings.
vi.mock("@sentry/nextjs/config", () => ({
  withSentryConfig: (config: NextConfig) => config,
}));
vi.mock("@next/bundle-analyzer", () => ({
  default: () => (config: NextConfig) => config,
}));

type Context = Parameters<NonNullable<NextConfig["webpack"]>>[1];

function compile(deploymentId?: string, dev = false) {
  const local = require.resolve("next/font/local/target.css");
  const loader = {
    loader: "next-font-loader",
    options: { deploymentId, assetPrefix: "", isDev: dev },
    ident: undefined as string | undefined,
  };
  const existing = { ...loader, ident: "custom" };
  const css = { ...loader, loader: "css-loader" };
  const remote = { ...loader };
  const rules = [
    { test: /\.js$/ },
    {
      oneOf: [
        { test: require.resolve("next/font/google/target.css"), use: [remote] },
        { test: local, use: [css, loader, existing] },
      ],
    },
  ];
  const config = { module: { rules }, cache: { version: "shared" } };
  const result = nextConfig.webpack?.(config, { dev } as Context) ?? config;
  expect(result).toBe(config);
  expect(config.cache).toEqual({ version: "shared" });
  expect(existing.ident).toBe("custom");
  expect(css.ident).toBeUndefined();
  expect(remote.ident).toBeUndefined();
  expect(loader.options).toEqual({ deploymentId, assetPrefix: "", isDev: dev });
  return loader.ident;
}

describe("next/font/local across cached production builds", () => {
  it("reuses a local font only within the same deployment", () => {
    const first = compile("dpl_old");
    const next = compile("dpl_new");
    expect(next).not.toBe(first);
    expect(next).toBeTruthy();
    expect(compile("dpl_new")).toBe(next);
  });

  it("keeps development and unversioned assets on the default cache key", () => {
    expect(compile("dpl_new", true)).toBeUndefined();
    expect(compile()).toBeUndefined();
    expect(compile("")).toBeUndefined();
  });
});
