export interface ArticleFaqItem {
  question: string;
  answer: string;
}

/**
 * Strip JSX/HTML tags (including multi-line self-closing components such as
 * `<AskZantara suggestedQuestions={[...]} />`) in a single linear scan so JSX
 * attribute strings are never mistaken for visible body copy, while keeping
 * visible text between paired tags (e.g. `<Callout>visible text</Callout>`).
 */
function stripMarkupTagsLinear(source: string): string {
  const out: string[] = [];
  let i = 0;
  const n = source.length;
  let noMoreCloseBracket = false;

  while (i < n) {
    // Strip MDX block comments `{/* ... */}`
    if (source.startsWith("{/*", i)) {
      const end = source.indexOf("*/}", i + 3);
      if (end !== -1) {
        out.push(" ");
        i = end + 3;
        continue;
      }
    }

    // Strip HTML comments `<!-- ... -->`
    if (source.startsWith("<!--", i)) {
      const end = source.indexOf("-->", i + 4);
      if (end !== -1) {
        out.push(" ");
        i = end + 3;
        continue;
      }
    }

    // Strip opening/closing/self-closing HTML or JSX tags `<Tag ...>`
    if (
      !noMoreCloseBracket &&
      source[i] === "<" &&
      i + 1 < n &&
      /[A-Za-z/]/.test(source[i + 1])
    ) {
      let j = i + 1;
      let quote: string | null = null;
      let braceDepth = 0;
      let closed = false;

      while (j < n) {
        const ch = source[j];
        if (quote) {
          if (ch === "\\" && j + 1 < n) {
            j += 2;
            continue;
          }
          if (ch === quote) quote = null;
        } else {
          if (ch === '"' || ch === "'" || ch === "`") {
            quote = ch;
          } else if (ch === "{") {
            braceDepth++;
          } else if (ch === "}" && braceDepth > 0) {
            braceDepth--;
          } else if (ch === "<" && braceDepth === 0) {
            // Another unquoted `<` before `>` means source[i] is not a valid tag.
            break;
          } else if (ch === ">" && braceDepth === 0) {
            closed = true;
            j++;
            break;
          }
        }
        j++;
      }

      if (closed) {
        out.push(" ");
        i = j;
        continue;
      }
      if (j >= n) {
        noMoreCloseBracket = true;
      }
    }

    out.push(source[i]);
    i++;
  }

  return out.join("");
}

/**
 * Unwrap inline Markdown links `[label](url)` to `label` in linear time.
 */
function unwrapMarkdownLinksLinear(source: string): string {
  const out: string[] = [];
  let i = 0;
  const n = source.length;

  while (i < n) {
    if (source[i] === "[") {
      const closeBracket = source.indexOf("]", i + 1);
      if (
        closeBracket !== -1 &&
        closeBracket + 1 < n &&
        source[closeBracket + 1] === "("
      ) {
        const closeParen = source.indexOf(")", closeBracket + 2);
        if (closeParen !== -1 && !source.slice(i + 1, closeBracket).includes("\n")) {
          out.push(source.slice(i + 1, closeBracket));
          i = closeParen + 1;
          continue;
        }
      }
    }
    out.push(source[i]);
    i++;
  }

  return out.join("");
}

export function normalizeVisibleFaqText(input: string): string {
  const withoutTags = stripMarkupTagsLinear(input);
  const withoutLinks = unwrapMarkdownLinksLinear(withoutTags);
  return withoutLinks
    .replace(/[*_`~]/g, "")
    .replace(/[#>\u00a0]/g, " ")
    .replace(/[\u2018\u2019\u02bc]/g, "'")
    .replace(/[\u201c\u201d]/g, '"')
    .replace(/[\u2013\u2014]/g, "-")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

/**
 * BZ-013 guardrail (Google Search Central FAQPage policy):
 * Emit `FAQPage` JSON-LD ONLY for Q&A pairs whose full question AND full
 * answer actually appear visibly in the rendered article body.
 *
 * Prevents emitting hidden structured data on articles that declare `faq:` in
 * YAML frontmatter without rendering those Q&As visibly (including translated
 * articles with untranslated English frontmatter FAQs or `<AskZantara />`-only
 * prompt sections).
 */
export function filterVisibleFaqItems<T extends ArticleFaqItem>(
  bodyContent: string | null | undefined,
  faq: readonly T[] | null | undefined,
): T[] {
  if (!bodyContent || !faq || faq.length === 0) {
    return [];
  }

  const normalizedBody = normalizeVisibleFaqText(bodyContent);
  if (!normalizedBody) {
    return [];
  }

  return faq.filter((item) => {
    const q = normalizeVisibleFaqText(item.question ?? "");
    const a = normalizeVisibleFaqText(item.answer ?? "");
    return q.length > 0 && a.length > 0 && normalizedBody.includes(q) && normalizedBody.includes(a);
  });
}
