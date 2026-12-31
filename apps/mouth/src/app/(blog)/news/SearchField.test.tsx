import { render } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { expect, it } from "vitest";
import SearchField from "./SearchField";

it("keeps what was typed before the script arrived", () => {
  const container = document.createElement("div");
  document.body.append(container);
  container.innerHTML = renderToString(<SearchField query="" />);
  const input = container.querySelector("input")!;
  input.value = "kitas";

  render(<SearchField query="" />, { container, hydrate: true });

  expect(container.querySelector("input")).toBe(input);
  expect(input).toHaveValue("kitas");
});
