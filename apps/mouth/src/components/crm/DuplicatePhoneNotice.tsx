import React from "react";
import Link from "next/link";
import type { ExistingClient } from "@/lib/api/crm/duplicate-phone";

/**
 * The 409 duplicate_phone notice shared by New Client and Edit Client: the
 * backend message plus a link naming and opening the client that already
 * holds the number. Callers may pass confirmation actions as children.
 */
export function DuplicatePhoneNotice({
  message,
  existing,
  children,
}: {
  message: string;
  existing: ExistingClient;
  children?: React.ReactNode;
}) {
  return (
    <div
      role="alert"
      className="rounded-lg border border-[color-mix(in_srgb,var(--state-danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--state-danger)_10%,transparent)] p-4 text-sm text-[var(--state-danger)]"
    >
      {message}
      <p className="mt-2">
        <Link
          href={`/clients/${existing.id}`}
          className="font-semibold underline underline-offset-2"
        >
          Open existing client #{existing.id}
          {existing.name ? ` · ${existing.name}` : ""}
        </Link>
        {existing.assignedTo ? ` — assigned to ${existing.assignedTo}` : ""}
      </p>
      {children}
    </div>
  );
}
