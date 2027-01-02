"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { MessageCircle } from "lucide-react";
import { usePortalUnreadMessages } from "@/hooks/usePortalUnreadMessages";
import { formatTemplate, usePortalCopy } from "@/lib/portal/i18n";

export function PortalMessageNotice({
  compact = false,
}: {
  compact?: boolean;
}) {
  const pathname = usePathname();
  const copy = usePortalCopy();
  const {
    data: count,
    isError,
    isFetching,
    refetch,
  } = usePortalUnreadMessages();
  if (!compact && ["/portal/chat", "/portal/messages"].includes(pathname))
    return null;
  if (!isError && !count) return null;

  return (
    <div
      className={compact ? "p-3 border-b border-[var(--bz-border)]" : "mb-5"}
    >
      <div
        role={compact ? undefined : "status"}
        aria-live={compact ? undefined : "polite"}
        aria-atomic="true"
      >
        {count ? (
          <Link
            href="/portal/messages"
            prefetch={false}
            className="flex min-h-14 items-center gap-3 rounded-lg border-2 border-[var(--bz-accent-warm)] bg-[var(--bz-accent-warm)] p-4 font-semibold text-[var(--bz-on-warm)] focus-ring"
          >
            <MessageCircle className="h-6 w-6 shrink-0" aria-hidden="true" />
            <span className="min-w-0">
              {formatTemplate(
                count === 1
                  ? copy.notice.unreadSingular
                  : copy.notice.unreadPlural,
                { n: count },
              )}
              <span className="block text-sm font-medium">
                {copy.notice.openMessages}
              </span>
            </span>
          </Link>
        ) : null}
        {isError && (
          <p className="mt-2 text-sm text-[var(--tx-secondary)]">
            {count ? copy.notice.outOfDate : copy.notice.cannotCheck}
            <button
              type="button"
              className="underline focus-ring"
              disabled={isFetching}
              onClick={() => void refetch()}
            >
              {isFetching ? copy.notice.checking : copy.notice.retry}
            </button>
          </p>
        )}
      </div>
    </div>
  );
}
