"use client";

import { useId, useState } from "react";

export interface ZeroVideoPlayerProps {
  title: string;
  tag: string;
  headline: string;
  actionCue: string;
  durationSec: number;
  videoUrl: string | null;
  posterUrl: string | null;
  captionsUrl: string | null;
  transcript: string[];
  /** Above-the-fold primary player omits loading="lazy" so poster & metadata load immediately. */
  priority?: boolean;
}

export function ZeroVideoPlayer({
  title,
  tag,
  headline,
  actionCue,
  durationSec,
  videoUrl,
  posterUrl,
  captionsUrl,
  transcript,
  priority = false,
}: ZeroVideoPlayerProps) {
  const [mediaError, setMediaError] = useState(false);
  const headingId = useId();
  const transcriptId = useId();

  const canPlayVideo = Boolean(videoUrl) && !mediaError;
  const lazyAttr = !priority ? ({ loading: "lazy" } as Record<string, string>) : {};

  return (
    <figure className="w-full max-w-[380px] mx-auto">
      <figcaption id={headingId} className="sr-only">
        {title} ({durationSec} seconds)
      </figcaption>

      <div className="relative w-full aspect-[9/16] rounded-2xl overflow-hidden bg-black border border-white/10 shadow-2xl">
        {canPlayVideo && videoUrl ? (
          <video
            {...lazyAttr}
            controls
            playsInline
            preload="metadata"
            crossOrigin="anonymous"
            width={1080}
            height={1920}
            poster={posterUrl ?? undefined}
            aria-labelledby={headingId}
            aria-details={transcriptId}
            onError={() => setMediaError(true)}
            className="w-full h-full object-cover bg-black"
          >
            <source src={videoUrl} type="video/mp4" />
            {captionsUrl ? (
              <track
                src={captionsUrl}
                kind="captions"
                srcLang="en"
                label="English"
                default
              />
            ) : null}
          </video>
        ) : (
          <div className="w-full h-full flex flex-col justify-between p-6 bg-[#0a0a0a] text-white">
            <div className="inline-flex items-center gap-2 self-start rounded px-2.5 py-1 bg-white/10 border-l-2 border-[#F4C430] text-[11px] font-bold tracking-[0.08em] uppercase text-white/90">
              {tag}
            </div>

            <div className="space-y-4 text-center px-2">
              <div
                aria-hidden="true"
                className="w-10 h-0.5 bg-[#F4C430] mx-auto"
              />
              <p className="text-xl font-extrabold leading-tight tracking-tight uppercase [text-wrap:balance]">
                {headline}
              </p>
              <p className="text-sm leading-relaxed text-white/75 [text-wrap:pretty]">
                {actionCue}
              </p>
            </div>

            <div className="text-center text-[11px] tracking-[0.14em] uppercase text-white/50">
              Bali Zero · Kerobokan · {durationSec}s Briefing
            </div>
          </div>
        )}
      </div>

      <details
        id={transcriptId}
        className="mt-4 rounded-xl border border-current/15 bg-current/[0.03] px-4 py-2"
      >
        <summary className="min-h-[44px] flex items-center justify-between cursor-pointer text-sm font-semibold select-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#F4C430]">
          <span>Read full transcript ({durationSec}s)</span>
        </summary>
        <div className="pb-3 pt-1 space-y-2 text-sm leading-relaxed opacity-85 [text-wrap:pretty]">
          {transcript.map((line, index) => (
            <p key={index}>{line}</p>
          ))}
        </div>
      </details>
    </figure>
  );
}
