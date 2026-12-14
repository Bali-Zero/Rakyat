"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Play, X } from "lucide-react";
import type { TeamTrailer } from "@/lib/team-trailers";
import styles from "./TeamTrailerModal.module.css";

export interface TeamTrailerModalProps {
  memberName: string;
  memberRole: string;
  trailer: TeamTrailer;
}

export function TeamTrailerModal({
  memberName,
  memberRole,
  trailer,
}: TeamTrailerModalProps) {
  const [open, setOpen] = useState(false);
  const titleId = useId();
  const descId = useId();
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const closeButtonRef = useRef<HTMLButtonElement | null>(null);
  const wasOpenRef = useRef(false);

  useEffect(() => {
    if (open) {
      wasOpenRef.current = true;
      closeButtonRef.current?.focus();

      const onKeyDown = (event: KeyboardEvent) => {
        if (event.key === "Escape") {
          setOpen(false);
        }
      };
      window.addEventListener("keydown", onKeyDown);
      return () => {
        window.removeEventListener("keydown", onKeyDown);
      };
    }

    if (wasOpenRef.current) {
      wasOpenRef.current = false;
      triggerRef.current?.focus();
    }
    return undefined;
  }, [open]);

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={styles.triggerButton}
        onClick={() => setOpen(true)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`Watch ${trailer.durationSec}-second Indonesian intro video for ${memberName}`}
      >
        <Play size={13} strokeWidth={2.2} aria-hidden="true" />
        <span>Watch {trailer.durationSec}s intro (ID)</span>
      </button>

      {open ? (
        <div
          className={styles.backdrop}
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              setOpen(false);
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby={titleId}
            aria-describedby={descId}
            className={styles.dialog}
          >
            <div className={styles.header}>
              <div className={styles.meta}>
                <p id={titleId} className={styles.title}>
                  {memberName}
                </p>
                <p className={styles.role}>
                  {memberRole} · Bahasa Indonesia ({trailer.durationSec}s)
                </p>
              </div>
              <button
                ref={closeButtonRef}
                type="button"
                className={styles.closeButton}
                onClick={() => setOpen(false)}
                aria-label={`Close intro video for ${memberName}`}
              >
                <X size={16} strokeWidth={2.2} aria-hidden="true" />
              </button>
            </div>

            <div className={styles.videoFrame}>
              <video
                controls
                autoPlay
                playsInline
                preload="metadata"
                crossOrigin="anonymous"
                poster={trailer.posterUrl}
                width={trailer.width}
                height={trailer.height}
                aria-labelledby={titleId}
                className={styles.video}
              >
                <source src={trailer.videoUrl} type="video/mp4" />
              </video>
            </div>

            <p id={descId} className={styles.caption}>
              {trailer.description}
            </p>
          </div>
        </div>
      ) : null}
    </>
  );
}
