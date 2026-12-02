/**
 * The group of practices of one client, as the read of a practice gives it.
 * The API calls a group a "case": the field names below keep the API's words,
 * the screen says "group".
 */

export type PracticeGroupMemberState = "open" | "done" | "cancelled";

export interface PracticeGroupMember {
  practice_id: number;
  /** null: a practice without a service */
  practice_type_name: string | null;
  status: string | null;
  state: PracticeGroupMemberState;
  for: string | null;
  is_this: boolean;
}

export interface PracticeGroup {
  id: number;
  title: string;
  done: number;
  total: number;
  members: PracticeGroupMember[];
}

export interface PracticeGroupCandidate {
  practice_id: number;
  practice_type_name: string | null;
  status: string | null;
  for: string | null;
}

export interface PracticeGroupOffer {
  id: number;
  title: string;
  total: number;
}

export interface PracticeGroupProposal {
  declined: boolean;
  cases: PracticeGroupOffer[];
  candidates: PracticeGroupCandidate[];
}

export interface PracticeGroupRead {
  case: PracticeGroup | null;
  proposal: PracticeGroupProposal | null;
}

export type PracticeGroupWriteResult =
  { ok: true } | { ok: false; code: string | null; status: number };
