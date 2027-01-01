import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import { RouteSpinner as Loading } from "./route-skeletons";

describe("RouteSpinner", () => {
  it("renders no visible text, so streamed public HTML carries no placeholder copy", () => {
    const { container } = render(<Loading />);
    expect(container.textContent).toBe("");
    expect(container.innerHTML).not.toMatch(/Loading Zantara/);
  });

  it("still announces loading to assistive tech", () => {
    render(<Loading />);
    expect(screen.getByRole("status")).toHaveAccessibleName("Loading");
  });

  it("should render loader icon", () => {
    const { container } = render(<Loading />);
    expect(container.querySelector(".animate-spin")).toBeInTheDocument();
  });

  it("sits in the route's layout: no screen height, no surface of its own", () => {
    const { container } = render(<Loading />);
    expect((container.firstChild as HTMLElement).className).not.toMatch(
      /h-screen|bg-/,
    );
  });
});
