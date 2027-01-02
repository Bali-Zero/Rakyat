import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";

import { GoogleTag } from "./GoogleTag";

const usePathnameMock = vi.fn<() => string>();

vi.mock("next/navigation", () => ({
  usePathname: () => usePathnameMock(),
}));
vi.mock("@next/third-parties/google", () => ({
  GoogleAnalytics: () => <div data-testid="google-tag" />,
}));

const realLocation = window.location;

function visit(hostname: string, pathname: string) {
  Object.defineProperty(window, "location", {
    configurable: true,
    value: { hostname, pathname },
  });
  usePathnameMock.mockReturnValue(pathname);
}

const disabled = () =>
  (window as unknown as Record<string, boolean>)["ga-disable-G-TEST"];

describe("GoogleTag", () => {
  afterEach(() => {
    Object.defineProperty(window, "location", {
      configurable: true,
      value: realLocation,
    });
  });

  it.each([
    ["my.balizero.com", "/portal/taxes"],
    ["my.balizero.com", "/"],
    ["balizero.com", "/portal/login"],
    ["kita.balizero.com", "/clients"],
    ["zantara.balizero.com", "/clients/1"],
  ])("does not load Google's tag on %s%s", (host, path) => {
    visit(host, path);
    render(<GoogleTag gaId="G-TEST" />);
    expect(screen.queryByTestId("google-tag")).toBeNull();
    expect(disabled()).toBe(true);
  });

  it("loads it on the public site", () => {
    visit("balizero.com", "/visa");
    render(<GoogleTag gaId="G-TEST" />);
    expect(screen.getByTestId("google-tag")).toBeInTheDocument();
    expect(disabled()).toBe(false);
  });

  it("silences a loaded tag when navigation reaches the portal", () => {
    visit("localhost", "/");
    const { rerender } = render(<GoogleTag gaId="G-TEST" />);

    visit("localhost", "/portal");
    rerender(<GoogleTag gaId="G-TEST" />);

    expect(disabled()).toBe(true);
  });
});
