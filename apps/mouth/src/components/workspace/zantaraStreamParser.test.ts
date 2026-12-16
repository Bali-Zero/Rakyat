import { describe, expect, it } from "vitest";
import { createSseLineParser } from "./zantaraStreamParser";

// Mirrors the widget's per-line handling so the assertions are about the
// events a user would actually see, not just raw strings.
function feedTokens(chunks: string[]): string[] {
  const parser = createSseLineParser();
  const tokens: string[] = [];
  const consume = (lines: string[]) => {
    for (const line of lines) {
      if (!line.startsWith("data: ")) continue;
      const data = line.slice(6).trim();
      if (data === "[DONE]") continue;
      try {
        const parsed = JSON.parse(data);
        if (parsed.type === "token" && typeof parsed.data === "string") {
          tokens.push(parsed.data);
        }
      } catch {
        // skip unparseable lines
      }
    }
  };
  for (const chunk of chunks) consume(parser.push(chunk));
  consume(parser.flush());
  return tokens;
}

describe("createSseLineParser", () => {
  it("keeps the token of an event whose JSON is split across two chunks", () => {
    const tokens = feedTokens([
      'data: {"type":"token","data":"Hel',
      'lo"}\n\ndata: {"type":"token","data":" world"}\n\n',
    ]);
    expect(tokens).toEqual(["Hello", " world"]);
  });

  it("parses both events when the chunk is split exactly between data: lines", () => {
    const tokens = feedTokens([
      'data: {"type":"token","data":"a"}\n',
      '\ndata: {"type":"token","data":"b"}\n\n',
    ]);
    expect(tokens).toEqual(["a", "b"]);
  });

  it("parses two events arriving in a single chunk", () => {
    const tokens = feedTokens([
      'data: {"type":"token","data":"one"}\n\ndata: {"type":"token","data":"two"}\n\n',
    ]);
    expect(tokens).toEqual(["one", "two"]);
  });

  it("handles whole lines per chunk (no re-chunking)", () => {
    const tokens = feedTokens([
      'data: {"type":"token","data":"Hello"}\n\n',
      'data: {"type":"token","data":" world"}\n\n',
    ]);
    expect(tokens).toEqual(["Hello", " world"]);
  });

  it("flush parses a final event without trailing separator at stream end", () => {
    const tokens = feedTokens([
      'data: {"type":"token","data":"start"}\n\n',
      'data: {"type":"token","data":"tail"}',
    ]);
    expect(tokens).toEqual(["start", "tail"]);
  });

  it("a malformed event does not drop the following good one", () => {
    const tokens = feedTokens([
      'data: {not json\n\ndata: {"type":"token","data":"ok"}\n\n',
    ]);
    expect(tokens).toEqual(["ok"]);
  });

  it("does not emit a partial line twice after the rest arrives", () => {
    const parser = createSseLineParser();
    expect(parser.push('data: {"type":"token","data":"a')).toEqual([]);
    expect(parser.push('bc"}\n\n')).toEqual([
      'data: {"type":"token","data":"abc"}',
      "",
    ]);
    expect(parser.flush()).toEqual([]);
  });
});
