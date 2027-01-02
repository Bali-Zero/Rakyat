"use client";

/**
 * Portal Matters — V2 matter-first list.
 *
 * Renders a vertical stack of <MatterCard> per client matter (visa/company/
 * tax/property/other). Data from /api/portal/matters.
 *
 * WS3 slice 2 (GARUDA Day Edition, 2026-07-24): day-theme token alignment,
 * mirroring slice 1 (portal home, PR #3050). Masthead = copper rule +
 * Cormorant serif (--font-serif) in --tx-pure; copper small text reads
 * --bz-copper-text (armed in globals.css by slice 1; --tx-secondary
 * fallback keeps AA until that merges). No hardcoded hexes.
 */

import Link from "next/link";
import { MatterCard } from "@balizero/core";
import { usePortalMatters } from "@/hooks";
import { PortalListSkeleton } from "@/components/portal";
import {
  PortalLoadTimeout,
  usePortalLoadTimeout,
} from "@/components/portal/PortalLoadTimeout";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AlertTriangle } from "lucide-react";
import { usePortalCopy } from "@/lib/portal/i18n";

// Day masthead (GARUDA Day Edition): copper rule + Cormorant serif headline
// per concept (--font-serif, wired on <html>); Inter everywhere else.
function MattersMasthead({
  title,
  subtitle,
}: {
  title: string;
  subtitle: string;
}) {
  return (
    <section>
      <div
        aria-hidden="true"
        className="w-14 h-[3px] rounded-sm mb-4 bg-[var(--bz-copper)]"
      />
      <h1
        className="text-2xl font-semibold tracking-tight text-[var(--tx-pure)]"
        style={{ fontFamily: "var(--font-serif)" }}
      >
        {title}
      </h1>
      <p className="text-sm text-[var(--tx-secondary)] mt-1">{subtitle}</p>
    </section>
  );
}

export default function PortalMattersPage() {
  const copy = usePortalCopy();
  const { data, isLoading, isError, refetch } = usePortalMatters();
  const loadTimeout = usePortalLoadTimeout(isLoading);

  if (loadTimeout.timedOut) {
    return <PortalLoadTimeout onRetry={loadTimeout.retry} />;
  }

  if (isLoading) {
    return (
      <div className="space-y-6 py-2 sm:p-6">
        <MattersMasthead
          title={copy.matters.title}
          subtitle={copy.matters.subtitle}
        />
        <PortalListSkeleton count={5} />
      </div>
    );
  }

  if (isError) {
    return (
      <div className="space-y-6 py-2 sm:p-6">
        <MattersMasthead
          title={copy.matters.title}
          subtitle={copy.matters.subtitle}
        />
        <Alert variant="destructive">
          <AlertTriangle className="h-4 w-4" />
          <AlertTitle>{copy.matters.unableTitle}</AlertTitle>
          <AlertDescription>{copy.matters.unableDesc}</AlertDescription>
        </Alert>
        <Button onClick={() => void refetch()} variant="outline">
          {copy.matters.retry}
        </Button>
      </div>
    );
  }

  const matters = data?.matters ?? [];

  return (
    <div className="space-y-6 py-2 sm:p-6">
      <MattersMasthead
        title={copy.matters.title}
        subtitle={copy.matters.subtitle}
      />

      {matters.length === 0 ? (
        <Alert>
          <AlertTitle>{copy.matters.noOpenTitle}</AlertTitle>
          <AlertDescription>{copy.matters.noOpenDesc}</AlertDescription>
        </Alert>
      ) : (
        <section className="flex flex-col gap-3">
          {matters.map((m) => (
            <MatterCard
              key={m.id}
              title={m.title}
              type={m.type}
              progressPercent={m.progress}
              pendingDocs={m.pending_docs}
              nextDeadline={
                m.next_deadline ? new Date(m.next_deadline) : undefined
              }
              nextStep={m.next_step ?? undefined}
              action={
                <Link
                  href={`/portal/matters/${m.id}`}
                  prefetch={false}
                  className="inline-flex min-h-11 shrink-0 items-center whitespace-nowrap text-[10px] uppercase tracking-widest font-bold text-[var(--bz-copper-text,var(--tx-secondary))] hover:text-[var(--tx-pure)] transition-colors"
                >
                  {copy.matters.openArrow}
                </Link>
              }
            />
          ))}
        </section>
      )}
    </div>
  );
}
