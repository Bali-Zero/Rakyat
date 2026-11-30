"use client";

/**
 * Lets an allowed viewer (the server decides who: `member_desk_view`) read
 * another member's delivery desk and proof reminder. Read-only: it only picks
 * whose desk the dashboard shows. Renders nothing if the list cannot be read
 * or is not bound to this session, so it can never block the dashboard.
 */

import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { DeskMember } from "@/components/hr/DeliveryBonusDesk";
import {
  acceptResponse,
  useSessionIdentity,
} from "@/lib/auth/session-identity";
import { FOCUS } from "./r19";

export const DESK_MEMBERS_PATH = "/api/hr/people/desk-members";

interface DeskMembers {
  viewer_team_member_id: string;
  members: {
    team_member_id: string;
    name: string | null;
    role: string | null;
  }[];
}

export function MemberDeskPicker({
  selected,
  onSelect,
}: {
  selected: DeskMember | null;
  onSelect: (member: DeskMember | null) => void;
}) {
  const identity = useSessionIdentity();
  const [members, setMembers] = useState<DeskMember[] | null>(null);
  const sub = identity?.sub;
  const epoch = identity?.epoch;

  useEffect(() => {
    if (!identity) return;
    let live = true;
    setMembers(null);
    api
      .requestWithCredential<DeskMembers>(DESK_MEMBERS_PATH)
      .then((res) => {
        if (!live) return;
        if (!acceptResponse(res, identity, res.data.viewer_team_member_id))
          return;
        setMembers(
          res.data.members
            .filter((m) => m.team_member_id !== res.data.viewer_team_member_id)
            .map((m) => ({
              id: m.team_member_id,
              name: m.name?.trim() || "Unnamed member",
            }))
            .sort((a, b) => a.name.localeCompare(b.name)),
        );
      })
      .catch(() => {
        /* no list, no picker */
      });
    return () => {
      live = false;
    };
    // The identity object is new on every render; its two fields are the key.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sub, epoch]);

  if (!members?.length) return null;

  return (
    <div
      data-testid="member-desk-picker"
      className="mb-4 flex flex-wrap items-center gap-3 border border-[var(--line-control)] bg-[var(--bz-card)] px-4 py-2 text-sm"
    >
      <label className="flex items-center gap-2 font-semibold">
        Desk of
        <select
          aria-label="Whose desk to show"
          className={`min-h-11 border border-[var(--line-control)] bg-[var(--bz-card)] px-2 font-normal ${FOCUS}`}
          value={selected?.id ?? ""}
          onChange={(event) =>
            onSelect(members.find((m) => m.id === event.target.value) ?? null)
          }
        >
          <option value="">Me</option>
          {members.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
      </label>
      {selected && (
        <>
          <span role="status" className="text-[var(--bz-text-2)]">
            Viewing {selected.name} · read-only
          </span>
          <button
            type="button"
            className={`min-h-11 underline underline-offset-4 ${FOCUS}`}
            onClick={() => onSelect(null)}
          >
            Back to my desk
          </button>
        </>
      )}
    </div>
  );
}
