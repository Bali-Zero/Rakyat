import fs from "node:fs";
import path from "node:path";

/**
 * Reads the accounting router, services and parsers of the backend and returns every refusal text
 * they can send, as a sorted list of distinct templates (an interpolation becomes 7). It follows
 * string constants and local string variables passed to an error call by name. Static and
 * deterministic: the fixture of server texts must equal it, so a new text without a mapping fails.
 */

type Lit = { text: string; end: number };

function readString(s: string, i: number): Lit {
  const q = s[i];
  const triple = s.substr(i, 3) === q.repeat(3);
  const delim = triple ? q.repeat(3) : q;
  let j = i + delim.length;
  let buf = "";
  while (j < s.length && s.substr(j, delim.length) !== delim) {
    if (s[j] === "\\") {
      buf += s[j + 1];
      j += 2;
    } else {
      buf += s[j];
      j += 1;
    }
  }
  return { text: buf, end: j + delim.length };
}

const clean = (t: string) =>
  t
    .replace(/\{[^}]*\}/g, "7")
    .replace(/\s+/g, " ")
    .trim();

/** NAME = "text" or NAME = ("text" "more"), at any indentation: name -> texts. */
function constantsOf(s: string): Map<string, string[]> {
  const out = new Map<string, string[]>();
  const re = /^[ \t]*([A-Za-z_]\w*)(?:: *[\w\[\], |]+)? *= *\(?\s*f?["']/gm;
  let m: RegExpExecArray | null;
  while ((m = re.exec(s))) {
    let i = m.index + m[0].length - 1;
    const parts: string[] = [];
    for (;;) {
      const lit = readString(s, i);
      parts.push(lit.text);
      let k = lit.end;
      while (/\s/.test(s[k] ?? "")) k += 1;
      if (s[k] === "f" && /["']/.test(s[k + 1] ?? "")) k += 1;
      if (s[k] === '"' || s[k] === "'") i = k;
      else break;
    }
    const text = clean(parts.join(""));
    if (text.length >= 4 && /[A-Za-z]{3}/.test(text)) {
      out.set(m[1], [...(out.get(m[1]) ?? []), text]);
    }
  }
  return out;
}

const CALL = /\b(?:[A-Za-z]*Error|HTTPException)\(/g;
const CODE_ONLY = /^[a-z][a-z_]*$/;

export function extractFromSource(s: string): Set<string> {
  const out = new Set<string>();
  const consts = constantsOf(s);
  let m: RegExpExecArray | null;
  CALL.lastIndex = 0;
  while ((m = CALL.exec(s))) {
    if (
      /class\s+\w+\($/.test(
        s.slice(Math.max(0, m.index - 6), m.index + m[0].length),
      )
    )
      continue;
    let i = m.index + m[0].length;
    let depth = 1;
    const lits: string[] = [];
    const named: string[] = [];
    while (i < s.length && depth > 0) {
      const c = s[i];
      if (c === '"' || c === "'") {
        const lit = readString(s, i);
        if (!CODE_ONLY.test(lit.text)) lits.push(lit.text);
        i = lit.end;
        continue;
      }
      if (c === "#") {
        while (i < s.length && s[i] !== "\n") i += 1;
        continue;
      }
      if (/[A-Za-z_]/.test(c) && !/[\w.]/.test(s[i - 1] ?? " ")) {
        const w = /^[A-Za-z_]\w*/.exec(s.slice(i))![0];
        const after = s.slice(i + w.length).match(/^\s*(=(?!=)|\()/);
        if (!after && consts.has(w)) named.push(w);
        i += w.length;
        continue;
      }
      if (c === "(") depth += 1;
      if (c === ")") depth -= 1;
      i += 1;
    }
    const joined = clean(lits.join(""));
    if (joined.length >= 4 && /[A-Za-z]{3}/.test(joined)) out.add(joined);
    for (const name of named) for (const t of consts.get(name)!) out.add(t);
  }
  // _refused("code", "reason ..."): the reasons of the undo position
  for (const r of s.matchAll(
    /_refused\(\s*"[a-z_]+",\s*((?:f?"[^"]*"\s*)+)/g,
  )) {
    const t = clean(
      [...r[1].matchAll(/f?"([^"]*)"/g)].map((x) => x[1]).join(""),
    );
    if (t) out.add(t);
  }
  return out;
}

export function extractServerTexts(backendRoot: string): string[] {
  const services = path.join(backendRoot, "backend/services/accounting");
  const files = [
    path.join(backendRoot, "backend/app/routers/accounting.py"),
    ...fs
      .readdirSync(services)
      .filter((f) => f.endsWith(".py"))
      .sort()
      .map((f) => path.join(services, f)),
  ];
  const all = new Set<string>();
  for (const file of files) {
    for (const t of extractFromSource(fs.readFileSync(file, "utf8")))
      all.add(t);
  }
  return [...all].sort();
}
