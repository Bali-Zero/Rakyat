import { Loader2 } from "lucide-react";
import { Skeleton } from "./skeleton";

export function CardListSkeleton() {
  return (
    <div className="space-y-6 p-6">
      <Skeleton variant="text" width={240} height={36} />
      <Skeleton variant="text" width={400} />
      <div className="space-y-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="rounded-lg border p-4 space-y-2">
            <Skeleton variant="text" width={200} height={24} />
            <Skeleton variant="text" width={320} />
            <Skeleton variant="text" width={280} />
          </div>
        ))}
      </div>
    </div>
  );
}

export function FilteredListSkeleton() {
  return (
    <div className="space-y-6 p-6">
      <div className="flex items-center justify-between">
        <Skeleton variant="text" width={200} height={32} />
        <Skeleton variant="rounded" width={140} height={40} />
      </div>
      <div className="flex items-center gap-3">
        <Skeleton variant="rounded" width={280} height={40} />
        <Skeleton variant="rounded" width={120} height={40} />
      </div>
      <div className="space-y-2">
        {Array.from({ length: 6 }).map((_, i) => (
          <div
            key={i}
            className="flex items-center gap-4 rounded-lg border p-4"
          >
            <Skeleton variant="circular" width={40} height={40} />
            <div className="flex-1 space-y-1">
              <Skeleton variant="text" width={200} />
              <Skeleton variant="text" width={140} />
            </div>
            <Skeleton variant="rounded" width={80} height={28} />
          </div>
        ))}
      </div>
    </div>
  );
}

export function SettingsListSkeleton() {
  return (
    <div className="space-y-6 p-6">
      <div className="space-y-1">
        <Skeleton variant="text" width={180} height={28} />
        <Skeleton variant="text" width={300} />
      </div>
      <div className="rounded-xl border divide-y">
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className="flex items-center justify-between p-4">
            <div className="space-y-1">
              <Skeleton variant="text" width={160} />
              <Skeleton variant="text" width={240} />
            </div>
            <Skeleton variant="rounded" width={60} height={28} />
          </div>
        ))}
      </div>
    </div>
  );
}

export function AnalyticsSkeleton() {
  return (
    <div className="space-y-6 p-6">
      <div className="flex items-center justify-between">
        <Skeleton variant="text" width={220} height={32} />
        <div className="flex gap-2">
          <Skeleton variant="rounded" width={100} height={36} />
          <Skeleton variant="rounded" width={100} height={36} />
        </div>
      </div>
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="rounded-xl border p-4 space-y-2">
            <Skeleton variant="text" width={80} />
            <Skeleton variant="text" width={120} height={28} />
          </div>
        ))}
      </div>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="rounded-xl border p-4">
          <Skeleton variant="text" width={160} className="mb-4" />
          <Skeleton variant="rounded" width="100%" height={220} />
        </div>
        <div className="rounded-xl border p-4">
          <Skeleton variant="text" width={140} className="mb-4" />
          <Skeleton variant="rounded" width="100%" height={220} />
        </div>
      </div>
    </div>
  );
}

export function FormSkeleton() {
  return (
    <div className="space-y-6 p-6 max-w-2xl">
      <Skeleton variant="text" width={200} height={32} />
      <div className="space-y-4">
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className="space-y-2">
            <Skeleton variant="text" width={120} />
            <Skeleton variant="rounded" width="100%" height={40} />
          </div>
        ))}
      </div>
      <div className="flex gap-3 pt-2">
        <Skeleton variant="rounded" width={120} height={40} />
        <Skeleton variant="rounded" width={100} height={40} />
      </div>
    </div>
  );
}

export function DetailGridSkeleton() {
  return (
    <div className="space-y-6 p-6">
      <div className="flex items-center gap-4">
        <Skeleton variant="circular" width={64} height={64} />
        <div className="space-y-2">
          <Skeleton variant="text" width={240} height={28} />
          <Skeleton variant="text" width={160} />
        </div>
      </div>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {Array.from({ length: 6 }).map((_, i) => (
          <div key={i} className="rounded-lg border p-4 space-y-2">
            <Skeleton variant="text" width={100} />
            <Skeleton variant="text" width={180} height={24} />
          </div>
        ))}
      </div>
    </div>
  );
}

export function ChatSkeleton() {
  return (
    <div className="flex h-full flex-col">
      <div className="border-b p-4">
        <Skeleton variant="text" width={160} height={28} />
      </div>
      <div className="flex-1 space-y-4 p-4">
        <div className="flex gap-3">
          <Skeleton variant="circular" width={36} height={36} />
          <Skeleton variant="rounded" width={240} height={64} />
        </div>
        <div className="flex gap-3 flex-row-reverse">
          <Skeleton variant="circular" width={36} height={36} />
          <Skeleton variant="rounded" width={200} height={48} />
        </div>
        <div className="flex gap-3">
          <Skeleton variant="circular" width={36} height={36} />
          <Skeleton variant="rounded" width={280} height={80} />
        </div>
        <div className="flex gap-3 flex-row-reverse">
          <Skeleton variant="circular" width={36} height={36} />
          <Skeleton variant="rounded" width={160} height={48} />
        </div>
      </div>
      <div className="border-t p-4">
        <Skeleton variant="rounded" width="100%" height={48} />
      </div>
    </div>
  );
}

export function PortalFormSkeleton() {
  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <div className="w-full max-w-sm space-y-6">
        <div className="text-center space-y-2">
          <Skeleton
            variant="circular"
            width={64}
            height={64}
            className="mx-auto"
          />
          <Skeleton
            variant="text"
            width={180}
            height={28}
            className="mx-auto"
          />
        </div>
        <div className="space-y-4">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} variant="rounded" width="100%" height={44} />
          ))}
        </div>
        <Skeleton variant="rounded" width="100%" height={44} />
      </div>
    </div>
  );
}

/**
 * The bare spinner of a dynamic route that has no page-shaped skeleton. No
 * visible text: it is streamed into the server HTML, and crawlers read
 * "Loading..." as page copy. It sits inside the route's own layout, so it
 * takes that layout's surface and leaves room for its header.
 */
export function RouteSpinner() {
  return (
    <div
      role="status"
      aria-label="Loading"
      className="flex min-h-[60vh] w-full items-center justify-center"
    >
      <Loader2
        aria-hidden="true"
        className="h-10 w-10 animate-spin text-[var(--accent)]"
      />
    </div>
  );
}
