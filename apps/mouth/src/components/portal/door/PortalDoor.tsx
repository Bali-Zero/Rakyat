"use client";

import React, { useEffect, useRef } from "react";
import { BZLogo } from "@balizero/core/components/BZLogo";
import {
  DoorLanguagePicker,
  DoorLanguageProvider,
  useDoorCopy,
} from "./door-language";

const R19_STYLES = `
.r19-gate{
  --r19-paper:#f7f4ee;--r19-surface:#fffcf7;--r19-ink:#1d2c3b;--r19-muted:#58626b; /* token-lint-ok: concept-F paper/ink scale, page-local until the my-product token seam lands */
  --r19-line:#dad8d1;--r19-line-strong:#a8aca9; /* token-lint-ok: concept-F hairlines */
  --r19-copper:#a44b36;--r19-forest:#253e33; /* token-lint-ok: concept-F copper (needs-you) and forest (done) meanings */
  position:relative;display:grid;grid-template-columns:minmax(0,5fr) minmax(0,6fr);
  min-height:100vh;min-height:100dvh;background:var(--r19-paper);color:var(--r19-ink);
  font-size:15px;line-height:1.75;
}
.r19-serif{font-family:var(--font-serif),Georgia,serif;font-weight:450;letter-spacing:-0.03em}
.r19-eyebrow{font-size:11px;line-height:1.4;font-weight:650;letter-spacing:0.14em;text-transform:uppercase;color:var(--r19-muted)}
.r19-gate button{cursor:pointer;border:0;background:none;color:inherit;font:inherit}
.r19-gate a{color:inherit;text-decoration:none}
.r19-gate :focus-visible{outline:2px solid var(--r19-copper);outline-offset:3px}
.r19-gate h1:focus{outline:none}

.r19-hero{background:var(--r19-forest);color:var(--r19-paper);display:flex;flex-direction:column;justify-content:space-between;gap:32px;padding:40px 48px}
.r19-brand{display:flex;align-items:center;gap:10px}
.r19-brand-text{display:flex;flex-direction:column}
.r19-brand-role{color:rgba(247,244,238,0.72)}
.r19-hero-rule{width:56px;height:3px;border-radius:2px;background:var(--r19-copper);margin-bottom:22px}
.r19-hero h2{margin:0;color:var(--r19-paper);font-size:clamp(40px,4vw,56px);line-height:1.04}
.r19-hero-lede{margin:20px 0 0;max-width:34ch;font-size:15px;color:rgba(247,244,238,0.78)}
.r19-hero-foot{display:flex;justify-content:space-between;gap:16px;color:rgba(247,244,238,0.72)}

.r19-form{position:relative;display:flex;flex-direction:column;justify-content:center;align-items:center;padding:48px 32px}
.r19-box{width:100%;max-width:400px}
.r19-lang{position:absolute;top:20px;right:28px;min-height:44px;padding:0 8px;font-size:16px;color:var(--r19-muted);background:transparent;border:0;border-radius:0.25rem;cursor:pointer}
.r19-lang option{color:var(--r19-ink);background:var(--r19-surface)}
.r19-form h1{margin:0 0 10px;font-size:40px;line-height:1.08;color:var(--r19-ink);overflow-wrap:anywhere;text-wrap:balance}
.r19-hint{margin:0 0 24px;color:var(--r19-muted)}
.r19-hint strong{color:var(--r19-ink);font-weight:650;overflow-wrap:anywhere}
.r19-field{margin-bottom:16px}
.r19-field label{display:block;margin-bottom:8px}
.r19-input{display:block;width:100%;height:52px;padding:0 16px;font-size:16px;color:var(--r19-ink);background:var(--r19-surface);border:1px solid var(--r19-line-strong);border-radius:0.25rem;outline:none}
.r19-input::placeholder{color:var(--r19-muted)}
.r19-input:focus{border-color:var(--r19-copper);box-shadow:0 0 0 3px rgba(164,75,54,0.18)}
.r19-input[aria-invalid="true"]{border-color:var(--r19-copper)}
.r19-input:disabled,.r19-input:read-only{opacity:0.65}
.r19-pin{font-size:22px;text-align:center;letter-spacing:14px;font-variant-numeric:tabular-nums}
.r19-pin::placeholder{font-size:16px;letter-spacing:6px}
.r19-error{margin:8px 0 0;font-size:13px;line-height:1.5;font-weight:650;color:var(--r19-copper)}
.r19-gate .r19-btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;width:100%;min-height:52px;margin-top:6px;padding:12px 22px;border-radius:0.25rem;font-size:14px;line-height:1.4;font-weight:650;letter-spacing:0.02em;background:var(--r19-forest);color:var(--r19-paper)}
.r19-gate .r19-btn:disabled,.r19-gate .r19-btn[aria-disabled="true"]{opacity:0.55;cursor:not-allowed}
.r19-alt{margin-top:10px;display:flex;flex-direction:column;align-items:center;text-align:center;font-size:13px}
.r19-gate .r19-link{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:0 8px;font-size:13px;color:var(--r19-copper);font-weight:650}
.r19-gate .r19-link:hover{text-decoration:underline}
.r19-note{margin:14px 0 0;padding-top:16px;border-top:1px solid var(--r19-line);font-size:13px;color:var(--r19-muted)}
.r19-formfoot{margin-top:32px;display:flex;flex-wrap:wrap;align-items:center;column-gap:18px;font-size:12px;color:var(--r19-muted);font-variant-numeric:tabular-nums}
.r19-formfoot a{display:inline-flex;align-items:center;min-height:44px;min-width:44px}
.r19-formfoot a:hover{text-decoration:underline}
.r19-help{flex-basis:100%}

.r19-input:-webkit-autofill,
.r19-input:-webkit-autofill:hover,
.r19-input:-webkit-autofill:focus,
.r19-input:-webkit-autofill:active{
  -webkit-box-shadow:0 0 0 30px var(--r19-surface) inset !important;
  -webkit-text-fill-color:var(--r19-ink) !important;
  caret-color:var(--r19-copper) !important;
}

@media (max-width:767px){
  .r19-gate{grid-template-columns:minmax(0,1fr);grid-template-rows:auto 1fr}
  .r19-hero{padding:20px 22px;gap:16px}
  .r19-hero h2{font-size:24px;line-height:1.2}
  .r19-hero h2 br,.r19-hero-rule,.r19-hero-lede,.r19-hero-foot{display:none}
  .r19-form{padding:28px 22px 24px;justify-content:flex-start}
  .r19-form h1{font-size:32px}
  .r19-lang{position:static;align-self:flex-end;margin:-16px -8px 4px 0}
}
@media (prefers-reduced-motion:reduce){
  .r19-gate *{animation:none !important;transition:none !important}
}
`;

/** Heading of a door screen; takes focus when the screen replaces another. */
export function DoorTitle({
  children,
  focus = false,
}: {
  children: React.ReactNode;
  focus?: boolean;
}) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (focus) ref.current?.focus();
  }, [focus]);
  return (
    <h1 ref={ref} tabIndex={-1} className="r19-serif">
      {children}
    </h1>
  );
}

/** The one look of every screen that lets a person into the portal. */
export function PortalDoor({ children }: { children: React.ReactNode }) {
  return (
    <DoorLanguageProvider>
      <DoorFrame>{children}</DoorFrame>
    </DoorLanguageProvider>
  );
}

function DoorFrame({ children }: { children: React.ReactNode }) {
  const copy = useDoorCopy();
  // Same persona declaration the authenticated portal layout makes at mount
  // (portal/(authenticated)/layout.tsx): the sign-in page is part of My, so
  // the product token seam has to apply here too. No cleanup — the layout
  // does not remove the attribute either, and a removal on unmount would
  // strip the persona during the redirect into the portal itself.
  useEffect(() => {
    const root = document.documentElement;
    root.dataset.product = "my";
    if (root.dataset.theme === "light") root.dataset.theme = "operative-light";
    if (root.dataset.theme === "dark") root.dataset.theme = "operative-dark";
    if (
      root.dataset.theme !== "operative-light" &&
      root.dataset.theme !== "operative-dark"
    ) {
      root.dataset.theme = "operative-light";
    }
  }, []);

  return (
    <div className="r19-gate">
      {/* Safe: static presentation CSS, no external input. */}
      <style dangerouslySetInnerHTML={{ __html: R19_STYLES }} />

      {/* The one forest surface of the portal. No personal data before auth. */}
      <aside className="r19-hero" aria-label="Bali Zero">
        <span className="r19-brand">
          <BZLogo variant="full" size={36} priority />
          <span className="r19-brand-text">
            <span className="r19-brand-role r19-eyebrow">{copy.role}</span>
          </span>
        </span>
        <div>
          <div className="r19-hero-rule" aria-hidden="true" />
          <h2 className="r19-serif">
            {copy.heroLine1} <br />
            {copy.heroLine2}
          </h2>
          <p className="r19-hero-lede">{copy.heroLede}</p>
        </div>
        <div className="r19-hero-foot r19-eyebrow">
          <span>my.balizero.com</span>
          <span>Denpasar · Bali</span>
        </div>
      </aside>

      <main className="r19-form">
        <DoorLanguagePicker />
        <div className="r19-box">
          {children}
          <div className="r19-formfoot">
            <a href="mailto:zantara@balizero.com" className="r19-help">
              {copy.help}
            </a>
            <span>© Bali Zero</span>
            {/* On the public site: a prefetch from here is blocked by CSP. */}
            <a href="https://balizero.com/privacy">{copy.privacy}</a>
            <a href="https://balizero.com/terms">{copy.terms}</a>
          </div>
        </div>
      </main>
    </div>
  );
}
