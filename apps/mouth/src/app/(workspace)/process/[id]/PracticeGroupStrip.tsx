"use client";

import Link from "next/link";
import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { usePracticeGroup } from "@/lib/hooks/usePracticeGroup";
import type {
  PracticeGroupCandidate,
  PracticeGroupMember,
  PracticeGroupWriteResult,
} from "@/lib/types/practice-group";
import styles from "./PracticeGroupStrip.module.css";

const NAME_LIMIT = 120;
/** The backend refuses more than this many other practices in one create. */
const TICK_LIMIT = 20;

/** The utility classes of the legacy look, one entry for each class of the cockpit look. */
const LEGACY = {
  strip:
    "mb-6 min-w-0 rounded-[10px] border border-[var(--bz-border)] px-4 py-3 text-[var(--bz-text-1)] [overflow-wrap:anywhere] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2",
  heading:
    "m-0 text-[17px] font-semibold text-[var(--bz-text-1)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2",
  progress: "mt-0.5 text-[13px] text-[var(--bz-text-2)]",
  listLabel: "mb-1 mt-3 text-xs font-semibold text-[var(--bz-text-2)]",
  list: "m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0",
  item: "min-w-0 text-sm",
  link: "text-[var(--bz-copper-text)] underline underline-offset-2",
  for: "text-[var(--bz-text-2)]",
  tag: "ml-1.5 inline-block rounded-full border border-[var(--bz-border)] px-2 text-xs font-semibold text-[var(--bz-text-2)]",
  note: "m-0 text-sm text-[var(--bz-text-1)]",
  quiet:
    "flex flex-wrap items-center gap-2 text-[13px] text-[var(--bz-text-2)]",
  actions: "mt-2.5 flex flex-wrap items-center gap-2",
  offer: "mt-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-sm",
  offerText: "min-w-0 flex-[1_1_200px]",
  confirm: "mt-2.5 border-t border-[var(--bz-border)] pt-2.5",
  form: "mt-3 border-t border-[var(--bz-border)] pt-3",
  field: "mb-1 block text-[13px] font-semibold",
  input:
    "box-border w-full max-w-[420px] rounded-md border border-[var(--bz-border)] bg-[var(--bz-card)] px-2.5 py-1.5 text-sm text-[var(--bz-text-1)]",
  error: "mt-1 border-l-[3px] border-[var(--bz-text-2)] pl-2 text-[13px]",
  candidates: "m-0 mt-3 min-w-0 border-0 p-0",
  candidatesLegend: "p-0 text-xs font-semibold text-[var(--bz-text-2)]",
  candidate: "flex min-w-0 items-baseline gap-2 py-1 text-sm",
  limit: "m-0 text-[13px] text-[var(--bz-text-2)]",
};

type LookClass = keyof typeof LEGACY;

const KEEP = "shrink-0";

/** The sentence of a refusal or a failure: the code first, then the status. */
function failureMessage(result: { code: string | null; status: number }) {
  switch (result.code) {
    case "already_in_a_case":
      return "This practice is already in a group.";
    case "not_available":
      return "One of these practices can no longer be grouped. The list was refreshed.";
    case "case_not_available":
      return "That group is no longer available.";
    case "not_in_a_case":
      return "This practice is not in a group.";
    case "practice_closed":
      return "This practice is closed.";
  }
  if (result.status === 403) return "You can't change this practice.";
  if (result.status === 404) return "This practice is no longer available.";
  return "Couldn't save. Try again.";
}

const serviceName = (name: string | null) => name?.trim() || "Practice";

const practicesCount = (n: number) =>
  `${n} ${n === 1 ? "practice" : "practices"}`;

function Member({
  member,
  k,
}: {
  member: PracticeGroupMember;
  k: (name: LookClass) => string;
}) {
  return (
    <li className={k("item")} data-testid="practice-group-member">
      {member.is_this ? (
        <>
          <span>{serviceName(member.practice_type_name)}</span>
          {member.for && (
            <span className={k("for")}>{` for ${member.for}`}</span>
          )}
          <span className={k("tag")}>this one</span>
        </>
      ) : (
        <>
          <Link href={`/process/${member.practice_id}`} className={k("link")}>
            {serviceName(member.practice_type_name)}
          </Link>
          {member.for && (
            <span className={k("for")}>{` for ${member.for}`}</span>
          )}
          {member.state !== "open" && (
            <span className={k("tag")}>{member.state}</span>
          )}
        </>
      )}
    </li>
  );
}

/** The group of practices of this practice: who it is grouped with, and the proposal to group. */
function Strip({
  practiceId,
  canEdit,
  cockpit,
}: {
  practiceId: number;
  canEdit: boolean;
  cockpit: boolean;
}) {
  const { state, group, proposal, create, join, leave, decline } =
    usePracticeGroup(practiceId);
  const k = (name: LookClass) => (cockpit ? styles[name] : LEGACY[name]);

  // The practice this strip is for, until it unmounts: an answer that arrives later
  // announces nothing and changes nothing.
  const live = useRef<number | null>(null);
  useLayoutEffect(() => {
    live.current = practiceId;
    return () => {
      live.current = null;
    };
  }, [practiceId]);

  const busy = useRef(false);
  const [pending, setPending] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [choicesOpen, setChoicesOpen] = useState(false);
  const [formOpen, setFormOpen] = useState(false);
  const [name, setName] = useState("");
  const [ticked, setTicked] = useState<number[]>([]);
  // Where the focus goes once an action has settled and the strip is drawn again
  const [refocus, setRefocus] = useState<{ to: "strip" | "opener" } | null>(
    null,
  );

  const sectionRef = useRef<HTMLElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const groupThemRef = useRef<HTMLButtonElement>(null);
  const keepRef = useRef<HTMLButtonElement>(null);
  const removeRef = useRef<HTMLButtonElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const confirmId = useId();
  const questionId = useId();
  const nameId = useId();
  const nameErrorId = useId();

  // The focus never falls to the body. After a success it goes to the heading of the
  // group (to the strip itself when it has no heading); after a refusal it stays on the
  // button that was used if that still exists, else it goes the same way. Nothing is
  // focused when the strip is gone.
  useEffect(() => {
    if (!refocus) return;
    const button = opener.current;
    if (
      refocus.to === "opener" &&
      button?.isConnected &&
      !button.hasAttribute("disabled")
    ) {
      button.focus();
      return;
    }
    (headingRef.current ?? sectionRef.current)?.focus();
  }, [refocus]);

  useEffect(() => {
    if (formOpen) nameRef.current?.focus();
  }, [formOpen]);

  // The choices of a declined proposal open where its button was: the focus moves on.
  useEffect(() => {
    if (choicesOpen) (groupThemRef.current ?? keepRef.current)?.focus();
  }, [choicesOpen]);

  // One action at a time: the buttons are disabled while it is in flight and a second
  // click does nothing.
  const perform = async (
    send: () => Promise<PracticeGroupWriteResult>,
    onOk: () => void,
    onRefused?: () => void,
  ) => {
    if (busy.current) return;
    busy.current = true;
    setPending(true);
    const active = document.activeElement;
    opener.current =
      active instanceof HTMLElement && active !== document.body ? active : null;
    try {
      const result = await send();
      if (live.current !== practiceId) return;
      if (result.ok) {
        onOk();
        setRefocus({ to: "strip" });
      } else {
        onRefused?.();
        toast.error(failureMessage(result));
        setRefocus({ to: "opener" });
      }
    } finally {
      busy.current = false;
      if (live.current === practiceId) setPending(false);
    }
  };

  if (state !== "ready") return null;

  const hasCandidates = (proposal?.candidates.length ?? 0) > 0;
  const hasOffers = (proposal?.cases.length ?? 0) > 0;

  if (group) {
    const remove = () =>
      perform(
        () => leave(),
        () => {
          toast.success("Removed from the group.");
          setConfirming(false);
        },
        () => setConfirming(false),
      );
    return (
      <section
        ref={sectionRef}
        tabIndex={-1}
        aria-label="Group of practices"
        className={k("strip")}
        data-testid="practice-group-strip"
      >
        <h2
          ref={headingRef}
          tabIndex={-1}
          className={k("heading")}
          data-testid="practice-group-heading"
        >
          {`Part of: ${group.title}`}
        </h2>
        <p className={k("progress")}>
          {`${group.done} of ${group.total} done`}
        </p>
        <p className={k("listLabel")} id={`${questionId}-list`}>
          Practices in this group
        </p>
        <ul className={k("list")} aria-labelledby={`${questionId}-list`}>
          {group.members.map((member) => (
            <Member key={member.practice_id} member={member} k={k} />
          ))}
        </ul>
        {canEdit && (
          <div className={k("actions")}>
            <Button
              ref={removeRef}
              size="sm"
              variant="outline"
              className={KEEP}
              aria-expanded={confirming}
              aria-controls={confirmId}
              disabled={pending}
              onClick={() => setConfirming((open) => !open)}
            >
              Remove from this group
            </Button>
          </div>
        )}
        {canEdit && confirming && (
          <div
            id={confirmId}
            role="group"
            aria-labelledby={questionId}
            className={k("confirm")}
          >
            <p id={questionId} className={k("note")}>
              Remove this practice from the group? The others stay.
            </p>
            <div className={k("actions")}>
              <Button
                size="sm"
                variant="outline"
                className={KEEP}
                disabled={pending}
                onClick={() => void remove()}
              >
                Remove
              </Button>
              <Button
                size="sm"
                variant="outline"
                className={KEEP}
                disabled={pending}
                onClick={() => {
                  setConfirming(false);
                  removeRef.current?.focus();
                }}
              >
                Cancel
              </Button>
            </div>
          </div>
        )}
      </section>
    );
  }

  if (!canEdit || !proposal || (!hasCandidates && !hasOffers)) return null;

  const candidates: PracticeGroupCandidate[] = proposal.candidates;
  // A candidate that is gone after a read is no longer ticked
  const chosen = candidates
    .filter((candidate) => ticked.includes(candidate.practice_id))
    .map((candidate) => candidate.practice_id);
  const atLimit = chosen.length >= TICK_LIMIT;
  const title = name.trim();
  const tooLong = title.length > NAME_LIMIT;
  const canCreate =
    !pending && title.length > 0 && !tooLong && chosen.length > 0;

  const openForm = () => {
    setName("");
    setTicked([]);
    setFormOpen(true);
  };
  const closeForm = () => {
    setFormOpen(false);
    groupThemRef.current?.focus();
  };

  const submit = () => {
    if (!canCreate) return;
    void perform(
      () => create(title, chosen),
      () => {
        toast.success("Group created.");
        setFormOpen(false);
        setChoicesOpen(false);
        setName("");
        setTicked([]);
      },
    );
  };

  const keepSeparate = () =>
    perform(
      () => decline(),
      () => {
        toast.success("Kept separate.");
        setChoicesOpen(false);
        setFormOpen(false);
      },
    );

  const addTo = (caseId: number) =>
    perform(
      () => join(caseId),
      () => {
        toast.success("Added to the group.");
        setChoicesOpen(false);
      },
    );

  const choices = !proposal.declined || choicesOpen;
  const noun = candidates.length === 1 ? "practice" : "practices";
  const banner = hasCandidates
    ? `${candidates.length} other open ${noun} of this client. Do they belong together?`
    : "This client has a group of practices. Does this one belong to it?";

  return (
    <section
      ref={sectionRef}
      tabIndex={-1}
      aria-label="Group of practices"
      className={k("strip")}
      data-testid="practice-group-strip"
    >
      {choices ? (
        <>
          <p className={k("note")} data-testid="practice-group-banner">
            {banner}
          </p>
          <div className={k("actions")}>
            {hasCandidates && (
              <Button
                ref={groupThemRef}
                size="sm"
                className={KEEP}
                aria-expanded={formOpen}
                disabled={pending}
                onClick={openForm}
              >
                Group them
              </Button>
            )}
            <Button
              ref={keepRef}
              size="sm"
              variant="outline"
              className={KEEP}
              disabled={pending}
              onClick={() => void keepSeparate()}
            >
              Keep separate
            </Button>
          </div>
          {proposal.cases.map((offer) => (
            <div key={offer.id} className={k("offer")}>
              <span
                id={`${nameId}-offer-${offer.id}`}
                className={k("offerText")}
              >
                {`Add to: ${offer.title} (${practicesCount(offer.total)})`}
              </span>
              <Button
                size="sm"
                variant="outline"
                className={KEEP}
                aria-describedby={`${nameId}-offer-${offer.id}`}
                disabled={pending}
                onClick={() => void addTo(offer.id)}
              >
                Add
              </Button>
            </div>
          ))}
          {formOpen && hasCandidates && (
            <form
              className={k("form")}
              onSubmit={(event) => {
                event.preventDefault();
                submit();
              }}
            >
              <label htmlFor={nameId} className={k("field")}>
                Name of the group
              </label>
              <input
                id={nameId}
                ref={nameRef}
                type="text"
                className={k("input")}
                value={name}
                placeholder="Investor permit and company set-up"
                aria-invalid={tooLong || undefined}
                aria-describedby={tooLong ? nameErrorId : undefined}
                onChange={(event) => setName(event.target.value)}
              />
              {tooLong && (
                <p id={nameErrorId} role="alert" className={k("error")}>
                  {`The name can have at most ${NAME_LIMIT} characters.`}
                </p>
              )}
              <fieldset className={k("candidates")}>
                <legend className={k("candidatesLegend")}>
                  Practices in this group
                </legend>
                {candidates.map((candidate) => (
                  <label key={candidate.practice_id} className={k("candidate")}>
                    <input
                      type="checkbox"
                      checked={chosen.includes(candidate.practice_id)}
                      disabled={
                        pending ||
                        (atLimit && !chosen.includes(candidate.practice_id))
                      }
                      onChange={(event) =>
                        setTicked((current) =>
                          event.target.checked
                            ? [...current, candidate.practice_id]
                            : current.filter(
                                (value) => value !== candidate.practice_id,
                              ),
                        )
                      }
                    />
                    <span>
                      {serviceName(candidate.practice_type_name)}
                      {candidate.for ? ` for ${candidate.for}` : ""}
                    </span>
                  </label>
                ))}
              </fieldset>
              <p aria-live="polite" className={k("limit")}>
                {atLimit
                  ? `At most ${TICK_LIMIT} practices can be added at once.`
                  : ""}
              </p>
              <div className={k("actions")}>
                <Button
                  type="submit"
                  size="sm"
                  className={KEEP}
                  disabled={!canCreate}
                >
                  Create the group
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className={KEEP}
                  disabled={pending}
                  onClick={closeForm}
                >
                  Cancel
                </Button>
              </div>
            </form>
          )}
        </>
      ) : (
        <div className={k("quiet")}>
          <span>Kept separate.</span>
          <Button
            size="sm"
            variant="link"
            className={KEEP}
            onClick={() => setChoicesOpen(true)}
          >
            Group with other practices
          </Button>
        </div>
      )}
    </section>
  );
}

/**
 * The group of practices under the header of the practice page, in both looks. It shows
 * nothing while the read is not answered, when it fails, or when there is nothing to show.
 */
export function PracticeGroupStrip({
  practiceId,
  canEdit,
  cockpit = false,
}: {
  practiceId: number;
  canEdit: boolean;
  cockpit?: boolean;
}) {
  // Nothing of one practice survives on another: its state starts again
  return (
    <Strip
      key={practiceId}
      practiceId={practiceId}
      canEdit={canEdit}
      cockpit={cockpit}
    />
  );
}
