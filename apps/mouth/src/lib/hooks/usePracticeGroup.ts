"use client";

/**
 * The group of practices of a practice (the API's "case"): the read, and the four
 * writes of the strip on the practice page.
 *
 * Nothing of a practice outlives it. A function the hook returned for A, called after
 * the hook moved to B, does nothing: its entry compares the id it captured with a ref
 * that holds the hook's current id. Every result of a read or of an action started for
 * A (the read, the read chained after an action, an error) is checked at completion
 * against an epoch captured when it started, bumped on every change of the practice
 * and on the unmount: A, then B, then A again lets nothing of the first A through.
 */

import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import type {
  PracticeGroup,
  PracticeGroupCandidate,
  PracticeGroupMember,
  PracticeGroupOffer,
  PracticeGroupProposal,
  PracticeGroupRead,
  PracticeGroupWriteResult,
} from "@/lib/types/practice-group";

export type PracticeGroupReadState = "loading" | "ready" | "unavailable";

const MEMBER_STATES = ["open", "done", "cancelled"];

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isId(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value);
}

function isCount(value: unknown): value is number {
  return isId(value) && value >= 0;
}

function isNameOrNull(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

function hasDistinctIds(ids: number[]): boolean {
  return new Set(ids).size === ids.length;
}

function isMember(entry: unknown): entry is PracticeGroupMember {
  if (!isPlainObject(entry)) return false;
  return (
    isId(entry.practice_id) &&
    isNameOrNull(entry.practice_type_name) &&
    isNameOrNull(entry.status) &&
    typeof entry.state === "string" &&
    MEMBER_STATES.includes(entry.state) &&
    isNameOrNull(entry.for) &&
    typeof entry.is_this === "boolean"
  );
}

function isCandidate(entry: unknown): entry is PracticeGroupCandidate {
  if (!isPlainObject(entry)) return false;
  return (
    isId(entry.practice_id) &&
    isNameOrNull(entry.practice_type_name) &&
    isNameOrNull(entry.status) &&
    isNameOrNull(entry.for)
  );
}

function isOffer(entry: unknown): entry is PracticeGroupOffer {
  if (!isPlainObject(entry)) return false;
  return (
    isId(entry.id) && typeof entry.title === "string" && isCount(entry.total)
  );
}

function isGroup(entry: unknown): entry is PracticeGroup {
  if (!isPlainObject(entry)) return false;
  if (
    !isId(entry.id) ||
    typeof entry.title !== "string" ||
    !isCount(entry.done) ||
    !isCount(entry.total) ||
    !Array.isArray(entry.members) ||
    !entry.members.every(isMember)
  )
    return false;
  const members: PracticeGroupMember[] = entry.members;
  return (
    hasDistinctIds(members.map((member) => member.practice_id)) &&
    members.filter((member) => member.is_this).length <= 1
  );
}

function isProposal(entry: unknown): entry is PracticeGroupProposal {
  if (!isPlainObject(entry)) return false;
  if (
    typeof entry.declined !== "boolean" ||
    !Array.isArray(entry.cases) ||
    !entry.cases.every(isOffer) ||
    !Array.isArray(entry.candidates) ||
    !entry.candidates.every(isCandidate)
  )
    return false;
  const cases: PracticeGroupOffer[] = entry.cases;
  const candidates: PracticeGroupCandidate[] = entry.candidates;
  return (
    hasDistinctIds(cases.map((offer) => offer.id)) &&
    hasDistinctIds(candidates.map((candidate) => candidate.practice_id))
  );
}

/** The read of a body, or null: one entry that is not the expected shape invalidates the whole body. */
export function parsePracticeGroupRead(
  body: unknown,
): PracticeGroupRead | null {
  if (!isPlainObject(body) || !("case" in body) || !("proposal" in body))
    return null;
  const group = body.case;
  const proposal = body.proposal;
  if (group !== null && !isGroup(group)) return null;
  if (proposal !== null && !isProposal(proposal)) return null;
  return { case: group, proposal };
}

function errorCode(err: unknown): string | null {
  if (!(err instanceof ApiError)) return null;
  const code = (err.data as { detail?: { code?: unknown } } | undefined)?.detail
    ?.code;
  return typeof code === "string" ? code : null;
}

function failure(err: unknown): PracticeGroupWriteResult {
  return {
    ok: false,
    code: errorCode(err),
    status: err instanceof ApiError ? err.status : 0,
  };
}

/** What an action gives when its practice is no longer the hook's: nothing was sent or set. */
const OBSOLETE: PracticeGroupWriteResult = {
  ok: false,
  code: null,
  status: 0,
};

/** A refusal with one of these statuses says the picture on screen is stale. */
const STALE_STATUSES = [403, 404, 409];

const groupUrl = (practiceId: number) =>
  `/api/crm/practices/${practiceId}/case`;

interface Held {
  practiceId: number;
  state: "ready" | "unavailable";
  group: PracticeGroup | null;
  proposal: PracticeGroupProposal | null;
}

export function usePracticeGroup(practiceId: number | null | undefined) {
  const id = practiceId ?? null;
  // What was read belongs to the practice it was read for: another practice's group
  // is never exposed, not even for the moment before its own read.
  const [held, setHeld] = useState<Held | null>(null);

  // The practice the hook is on right now (null after the unmount), the epoch (bumped
  // on every change of the practice and on the unmount), and the newest read.
  const currentId = useRef<number | null>(null);
  const epoch = useRef(0);
  const newestRead = useRef(0);
  useLayoutEffect(() => {
    currentId.current = id;
    return () => {
      currentId.current = null;
      epoch.current += 1;
    };
  }, [id]);

  const read = useCallback(async (readId: number) => {
    const started = epoch.current;
    const generation = ++newestRead.current;
    let next: PracticeGroupRead | null = null;
    try {
      next = parsePracticeGroupRead(await api.get<unknown>(groupUrl(readId)));
    } catch {
      // unavailable: the page must keep working without this block
    }
    if (started !== epoch.current || generation !== newestRead.current) return;
    setHeld(
      next
        ? {
            practiceId: readId,
            state: "ready",
            group: next.case,
            proposal: next.proposal,
          }
        : {
            practiceId: readId,
            state: "unavailable",
            group: null,
            proposal: null,
          },
    );
  }, []);

  useEffect(() => {
    if (id === null) return;
    void read(id);
  }, [id, read]);

  // One write for the practice the caller captured. The entry compares that id with the
  // hook's current one; every check after an await compares the epoch of the start with
  // the current epoch. After a success, or a refusal that says the picture is stale (a
  // 409, a 403, a 404), the group is read again.
  const write = useCallback(
    async (
      writeId: number,
      send: () => Promise<unknown>,
    ): Promise<PracticeGroupWriteResult> => {
      if (currentId.current !== writeId) return OBSOLETE;
      const started = epoch.current;
      let result: PracticeGroupWriteResult = { ok: true };
      try {
        await send();
      } catch (err) {
        result = failure(err);
      }
      if (started !== epoch.current) return OBSOLETE;
      if (result.ok || STALE_STATUSES.includes(result.status)) {
        await read(writeId);
        if (started !== epoch.current) return OBSOLETE;
      }
      return result;
    },
    [read],
  );

  const create = useCallback(
    (title: string, practiceIds: number[]) =>
      id === null
        ? Promise.resolve(OBSOLETE)
        : write(id, () =>
            api.post<unknown>(groupUrl(id), {
              title,
              practice_ids: practiceIds,
            }),
          ),
    [id, write],
  );

  const join = useCallback(
    (caseId: number) =>
      id === null
        ? Promise.resolve(OBSOLETE)
        : write(id, () => api.post<unknown>(groupUrl(id), { case_id: caseId })),
    [id, write],
  );

  const leave = useCallback(
    () =>
      id === null
        ? Promise.resolve(OBSOLETE)
        : write(id, () => api.delete<unknown>(groupUrl(id))),
    [id, write],
  );

  const decline = useCallback(
    () =>
      id === null
        ? Promise.resolve(OBSOLETE)
        : write(id, () => api.post<unknown>(`${groupUrl(id)}/decline`)),
    [id, write],
  );

  const shown = held !== null && held.practiceId === id ? held : null;
  const state: PracticeGroupReadState = shown?.state ?? "loading";
  return {
    state,
    group: shown?.group ?? null,
    proposal: shown?.proposal ?? null,
    create,
    join,
    leave,
    decline,
  };
}
