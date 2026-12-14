import { render, screen } from "@testing-library/react";
import { ServiceHealthCard } from "./ServiceHealthCard";

// The server serialises a skipped or failed check with `latency_ms: null`.
const wire = JSON.parse('{"latency_ms": null}') as { latency_ms: null };

function renderCard(latency: number | null | undefined) {
  return render(
    <ServiceHealthCard
      name="redis"
      status="skipped"
      message="not configured"
      latency={latency}
    />,
  );
}

describe("ServiceHealthCard latency", () => {
  it("does not crash on a null latency from the server and shows n/a", () => {
    renderCard(wire.latency_ms);
    expect(screen.getByText("Latency")).toBeTruthy();
    expect(screen.getByText("n/a")).toBeTruthy();
    expect(screen.queryByText(/ms$/)).toBeNull();
  });

  it("shows no latency row when the value is missing", () => {
    renderCard(undefined);
    expect(screen.queryByText("Latency")).toBeNull();
  });

  it("still prints a measured latency with one decimal", () => {
    renderCard(12.345);
    expect(screen.getByText("12.3ms")).toBeTruthy();
    expect(screen.queryByText("n/a")).toBeNull();
  });

  it("colours a slow latency as a warning and a fast one as success", () => {
    const { unmount } = renderCard(1500);
    expect(screen.getByText("1500.0ms").className).toContain("state-warning");
    unmount();
    renderCard(20);
    expect(screen.getByText("20.0ms").className).toContain("state-success");
  });
});
