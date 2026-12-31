import { readdirSync } from "fs";
import { dirname } from "path";
import type { ComponentProps } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NotFoundBody } from "@/components/r19/NotFoundBody";
import { logger } from "@/lib/logger";
import BlogError from "./error";

vi.mock("@/lib/logger", () => ({ logger: { error: vi.fn() } }));
vi.mock("next/link", () => ({
  default: (props: ComponentProps<"a">) => <a data-router="" {...props} />,
}));
// A path routePolicy does not list: the page must be styled all the same.
vi.mock("next/navigation", () => ({ usePathname: () => "/unmapped-route" }));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const error = Object.assign(new Error("internal detail"), { digest: "d1g3st" });
const links = () =>
  screen
    .getAllByRole("link")
    .map((a) => [a.textContent, a.getAttribute("href"), a.className]);

describe("the public error page", () => {
  it("is the only error boundary under (blog)", () => {
    const found = readdirSync(dirname(__filename), {
      recursive: true,
    }).filter((file) => /(^|\/)error\.tsx$/.test(String(file)));
    expect(found).toEqual(["error.tsx"]);
  });

  it("says what to do, and shows neither message nor digest", () => {
    const { container } = render(<BlogError error={error} reset={vi.fn()} />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "We couldn't load this page",
    );
    expect(container).not.toHaveTextContent("internal detail");
    expect(container.innerHTML).not.toContain("d1g3st");
    expect(logger.error).toHaveBeenCalledExactlyOnceWith(
      "Blog Error",
      {},
      error,
    );
    expect(container.querySelector('[data-presentation="r19"]')).not.toBeNull();
  });

  it("offers the same links as the 404 page, each 44px tall", () => {
    render(<BlogError error={error} reset={vi.fn()} />);
    const onError = links();
    cleanup();
    render(<NotFoundBody />);
    expect(onError).toEqual(links());
    expect(onError).toHaveLength(4);
    for (const [, , className] of onError) {
      expect(className).toContain("min-h-11");
    }
  });

  it("leaves by full page loads, which clear the error on any address", () => {
    render(<BlogError error={error} reset={vi.fn()} />);
    for (const link of screen.getAllByRole("link")) {
      expect(link).not.toHaveAttribute("data-router");
    }
    cleanup();
    render(<NotFoundBody />);
    for (const link of screen.getAllByRole("link")) {
      expect(link).toHaveAttribute("data-router");
    }
  });

  it("moves the focus to the heading, again for a new error", () => {
    const { rerender } = render(<BlogError error={error} reset={vi.fn()} />);
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading).toHaveFocus();
    screen.getByRole("button", { name: "Try again" }).focus();
    rerender(<BlogError error={new Error("again")} reset={vi.fn()} />);
    expect(heading).toHaveFocus();
    cleanup();
    render(<NotFoundBody />);
    expect(screen.getByRole("heading", { level: 1 })).not.toHaveAttribute(
      "tabindex",
    );
  });

  it("shows that it is loading, and asks once", async () => {
    let done = () => {};
    const retry = vi.fn(() => new Promise<void>((resolve) => (done = resolve)));
    render(<BlogError error={error} reset={vi.fn()} retry={retry} />);
    const button = screen.getByRole("button", { name: "Try again" });
    fireEvent.click(button);
    expect(button).toHaveTextContent("Loading…");
    expect(button).toHaveAttribute("aria-busy", "true");
    fireEvent.click(button);
    expect(retry).toHaveBeenCalledTimes(1);
    await act(async () => done());
    expect(button).toHaveTextContent("Try again");
  });

  it("fetches the page again on Try again", () => {
    const reset = vi.fn();
    const retry = vi.fn();
    render(<BlogError error={error} reset={reset} retry={retry} />);
    const button = screen.getByRole("button", { name: "Try again" });
    expect(button.className).toContain("min-h-11");
    fireEvent.click(button);
    expect(retry).toHaveBeenCalledTimes(1);
    expect(reset).not.toHaveBeenCalled();
  });

  it("falls back to reset where there is no retry", () => {
    const reset = vi.fn();
    render(<BlogError error={error} reset={reset} />);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(reset).toHaveBeenCalledTimes(1);
  });
});
