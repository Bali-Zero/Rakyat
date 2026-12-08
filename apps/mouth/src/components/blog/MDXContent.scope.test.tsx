import { render } from "@testing-library/react";
import type { MDXRemoteSerializeResult } from "next-mdx-remote";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { receivedProps } = vi.hoisted(() => ({
  receivedProps: [] as Array<Record<string, unknown>>,
}));

vi.mock("next-mdx-remote", () => ({
  MDXRemote: (props: Record<string, unknown>) => {
    receivedProps.push(props);
    return null;
  },
}));

import { MDXContent } from "./MDXContent";
import { mdxScope } from "./mdx-scope";

function serializedSource(
  scope: Record<string, unknown> = {},
): MDXRemoteSerializeResult {
  return { compiledSource: "", frontmatter: {}, scope };
}

function lastScope(): Record<string, unknown> {
  return receivedProps[receivedProps.length - 1]?.scope as Record<string, unknown>;
}

describe("MDXContent scope identity", () => {
  beforeEach(() => {
    receivedProps.length = 0;
  });

  it("reuses mdxScope across rerenders when source scope is empty", () => {
    const source = serializedSource();
    const view = render(<MDXContent source={source} />);
    const firstScope = lastScope();

    view.rerender(<MDXContent source={source} />);

    expect(lastScope()).toBe(firstScope);
    expect(firstScope.formatIDRCompact).toBe(mdxScope.formatIDRCompact);
  });

  it("keeps source values and reuses the merged scope across rerenders", () => {
    const source = serializedSource({ articleValue: "kept" });
    const view = render(<MDXContent source={source} />);
    const firstScope = lastScope();

    view.rerender(<MDXContent source={source} />);

    expect(lastScope()).toBe(firstScope);
    expect(firstScope).toMatchObject({
      articleValue: "kept",
      formatIDRCompact: mdxScope.formatIDRCompact,
    });
  });
});
