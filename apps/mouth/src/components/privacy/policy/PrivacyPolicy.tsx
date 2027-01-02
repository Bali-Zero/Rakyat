import type { ReactNode } from "react";

import { ContentLangSync } from "@/i18n/ContentLangSync";
import { LOCALE_NAMES, LOCALES, type Locale } from "@/i18n/types";
import { PrivacyRequestForm } from "../PrivacyRequestForm";
import { REQUEST_COPY } from "../request-copy";
import { POLICIES, policyPath } from "./index";
import type { PolicyBlock } from "./types";

/** **bold** and [links](/path), and nothing else. */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))/).map((part, i) => {
    const link = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(part);
    if (link)
      return (
        <a
          key={i}
          href={link[2]}
          className="underline"
          style={{ color: "var(--r19-copper)" }}
        >
          {link[1]}
        </a>
      );
    return part.startsWith("**") ? (
      <strong key={i}>{part.slice(2, -2)}</strong>
    ) : (
      part
    );
  });
}

const INK = { color: "var(--text-primary)" };
const RULE = "1px solid var(--border-subtle)";

function Block({ block }: { block: PolicyBlock }) {
  if ("h" in block)
    return (
      <h3 className="font-medium pt-2" style={INK}>
        {block.h}
      </h3>
    );
  if ("list" in block)
    return (
      <ul className="list-disc ml-6 space-y-1">
        {block.list.map((item) => (
          <li key={item}>{inline(item)}</li>
        ))}
      </ul>
    );
  if ("table" in block)
    return (
      <div className="overflow-x-auto" tabIndex={0} role="group">
        <table className="w-full text-left text-sm">
          <thead>
            <tr style={{ ...INK, borderBottom: RULE }}>
              {block.table.head.map((cell) => (
                <th key={cell} scope="col" className="py-2 pr-4 font-bold">
                  {cell}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.table.rows.map(([first, ...rest]) => (
              <tr
                key={first}
                className="align-top"
                style={{ borderBottom: RULE }}
              >
                <th scope="row" className="py-2 pr-4 font-medium" style={INK}>
                  {first}
                </th>
                {rest.map((cell) => (
                  <td key={cell} className="py-2 pr-4">
                    {inline(cell)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  return <p>{inline(block.p)}</p>;
}

export function PrivacyPolicy({ locale = "en" }: { locale?: Locale }) {
  const policy = POLICIES[locale];
  return (
    <div
      lang={locale}
      className="max-w-3xl mx-auto"
      style={{
        padding:
          "clamp(56px, 7vw, 96px) clamp(24px, 4vw, 40px) clamp(48px, 6vw, 80px)",
        fontVariantLigatures: "none",
      }}
    >
      <ContentLangSync locale={locale} />
      <header className="mb-10">
        <div
          className="text-[11px] font-semibold uppercase tracking-[0.28em] mb-4"
          style={{ color: "var(--r19-copper)" }}
        >
          {policy.eyebrow}
        </div>
        <h1
          className="font-extrabold tracking-tight mb-3"
          style={{
            ...INK,
            fontSize: "clamp(30px, 4.5vw, 52px)",
            lineHeight: 1.08,
          }}
        >
          {policy.title}
        </h1>
        <p className="text-sm" style={{ color: "var(--text-tertiary)" }}>
          {policy.updated}
        </p>
        <nav aria-label="Languages" className="mt-4 text-sm">
          <ul className="flex flex-wrap gap-x-5">
            {/* All of them, unlike the menu of the site: everybody may read this page in full. */}
            {LOCALES.map((other) => (
              <li key={other}>
                <a
                  href={policyPath(other)}
                  lang={other}
                  hrefLang={other}
                  aria-current={other === locale ? "page" : undefined}
                  className={`inline-flex min-h-11 items-center ${other === locale ? "font-bold" : "underline"}`}
                >
                  {LOCALE_NAMES[other]}
                </a>
              </li>
            ))}
          </ul>
        </nav>
      </header>
      <div style={{ color: "var(--text-secondary)", maxWidth: "72ch" }}>
        <p className="text-lg pb-8">
          {policy.lead}{" "}
          <a
            href="#request"
            className="underline"
            style={{ color: "var(--r19-copper)" }}
          >
            {REQUEST_COPY[locale].title}
          </a>
        </p>
        {policy.sections.map((section) => (
          <section
            key={section.title}
            className="space-y-4 py-8"
            style={{ borderTop: RULE }}
          >
            <h2 className="text-xl font-bold tracking-tight" style={INK}>
              {section.title}
            </h2>
            {section.blocks.map((block, i) => (
              <Block key={i} block={block} />
            ))}
          </section>
        ))}
        <section
          id="request"
          className="space-y-4 py-8 scroll-mt-24"
          style={{ borderTop: RULE }}
        >
          <h2 className="text-xl font-bold tracking-tight" style={INK}>
            {REQUEST_COPY[locale].title}
          </h2>
          <PrivacyRequestForm locale={locale} />
        </section>
      </div>
    </div>
  );
}
