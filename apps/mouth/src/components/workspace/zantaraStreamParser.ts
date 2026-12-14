// Framing buffer for the workspace SSE stream. The backend
// (apps/backend-rag/backend/app/routers/agentic_rag.py, /workspace-stream)
// emits one `data: {json}\n\n` per event, but fetch chunk boundaries are
// arbitrary: a `data:` line can be cut anywhere. Complete lines are returned
// as soon as their "\n" arrives; the partial tail waits for the next push.
// flush() returns the unterminated remainder at stream end, which the widget
// treats as a complete line (a clean close means the server finished sending).

export interface SseLineParser {
  push(chunk: string): string[];
  flush(): string[];
}

export function createSseLineParser(): SseLineParser {
  let buffer = "";

  return {
    push(chunk: string): string[] {
      buffer += chunk;
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      return lines;
    },
    flush(): string[] {
      if (buffer === "") return [];
      const rest = [buffer];
      buffer = "";
      return rest;
    },
  };
}
