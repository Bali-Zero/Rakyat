"use client";

import { useEffect, useRef, useState, type FC } from "react";

export interface AppShareBarProps {
  url: string;
  title: string;
  labels?: { group: string; copy: string; copied: string; manual: string };
  onShare?: (channel: "copy" | "twitter" | "email") => void;
}

/** Minimal share bar: copy URL + 2 canonical channels. No third-party SDKs. */
export const AppShareBar: FC<AppShareBarProps> = ({
  url,
  title,
  labels,
  onShare,
}) => {
  const [copied, setCopied] = useState(false);
  const [manual, setManual] = useState(false);
  const copiedTimerRef = useRef<number | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (copiedTimerRef.current !== null) {
        window.clearTimeout(copiedTimerRef.current);
        copiedTimerRef.current = null;
      }
    };
  }, []);

  const copy = async () => {
    let success = true;
    try {
      await navigator.clipboard.writeText(url);
    } catch {
      success = false;
    }
    if (!mountedRef.current) return;
    if (copiedTimerRef.current !== null) {
      window.clearTimeout(copiedTimerRef.current);
      copiedTimerRef.current = null;
    }
    setCopied(success);
    setManual(!success);
    if (!success) return;
    copiedTimerRef.current = window.setTimeout(() => {
      copiedTimerRef.current = null;
      setCopied(false);
    }, 1500);
    onShare?.("copy");
    navigator.vibrate?.(4);
  };
  const twitter = `https://twitter.com/intent/tweet?text=${encodeURIComponent(title)}&url=${encodeURIComponent(url)}`;
  const mailto = `mailto:?subject=${encodeURIComponent(title)}&body=${encodeURIComponent(url)}`;
  return (
    <div
      role="group"
      aria-label={labels?.group ?? "Share"}
      style={{
        display: "flex",
        flexWrap: "wrap",
        gap: "var(--space-2)",
        fontSize: "var(--text-sm)",
      }}
    >
      <button
        type="button"
        onClick={copy}
        aria-live="polite"
        style={{
          padding: "var(--space-2) var(--space-3)",
          borderRadius: 6,
          border: "1px solid var(--color-border-subtle)",
          background: "transparent",
          cursor: "pointer",
          color: "var(--color-text-primary)",
        }}
      >
        {copied
          ? (labels?.copied ?? "Copied ✓")
          : (labels?.copy ?? "Copy link")}
      </button>
      <a
        href={twitter}
        target="_blank"
        rel="noopener noreferrer"
        onClick={() => onShare?.("twitter")}
        style={{ padding: "var(--space-2) var(--space-3)" }}
      >
        Twitter / X
      </a>
      <a
        href={mailto}
        onClick={() => onShare?.("email")}
        style={{ padding: "var(--space-2) var(--space-3)" }}
      >
        Email
      </a>
      {manual && (
        <label style={{ width: "100%", minWidth: 0 }}>
          <span role="status">
            {labels?.manual ?? "Select the link below and copy it manually."}
          </span>
          <input
            type="text"
            readOnly
            value={url}
            onFocus={(event) => event.currentTarget.select()}
            style={{
              display: "block",
              width: "100%",
              boxSizing: "border-box",
              padding: "var(--space-2)",
            }}
          />
        </label>
      )}
    </div>
  );
};
