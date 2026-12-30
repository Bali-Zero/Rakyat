import type { ReactNode, Ref } from "react";
import Link from "next/link";

// The ways out of a page that has nothing to show, shared with the error page.
const LINKS = [
  { href: "/", label: "Home" },
  { href: "/services", label: "Services" },
  { href: "/news", label: "News" },
  { href: "/contact", label: "Contact" },
];

/** Eyebrow, heading, one sentence, an optional action, then the site links. */
export function MessageBody({
  eyebrow,
  title,
  text,
  action,
  headingRef,
  fullPageLinks,
}: {
  eyebrow: string;
  title: string;
  text: string;
  action?: ReactNode;
  /** Set to move the focus to the heading. */
  headingRef?: Ref<HTMLHeadingElement>;
  /** Links load a new document instead of going through the router. */
  fullPageLinks?: boolean;
}) {
  const Anchor = fullPageLinks ? "a" : Link;
  return (
    <div
      className="max-w-3xl mx-auto px-6 md:px-10"
      style={{
        padding:
          "clamp(56px, 7vw, 96px) clamp(24px, 4vw, 40px) clamp(48px, 6vw, 80px)",
      }}
    >
      <div
        className="text-[11px] font-semibold uppercase tracking-[0.28em] mb-4"
        style={{ color: "var(--r19-copper)" }}
      >
        {eyebrow}
      </div>
      <h1
        ref={headingRef}
        tabIndex={headingRef ? -1 : undefined}
        className="tracking-tight mb-4 outline-none"
        style={{
          fontSize: "clamp(30px, 4.5vw, 52px)",
          lineHeight: 1.08,
          color: "var(--text-primary)",
        }}
      >
        {title}
      </h1>
      <p
        className="mb-10"
        style={{
          fontSize: "16px",
          lineHeight: 1.6,
          color: "var(--text-secondary)",
          maxWidth: "60ch",
        }}
      >
        {text}
      </p>
      {action && <div className="mb-10">{action}</div>}
      <div
        style={{
          borderTop: "1px solid var(--r19-line)",
          paddingTop: "24px",
        }}
      >
        <ul
          className="flex flex-wrap gap-x-6 gap-y-2"
          style={{ listStyle: "none", padding: 0, margin: 0 }}
        >
          {LINKS.map((link) => (
            <li key={link.href}>
              <Anchor
                href={link.href}
                className="inline-flex min-h-11 min-w-11 items-center underline"
                style={{ color: "var(--r19-copper)" }}
              >
                {link.label}
              </Anchor>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

// One 404 body for the whole R19 surface: `(blog)/not-found.tsx` and the
// root `app/not-found.tsx` both render this inside a (possibly `force`d)
// R19Presentation, so a broken link always lands on the same paper-and-copper
// page instead of the two dark, pre-R19 designs it replaces.
export function NotFoundBody() {
  return (
    <MessageBody
      eyebrow="404"
      title="This page doesn't exist"
      text="The link may be broken, or the page may have moved."
    />
  );
}
