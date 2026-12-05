"use client";
/**
 * "Your HR folder" (STAFF_CARD.md C15): the whole person folder 01-04 as a list. Only a
 * direct PDF/JPEG/PNG file is a link, through kita's own route; shortcuts, sheets and
 * the rest are shown muted ("ask HR for a copy"). No Drive URL is ever built here.
 *
 * Personal data: bound to the bearer's identity per src/lib/auth/SESSION.md S4, with its
 * own fetch: a response is kept only if acceptResponse() says it was fetched with THIS
 * identity's bearer and names THIS identity (team_member_id) as its owner.
 */
import React, { useEffect, useState } from "react";
import { ArrowUpRight, FolderOpen } from "lucide-react";
import { ApiError } from "@/lib/api/error-handler";
import { getMyHrFolder, type HrFolder } from "@/lib/api/hr/hr";
import {
  acceptResponse,
  isSameIdentity,
  useSessionIdentity,
  type SessionIdentity,
} from "@/lib/auth/session-identity";
import { HAIR, INK, Section, SOFT, tint, TONE } from "./hr-panels";

type Load =
  | { kind: "loading" }
  | { kind: "ready"; folder: HrFolder }
  | { kind: "no_folder" }
  | { kind: "error" };

const SHOWN = 8;

// The backend's fixed refusal: {detail: {code: "no_folder", message}} (404).
const isNoFolder = (err: ApiError) =>
  (err.data as { detail?: { code?: unknown } } | undefined)?.detail?.code ===
  "no_folder";

export const ownFolderFileUrl = (id: string) =>
  `/api/hr/me/folder/${encodeURIComponent(id)}/file`;

function SectionList({ section }: { section: HrFolder["sections"][number] }) {
  const [all, setAll] = useState(false);
  const items = all ? section.items : section.items.slice(0, SHOWN);
  const tone = TONE.me;
  return (
    <div className={`rounded-2xl border ${HAIR} p-4`}>
      <h4 className={`text-[14px] font-semibold ${INK}`}>{section.title}</h4>
      {!section.present ? (
        <p className={`mt-2 text-[13px] ${SOFT}`}>Not in your folder yet.</p>
      ) : section.items.length === 0 ? (
        <p className={`mt-2 text-[13px] ${SOFT}`}>Nothing here yet.</p>
      ) : (
        <ul className="mt-2 flex flex-col gap-1.5">
          {items.map((item, i) => (
            <li key={`${i}-${item.id ?? item.name}`} className="min-w-0">
              {item.openable && item.id ? (
                <a
                  href={ownFolderFileUrl(item.id)}
                  target="_blank"
                  rel="noopener noreferrer"
                  referrerPolicy="no-referrer"
                  className="inline-flex max-w-full items-center gap-1.5 rounded-full px-3 py-1.5 text-[13px] font-semibold"
                  style={{ color: tone, background: tint(tone, 14) }}
                >
                  <span className="truncate">{item.name}</span>
                  <ArrowUpRight className="h-3.5 w-3.5 shrink-0" aria-hidden />
                </a>
              ) : (
                <span className={`text-[13px] ${SOFT}`}>
                  <span className="break-words [overflow-wrap:anywhere]">
                    {item.name}
                  </span>{" "}
                  · ask HR for a copy
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {section.items.length > SHOWN && !all && (
        <button
          type="button"
          onClick={() => setAll(true)}
          className="mt-2 text-[13px] font-semibold"
          style={{ color: tone }}
        >
          Show all ({section.items.length})
        </button>
      )}
      {section.truncated && (
        <p className={`mt-2 text-[12px] ${SOFT}`}>
          Only the first {section.items.length} are listed. Ask HR for the rest.
        </p>
      )}
    </div>
  );
}

export function OwnHrFolder() {
  const identity = useSessionIdentity();
  const [slot, setSlot] = useState<{
    owner: SessionIdentity | null;
    load: Load;
  }>({ owner: null, load: { kind: "loading" } });
  const load: Load =
    identity && isSameIdentity(slot.owner, identity)
      ? slot.load
      : { kind: "loading" };

  useEffect(() => {
    setSlot({ owner: null, load: { kind: "loading" } });
    if (!identity) return;
    let live = true;
    getMyHrFolder()
      .then((res) => {
        if (!live) return;
        setSlot({
          owner: identity,
          load: acceptResponse(res, identity, res.data.team_member_id)
            ? { kind: "ready", folder: res.data }
            : { kind: "error" },
        });
      })
      .catch((err: unknown) => {
        if (!live) return;
        const missing =
          err instanceof ApiError && err.statusCode === 404 && isNoFolder(err);
        setSlot({
          owner: identity,
          load: missing ? { kind: "no_folder" } : { kind: "error" },
        });
      });
    return () => {
      live = false;
    };
  }, [identity]);

  return (
    <div className="mt-8">
      <Section title="Your HR folder" icon={FolderOpen} tone={TONE.me}>
        {load.kind === "loading" && (
          <p className={`text-[13px] ${SOFT}`} role="status">
            Loading your folder…
          </p>
        )}
        {load.kind === "no_folder" && (
          <p className={`text-[13px] ${SOFT}`} role="status">
            HR has not set up your folder yet. Ask HR.
          </p>
        )}
        {load.kind === "error" && (
          <p className={`text-[13px] ${SOFT}`} role="status">
            We could not load your HR folder. Reload to try again.
          </p>
        )}
        {load.kind === "ready" && (
          <div className="grid gap-3 md:grid-cols-2">
            {load.folder.sections.map((section) => (
              <SectionList key={section.key} section={section} />
            ))}
          </div>
        )}
      </Section>
    </div>
  );
}
