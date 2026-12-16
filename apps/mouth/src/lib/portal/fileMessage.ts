/**
 * The chat message a client posts after sending a file from portal chat.
 *
 * The messages API has no attachment field (SendMessageRequest = content,
 * subject, practice_id), so the file travels as text. This module is the one
 * place that writes and reads that text, so the chat can show it as a file
 * card instead of a plain line. The format is the one #1922 shipped, so
 * bubbles already in the database render as cards too.
 *
 *   📎 <type label>: <file name>
 *   <optional note>
 *   (Saved to Vault)
 */

const PREFIX = "📎 ";
const TAIL = "(Saved to Vault)";

export interface FileMessage {
  label: string;
  fileName: string;
  note: string | null;
}

export function buildFileMessage({
  label,
  fileName,
  note,
}: FileMessage): string {
  const trimmed = note?.trim();
  return `${PREFIX}${label}: ${fileName}${trimmed ? `\n${trimmed}` : ""}\n${TAIL}`;
}

export function parseFileMessage(content: string): FileMessage | null {
  const lines = content.split("\n");
  if (lines.length < 2 || lines[lines.length - 1].trim() !== TAIL) return null;
  const head = lines[0];
  if (!head.startsWith(PREFIX)) return null;
  const rest = head.slice(PREFIX.length);
  const sep = rest.indexOf(": ");
  if (sep <= 0) return null;
  const label = rest.slice(0, sep).trim();
  const fileName = rest.slice(sep + 2).trim();
  if (!label || !fileName) return null;
  const note = lines.slice(1, -1).join("\n").trim();
  return { label, fileName, note: note || null };
}

export type FileKind = "pdf" | "image" | "doc" | "file";

export function fileKind(fileName: string): FileKind {
  const ext = fileName.toLowerCase().split(".").pop() ?? "";
  if (ext === "pdf") return "pdf";
  if (["jpg", "jpeg", "png", "heic", "webp"].includes(ext)) return "image";
  if (["doc", "docx"].includes(ext)) return "doc";
  return "file";
}
