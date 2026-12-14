import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ZantaraWidget } from "./ZantaraWidget";
import { TERMINAL_HANDOFF_KEY } from "@/components/terminal/types";

const sendChatMock = vi.hoisted(() => vi.fn());

vi.mock("@/lib/gateway", () => ({ sendChat: sendChatMock }));
vi.mock("@/lib/api", () => ({ api: { getUserProfile: () => null } }));
// The markdown renderer is irrelevant to stream parsing; next/dynamic's lazy
// import only adds an async hop. Stub it to render the accumulated text.
vi.mock("next/dynamic", () => ({
  __esModule: true,
  default: () => {
    const Stub = ({ children }: { children?: React.ReactNode }) => (
      <div>{children}</div>
    );
    return Stub;
  },
}));

function sseResponse(chunks: (string | Uint8Array)[]): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(
          typeof chunk === "string" ? encoder.encode(chunk) : chunk,
        );
      }
      controller.close();
    },
  });
  return { ok: true, body: stream } as unknown as Response;
}

async function ask(question: string) {
  const input = screen.getByLabelText("Ask Zantara");
  fireEvent.change(input, { target: { value: question } });
  const form = input.closest("form");
  if (!form) throw new Error("input is not inside a form");
  fireEvent.submit(form);
}

describe("ZantaraWidget SSE stream", () => {
  beforeEach(() => {
    sendChatMock.mockReset();
    window.sessionStorage.clear();
  });

  it("renders 'Hello world' when an event is split mid-JSON across two chunks", async () => {
    sendChatMock.mockResolvedValue(
      sseResponse([
        'data: {"type":"token","data":"Hel"}\n\ndata: {"type":"tok',
        'en","data":"lo"}\n\ndata: {"type":"token","data":" world"}\n\n',
      ]),
    );
    render(<ZantaraWidget open onClose={() => {}} />);
    await ask("hi");
    await waitFor(() => {
      expect(screen.getByText("Hello world")).toBeInTheDocument();
    });
  });

  it("renders 'Hello world' when each chunk carries whole lines", async () => {
    sendChatMock.mockResolvedValue(
      sseResponse([
        'data: {"type":"token","data":"Hello"}\n\n',
        'data: {"type":"token","data":" world"}\n\n',
      ]),
    );
    render(<ZantaraWidget open onClose={() => {}} />);
    await ask("hi");
    await waitFor(() => {
      expect(screen.getByText("Hello world")).toBeInTheDocument();
    });
  });

  it.each(["é", "🌴"])(
    "keeps %s whole when its bytes are split across two chunks",
    async (character) => {
      const encoder = new TextEncoder();
      const head = 'data: {"type":"token","data":"caf';
      const bytes = encoder.encode(`${head}${character} ok"}\n\n`);
      const cut = encoder.encode(head).length + 1;
      sendChatMock.mockResolvedValue(
        sseResponse([bytes.slice(0, cut), bytes.slice(cut)]),
      );
      render(<ZantaraWidget open onClose={() => {}} />);
      await ask("hi");
      await waitFor(() => {
        expect(screen.getByText(`caf${character} ok`)).toBeInTheDocument();
      });
    },
  );

  it("writes the terminal handoff even when its frame is split across chunks", async () => {
    const handoff = { page: "/terminal", note: "handoff note" };
    const payload = JSON.stringify({ type: "terminal_handoff", data: handoff });
    sendChatMock.mockResolvedValue(
      sseResponse([
        `data: ${payload.slice(0, 40)}`,
        `${payload.slice(40)}\n\n`,
      ]),
    );
    render(<ZantaraWidget open onClose={() => {}} />);
    await ask("hi");
    await waitFor(() => {
      expect(window.sessionStorage.getItem(TERMINAL_HANDOFF_KEY)).toBe(
        JSON.stringify(handoff),
      );
    });
  });

  it("parses a final event that ends without a trailing separator", async () => {
    sendChatMock.mockResolvedValue(
      sseResponse([
        'data: {"type":"token","data":"start"}\n\n',
        'data: {"type":"token","data":" tail"}',
      ]),
    );
    render(<ZantaraWidget open onClose={() => {}} />);
    await ask("hi");
    await waitFor(() => {
      expect(screen.getByText("start tail")).toBeInTheDocument();
    });
  });
});
