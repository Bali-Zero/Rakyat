"use client";

import { useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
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

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>
        <button
          type="button"
          className={styles.triggerButton}
          aria-label={`Watch ${trailer.durationSec}-second Indonesian intro video for ${memberName}`}
        >
          <Play size={13} strokeWidth={2.2} aria-hidden="true" />
          <span>Watch {trailer.durationSec}s intro (ID)</span>
        </button>
      </Dialog.Trigger>

      <Dialog.Portal>
        <Dialog.Overlay className={styles.backdrop} />
        <Dialog.Content className={styles.dialog}>
          <div className={styles.header}>
            <div className={styles.meta}>
              <Dialog.Title asChild>
                <p className={styles.title}>{memberName}</p>
              </Dialog.Title>
              <p className={styles.role}>
                {memberRole} · Bahasa Indonesia ({trailer.durationSec}s)
              </p>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className={styles.closeButton}
                aria-label={`Close intro video for ${memberName}`}
              >
                <X size={16} strokeWidth={2.2} aria-hidden="true" />
              </button>
            </Dialog.Close>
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
              aria-label={`${memberName} — ${trailer.title}`}
              className={styles.video}
            >
              <source src={trailer.videoUrl} type="video/mp4" />
            </video>
          </div>

          <Dialog.Description asChild>
            <p className={styles.caption}>{trailer.description}</p>
          </Dialog.Description>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
