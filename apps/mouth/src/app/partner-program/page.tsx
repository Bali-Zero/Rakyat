"use client";

import { useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { Check, Copy, ExternalLink, FileDown } from "lucide-react";
import {
  appendPartnerRef,
  buildPartnerClientMessage,
  getAllVideoShorts,
  getVideoShortChannel,
  PARTNER_QR_CARD_PDF_FALLBACK,
  PARTNER_QR_CARD_PDF_PATH,
  resolveMediaUrl,
  sanitizePartnerRef,
  type VideoChannel,
} from "@/lib/video-shorts";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

const ORIGIN = "https://balizero.com";
const AUDIENCES = ["Property Agencies", "Architects", "Villa Managers", "Notaries"] as const;
const DESKS = [
  "Bali Zero Corporate Desk",
  "Bali Zero Property & Zoning Desk",
  "Bali Zero Tax Advisory Desk",
  "Bali Zero Licensing Desk",
] as const;

const WORKFLOW_STEPS = [
  {
    step: "01",
    title: "Run a pre-offer plot check",
    body: "Verify Bali RDTR zoning (Yellow vs Pink), buildable scope, and foreign buyer eligibility before your client commits to a deposit.",
    href: "/property/eligibility",
    cta: "Open Plot Eligibility Check",
  },
  {
    step: "02",
    title: "Share a branded client briefing",
    body: "Generate a /v/<slug>?ref=CODE link below so every client receives concise statutory guidance attributed to your Partner Desk code.",
    href: "#cosell-link-generator",
    cta: "Build a Co-Sell Link",
  },
  {
    step: "03",
    title: "Access your Partner Portal",
    body: "Existing approved partners sign in to manage referrals and desk status updates.",
    href: "/portal/login",
    cta: "Open Partner Portal Login",
  },
] as const;

const ALL_SHORTS = getAllVideoShorts();
const BRIEFINGS = [
  ...ALL_SHORTS.filter((item) => item.slug === "yellow-vs-pink-zone-villa"),
  ...ALL_SHORTS.filter((item) => item.slug !== "yellow-vs-pink-zone-villa" && item.code.startsWith("B2B-")),
  ...ALL_SHORTS.filter(
    (item) =>
      item.slug !== "yellow-vs-pink-zone-villa" &&
      !item.code.startsWith("B2B-") &&
      item.inLanguage === "en",
  ),
  ...ALL_SHORTS.filter((item) => !item.code.startsWith("B2B-") && item.inLanguage === "id"),
];

const CHANNEL_FILTERS: { id: "all" | VideoChannel; label: string }[] = [
  { id: "all", label: "All Briefings" },
  { id: "b2b", label: "B2B Co-Sell" },
  { id: "en", label: "English Briefings" },
  { id: "id", label: "Bahasa ID" },
];

export default function PartnerProgramPage() {
  const [channelFilter, setChannelFilter] = useState<"all" | VideoChannel>("all");
  const filteredBriefings =
    channelFilter === "all"
      ? BRIEFINGS
      : BRIEFINGS.filter((item) => getVideoShortChannel(item) === channelFilter);

  const [selectedSlug, setSelectedSlug] = useState(
    BRIEFINGS.find((b) => b.slug === "yellow-vs-pink-zone-villa")?.slug ?? BRIEFINGS[0]?.slug ?? "pt-pma-playbook-2026",
  );
  const [rawCode, setRawCode] = useState("");
  const [touched, setTouched] = useState(false);
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");
  const [messageCopyState, setMessageCopyState] = useState<"idle" | "copied" | "failed">("idle");
  const [statusMessage, setStatusMessage] = useState("");

  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastAnnouncementRef = useRef("");
  const briefingSelectId = useId();
  const codeInputId = useId();
  const codeHintId = useId();
  const codeErrorId = useId();

  useEffect(() => () => { if (timerRef.current) clearTimeout(timerRef.current); }, []);

  const handleChannelChange = (nextChannel: "all" | VideoChannel) => {
    setChannelFilter(nextChannel);
    const nextList =
      nextChannel === "all"
        ? BRIEFINGS
        : BRIEFINGS.filter((item) => getVideoShortChannel(item) === nextChannel);
    if (nextList.length > 0 && !nextList.some((item) => item.slug === selectedSlug)) {
      setSelectedSlug(nextList[0].slug);
    }
  };

  const selectedBriefing =
    filteredBriefings.find((item) => item.slug === selectedSlug) ?? filteredBriefings[0] ?? BRIEFINGS[0];
  const effectiveSlug = selectedBriefing?.slug ?? selectedSlug;
  const sanitizedCode = sanitizePartnerRef(rawCode);
  const hasInvalidCode = touched && rawCode.trim().length > 0 && !sanitizedCode;
  const relativePath = appendPartnerRef(`/v/${effectiveSlug}`, sanitizedCode);
  const generatedUrl = `${ORIGIN}${relativePath}`;
  const clientMessage = selectedBriefing
    ? buildPartnerClientMessage(selectedBriefing, generatedUrl)
    : generatedUrl;
  const qrCardPdfUrl = resolveMediaUrl(PARTNER_QR_CARD_PDF_PATH) ?? PARTNER_QR_CARD_PDF_FALLBACK;
  const waHref = buildWhatsAppLink("property", "Hi Bali Zero, we are a Bali B2B partner and would like to join the Co-Sell Partner Program.");

  const announce = (target: "url" | "message", nextState: "copied" | "failed", baseMessage: string) => {
    if (timerRef.current) clearTimeout(timerRef.current);
    const msg = baseMessage === lastAnnouncementRef.current ? `${baseMessage}\u00A0` : baseMessage;
    lastAnnouncementRef.current = msg;
    setCopyState(target === "url" ? nextState : "idle");
    setMessageCopyState(target === "message" ? nextState : "idle");
    setStatusMessage(msg);
    timerRef.current = setTimeout(() => {
      setCopyState("idle");
      setMessageCopyState("idle");
      setStatusMessage("");
    }, 2400);
  };

  const handleCopy = async () => {
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(generatedUrl);
      announce("url", "copied", "Copied");
    } catch {
      announce("url", "failed", "Copy failed — select and copy the link manually.");
    }
  };

  const handleCopyMessage = async () => {
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(clientMessage);
      announce("message", "copied", "Client message copied");
    } catch {
      announce("message", "failed", "Copy failed — select and copy the message manually.");
    }
  };

  return (
    <div className="space-y-12">
      <header className="space-y-5 max-w-3xl">
        <p className="text-[11px] font-semibold uppercase tracking-[0.26em] text-[var(--r19-copper)]">B2B Partner Program · Co-Sell Desk</p>
        <h1 className="text-3xl sm:text-5xl leading-[1.08] tracking-tight text-[var(--r19-ink)] [text-wrap:balance]">
          Co-Sell Zoning &amp; Regulatory Clarity With Your Clients
        </h1>
        <p className="text-base sm:text-lg leading-relaxed text-[var(--r19-muted)] [text-wrap:pretty]">
          Designed for Bali property agencies, architects, villa managers, and notaries. Run pre-offer zoning
          verification, share partner-attributed legal briefings, and follow client progress through one portal.
        </p>
        <ul aria-label="Eligible B2B partners" className="flex flex-wrap gap-2 pt-1">
          {AUDIENCES.map((audience) => (
            <li key={audience} className="rounded-full px-3 py-1 text-xs font-semibold bg-[var(--r19-wash)] text-[var(--r19-ink)] border border-[var(--r19-line)]">{audience}</li>
          ))}
        </ul>
        <div className="flex flex-wrap gap-3 pt-2">
          <Link href="/property/eligibility" className="min-h-[44px] inline-flex items-center justify-center rounded-lg px-5 py-2.5 text-sm font-semibold bg-[var(--r19-copper)] text-[var(--r19-cta-ink)]">
            Run Pre-Offer Plot Check
          </Link>
          {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- cross-domain 301 to portal host */}
          <a href="/portal/login" className="min-h-[44px] inline-flex items-center justify-center rounded-lg px-5 py-2.5 text-sm font-semibold bg-[var(--r19-surface)] text-[var(--r19-ink)] border border-[var(--r19-line-strong)]">Partner Portal Login</a>
          <a href={waHref} target="_blank" rel="noopener noreferrer" className="min-h-[44px] inline-flex items-center justify-center rounded-lg px-5 py-2.5 text-sm font-semibold text-[var(--r19-ink)] border border-[var(--r19-line)]">
            Onboard via WhatsApp
          </a>
        </div>
      </header>

      <section aria-label="Co-sell workflow" className="space-y-5">
        <h2 className="text-2xl tracking-tight text-[var(--r19-ink)]">How the 3-Step Co-Sell Workflow Works</h2>
        <ol className="grid grid-cols-1 md:grid-cols-3 gap-5">
          {WORKFLOW_STEPS.map((item) => (
            <li key={item.step} className="rounded-xl p-6 flex flex-col justify-between gap-4 bg-[var(--r19-surface)] border border-[var(--r19-line)]">
              <div className="space-y-2.5">
                <span className="font-mono text-xs font-semibold tracking-widest text-[var(--r19-copper)]">STEP {item.step}</span>
                <h3 className="text-lg leading-snug text-[var(--r19-ink)]">{item.title}</h3>
                <p className="text-sm leading-relaxed text-[var(--r19-muted)]">{item.body}</p>
              </div>
              {item.href.startsWith("/portal") ? (
                <a href={item.href} className="text-sm font-semibold underline underline-offset-4 text-[var(--r19-copper)]">{item.cta} →</a>
              ) : (
                <Link href={item.href} className="text-sm font-semibold underline underline-offset-4 text-[var(--r19-copper)]">{item.cta} →</Link>
              )}
            </li>
          ))}
        </ol>
      </section>

      <section id="cosell-link-generator" aria-labelledby="cosell-generator-heading" className="rounded-2xl p-6 sm:p-8 space-y-6 bg-[var(--r19-surface)] border border-[var(--r19-line)]">
        <div className="space-y-1.5">
          <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-[var(--r19-copper)]">Instant Client Sharing</p>
          <h2 id="cosell-generator-heading" className="text-2xl tracking-tight text-[var(--r19-ink)]">Co-Sell Briefing Link Generator</h2>
          <p className="text-sm text-[var(--r19-muted)]">Select a public briefing and enter your partner code to create an attributed share link. No login or backend setup required.</p>
        </div>

        <div role="group" aria-label="Filter briefings by channel" className="flex flex-wrap gap-2">
          {CHANNEL_FILTERS.map((tab) => {
            const active = channelFilter === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                aria-pressed={active}
                onClick={() => handleChannelChange(tab.id)}
                className={`min-h-[38px] rounded-full px-3.5 py-1.5 text-xs font-semibold cursor-pointer border transition-colors ${
                  active
                    ? "bg-[var(--r19-copper)] text-[var(--r19-cta-ink)] border-[var(--r19-copper)]"
                    : "bg-[var(--r19-paper)] text-[var(--r19-ink)] border-[var(--r19-line-strong)]"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          <div className="space-y-2">
            <label htmlFor={briefingSelectId} className="block text-sm font-semibold text-[var(--r19-ink)]">Public Video Briefing</label>
            <select id={briefingSelectId} value={effectiveSlug} onChange={(e) => setSelectedSlug(e.target.value)} className="w-full min-h-[44px] rounded-lg px-3.5 py-2 text-sm bg-[var(--r19-paper)] text-[var(--r19-ink)] border border-[var(--r19-line-strong)]">
              {filteredBriefings.map((item) => (
                <option key={item.slug} value={item.slug}>{item.title} ({item.inLanguage.toUpperCase()} · {item.aspectRatio})</option>
              ))}
            </select>
          </div>
          <div className="space-y-2">
            <label htmlFor={codeInputId} className="block text-sm font-semibold text-[var(--r19-ink)]">Partner Reference Code</label>
            <input
              id={codeInputId}
              type="text"
              value={rawCode}
              onChange={(e) => setRawCode(e.target.value)}
              onBlur={() => setTouched(true)}
              placeholder="e.g. BALIAGENT"
              maxLength={32}
              autoComplete="off"
              aria-invalid={hasInvalidCode ? "true" : "false"}
              aria-describedby={hasInvalidCode ? `${codeHintId} ${codeErrorId}` : codeHintId}
              className={`w-full min-h-[44px] rounded-lg px-3.5 py-2 text-sm uppercase bg-[var(--r19-paper)] text-[var(--r19-ink)] border ${hasInvalidCode ? "border-[#B42318]" : "border-[var(--r19-line-strong)]"}`}
            />
            <p id={codeHintId} className="text-xs text-[var(--r19-muted)]">2–32 letters, numbers, hyphens, or underscores. Normalized to uppercase.</p>
            {hasInvalidCode ? <p id={codeErrorId} className="text-xs font-medium text-[#B42318]">Use 2–32 characters with letters, numbers, hyphens, or underscores only.</p> : null}
          </div>
        </div>

        <div className="rounded-xl p-4 space-y-3 bg-[var(--r19-wash)] border border-[var(--r19-line)]">
          <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[var(--r19-muted)]">Generated Co-Sell URL</p>
          <div className="flex flex-col sm:flex-row sm:items-center gap-3">
            <code data-testid="generated-cosell-url" className="flex-1 break-all rounded-lg px-3 py-2.5 text-sm font-mono bg-[var(--r19-surface)] text-[var(--r19-ink)] border border-[var(--r19-line)]">{generatedUrl}</code>
            <div className="flex items-center gap-2 shrink-0">
              <button type="button" onClick={handleCopy} data-copied={copyState === "copied" ? "" : undefined} data-failed={copyState === "failed" ? "" : undefined} className="min-h-[44px] inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold cursor-pointer bg-[var(--r19-copper)] text-[var(--r19-cta-ink)]">
                {copyState === "copied" ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}<span>{copyState === "copied" ? "Copied" : "Copy Link"}</span>
              </button>
              <Link href={relativePath} className="min-h-[44px] inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-sm font-semibold bg-[var(--r19-surface)] text-[var(--r19-ink)] border border-[var(--r19-line-strong)]">Preview <ExternalLink size={14} aria-hidden="true" /></Link>
            </div>
          </div>
          <div className="space-y-2 pt-2 border-t border-[var(--r19-line)]">
            <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[var(--r19-muted)]">Ready-to-Forward Client Message</p>
            <div className="flex flex-col sm:flex-row sm:items-start gap-3">
              <p data-testid="generated-client-message" className="flex-1 rounded-lg px-3 py-2.5 text-sm leading-relaxed bg-[var(--r19-surface)] text-[var(--r19-ink)] border border-[var(--r19-line)]">
                {clientMessage}
              </p>
              <button
                type="button"
                onClick={handleCopyMessage}
                data-copied={messageCopyState === "copied" ? "" : undefined}
                data-failed={messageCopyState === "failed" ? "" : undefined}
                className="min-h-[44px] inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold cursor-pointer shrink-0 bg-[var(--r19-surface)] text-[var(--r19-ink)] border border-[var(--r19-line-strong)]"
              >
                {messageCopyState === "copied" ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
                <span>{messageCopyState === "copied" ? "Message Copied" : "Copy Client Message"}</span>
              </button>
            </div>
          </div>
          <span role="status" aria-live="polite" className={`block min-h-[1.25rem] text-xs font-medium ${copyState === "failed" || messageCopyState === "failed" ? "text-[#B42318]" : "text-[var(--r19-ink)]"} ${statusMessage ? "opacity-100" : "opacity-0"}`}>
            {statusMessage}
          </span>
        </div>

        <div className="rounded-xl p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-[var(--r19-paper)] border border-[var(--r19-line-strong)]">
          <div className="space-y-1">
            <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[var(--r19-copper)]">Print-Ready Desk Collateral</p>
            <h3 className="text-base font-bold text-[var(--r19-ink)]">Print-Ready Partner Desk Card (10×15 cm PDF)</h3>
            <p className="text-xs text-[var(--r19-muted)]">High-resolution 2-sided desktop QR card linking directly to zoning, anti-nominee, KBLI 55203, and tax briefings.</p>
          </div>
          <a
            href={qrCardPdfUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="min-h-[44px] inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold shrink-0 bg-[var(--r19-surface)] text-[var(--r19-ink)] border border-[var(--r19-line-strong)]"
          >
            <FileDown size={16} aria-hidden="true" />
            <span>Download QR Pocket Card PDF</span>
          </a>
        </div>
      </section>

      <footer className="rounded-xl px-5 py-4 text-xs leading-relaxed bg-[var(--r19-wash)] text-[var(--r19-muted)] border border-[var(--r19-line)]">
        Supported by {DESKS.join(" · ")}. Briefings summarize Indonesian statutory rules for orientation only; formal scopes are confirmed directly with the client.
      </footer>
    </div>
  );
}
