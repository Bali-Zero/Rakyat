import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { metadata } from "./layout";
import PartnerProgramPage from "./page";

function rootOpenGraphKeys(): { og: string[]; image: string[] } {
  const src = readFileSync(join(__dirname, "../layout.tsx"), "utf8");
  const block = src.slice(src.indexOf("  openGraph: {"));
  const og = block.slice(0, block.indexOf("\n  },"));
  const image = og.slice(og.indexOf("images: ["));
  const keys = (text: string, indent: number) =>
    [...text.matchAll(new RegExp(`^ {${indent}}(\\w+):`, "gm"))].map((m) => m[1]);
  return { og: keys(og, 4), image: keys(image, 8) };
}

describe("Partner Program metadata", () => {
  it("restates every root openGraph/image key and sets canonical /partner-program", () => {
    const root = rootOpenGraphKeys();
    const og = metadata.openGraph as Record<string, unknown>;
    const [image] = og.images as Record<string, unknown>[];

    expect(Object.keys(og)).toEqual(expect.arrayContaining(root.og));
    expect(Object.keys(image)).toEqual(expect.arrayContaining(root.image));
    expect(metadata.alternates?.canonical).toBe("https://balizero.com/partner-program");
    expect(og.url).toBe("https://balizero.com/partner-program");
    expect(`${String(metadata.title)} | Bali Zero`.length).toBeLessThanOrEqual(60);
  });
});

describe("PartnerProgramPage", () => {
  it("renders the 3-step Co-Sell workflow, audience chips, and neutral desk copy with zero PII", () => {
    const { container } = render(<PartnerProgramPage />);

    expect(screen.getByRole("heading", { level: 1 })).toBeDefined();
    expect(screen.getByText("Property Agencies")).toBeDefined();
    expect(screen.getByText("Architects")).toBeDefined();
    expect(screen.getByText("Villa Managers")).toBeDefined();
    expect(screen.getByText("Notaries")).toBeDefined();

    expect(
      screen.getByRole("link", { name: /Open Plot Eligibility Check/i }).getAttribute("href"),
    ).toBe("/property/eligibility");
    expect(
      screen.getByRole("link", { name: /Open Partner Portal Login/i }).getAttribute("href"),
    ).toBe("/portal/login");

    const text = container.textContent?.toLowerCase() ?? "";
    for (const forbidden of ["idr ", "usd ", "rp ", "juta", "million"]) {
      expect(text).not.toContain(forbidden);
    }
  });

  it("generates sanitized Co-Sell URLs, flags invalid codes after blur, and copies via clipboard", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    render(<PartnerProgramPage />);

    const select = screen.getByLabelText(/Public Video Briefing/i);
    const input = screen.getByLabelText(/Partner Reference Code/i);
    const output = screen.getByTestId("generated-cosell-url");

    expect(output.textContent).toBe("https://balizero.com/v/yellow-vs-pink-zone-villa");

    fireEvent.change(select, { target: { value: "pt-pma-playbook-2026" } });
    fireEvent.change(input, { target: { value: "bali-agent_01" } });
    expect(output.textContent).toBe(
      "https://balizero.com/v/pt-pma-playbook-2026?ref=BALI-AGENT_01",
    );
    expect(input.getAttribute("aria-invalid")).toBe("false");

    fireEvent.click(screen.getByRole("button", { name: /Copy Link/i }));
    await waitFor(() => {
      expect(writeText).toHaveBeenCalledWith(
        "https://balizero.com/v/pt-pma-playbook-2026?ref=BALI-AGENT_01",
      );
      expect(screen.getByRole("status").textContent?.trim()).toBe("Copied");
    });

    fireEvent.change(input, { target: { value: "bad<script>" } });
    fireEvent.blur(input);
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(output.textContent).toBe("https://balizero.com/v/pt-pma-playbook-2026");

    const clientMessage = screen.getByTestId("generated-client-message");
    expect(clientMessage.textContent).toContain("https://balizero.com/v/pt-pma-playbook-2026");

    fireEvent.click(screen.getByRole("button", { name: /Copy Client Message/i }));
    await waitFor(() => {
      expect(writeText).toHaveBeenCalledWith(clientMessage.textContent);
      expect(screen.getByRole("status").textContent?.trim()).toBe("Client message copied");
    });

    fireEvent.click(screen.getByRole("button", { name: /B2B Co-Sell/i }));
    expect(output.textContent).toBe("https://balizero.com/v/b2b-hgb-via-pma-vs-leasehold");

    const pdfLink = screen.getByRole("link", { name: /Download QR Pocket Card PDF/i });
    expect(pdfLink.getAttribute("href")).toContain("bali-zero-b2b-qr-pocket-card-10x15cm.pdf");
  });
});
