"use client";

/**
 * Lets an allowed viewer (the server decides who: `member_desk_view`) read
 * another member's delivery desk and proof reminder. Read-only: it only picks
 * whose desk the dashboard shows.
 *
 * Everything here is bound to the session it was read for (SESSION.md S4):
 * the capability, the member list and the pick are each stored with the
 * identity's `sub` and epoch, and count only while that is still the session
 * on screen. A failed, refused or unbound read grants and shows nothing.
 */

import React, { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { DeskMember } from "@/components/hr/DeliveryBonusDesk";
import {
  acceptResponse,
  useSessionIdentity,
  type SessionIdentity,
} from "@/lib/auth/session-identity";
import { FOCUS } from "./r19";

export const DESK_MEMBERS_PATH = "/api/hr/people/desk-members";
const CAPABILITIES_PATH = "/api/hr/me/capabilities";

interface DeskMembers {
  viewer_team_member_id: string;
  members: {
    team_member_id: string;
    name: string | null;
    role: string | null;
  }[];
}

interface Bound<T> {
  sub: string;
  epoch: number;
  value: T;
}

function current<T>(
  bound: Bound<T> | null,
  identity: SessionIdentity | null,
): T | null {
  return bound &&
    identity &&
    bound.sub === identity.sub &&
    bound.epoch === identity.epoch
    ? bound.value
    : null;
}

/**
 * Whose desk the dashboard shows, for the session on screen. `canView` is the
 * server's `member_desk_view` read for THIS session; `member` is null (the
 * viewer's own desk) unless this same session picked one and may view it.
 */
export function useMemberDeskView(): {
  canView: boolean;
  member: DeskMember | null;
  select: (member: DeskMember | null) => void;
} {
  const identity = useSessionIdentity();
  const sub = identity?.sub;
  const epoch = identity?.epoch;
  const [capability, setCapability] = useState<Bound<boolean> | null>(null);
  const [picked, setPicked] = useState<Bound<DeskMember> | null>(null);

  useEffect(() => {
    setCapability(null);
    setPicked(null);
    if (sub === undefined || epoch === undefined) return;
    const asked = { sub, epoch };
    let live = true;
    api
      .requestWithCredential<{ member_desk_view?: boolean }>(CAPABILITIES_PATH)
      .then((res) => {
        if (!live || !acceptResponse(res, asked)) return;
        setCapability({ ...asked, value: res.data.member_desk_view === true });
      })
      .catch(() => {
        /* no answer, no capability */
      });
    return () => {
      live = false;
    };
  }, [sub, epoch]);

  const select = useCallback(
    (member: DeskMember | null) => {
      setPicked(
        member && sub !== undefined && epoch !== undefined
          ? { sub, epoch, value: member }
          : null,
      );
    },
    [sub, epoch],
  );

  const canView = current(capability, identity) === true;
  return {
    canView,
    member: canView ? current(picked, identity) : null,
    select,
  };
}

export function MemberDeskPicker({
  selected,
  onSelect,
}: {
  selected: DeskMember | null;
  onSelect: (member: DeskMember | null) => void;
}) {
  const identity = useSessionIdentity();
  const [list, setList] = useState<Bound<DeskMember[]> | null>(null);
  const sub = identity?.sub;
  const epoch = identity?.epoch;

  useEffect(() => {
    setList(null);
    if (sub === undefined || epoch === undefined) return;
    const asked = { sub, epoch };
    let live = true;
    api
      .requestWithCredential<DeskMembers>(DESK_MEMBERS_PATH)
      .then((res) => {
        if (!live) return;
        if (!acceptResponse(res, asked, res.data.viewer_team_member_id)) return;
        setList({
          ...asked,
          value: res.data.members
            .filter((m) => m.team_member_id !== res.data.viewer_team_member_id)
            .map((m) => ({
              id: m.team_member_id,
              name: m.name?.trim() || "Unnamed member",
            }))
            .sort((a, b) => a.name.localeCompare(b.name)),
        });
      })
      .catch(() => {
        /* no list, no picker */
      });
    return () => {
      live = false;
    };
  }, [sub, epoch]);

  const members = current(list, identity);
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
