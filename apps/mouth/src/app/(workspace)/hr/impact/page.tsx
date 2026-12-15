"use client";

import React, { Activity, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import {
  acceptResponse,
  isSameIdentity,
  readSessionIdentity,
  useSessionIdentity,
  type SessionIdentity,
} from "@/lib/auth/session-identity";
import { Impact } from "./Impact";
import s from "./impact.module.css";
import type { Statement } from "./impact-types";

const denied = (err: unknown) =>
  [401, 403, 404].includes((err as { statusCode?: number })?.statusCode ?? 0);

export default function ImpactPage() {
  const identity = useSessionIdentity();
  if (!identity)
    return (
      <p className={s.notice} role="status">
        Sign in to view your statement.
      </p>
    );
  return (
    <BoundStatement
      key={JSON.stringify([identity.sub, identity.epoch])}
      identity={identity}
    />
  );
}

function BoundStatement({ identity }: { identity: SessionIdentity }) {
  const [month, setMonth] = useState("current");
  const [refresh, reload] = useState(0);
  const [checking, setChecking] = useState(true);
  const [result, setResult] = useState<Statement | "denied" | "failed" | null>(
    null,
  );
  const generation = useRef(0);
  const active = useRef<Promise<void> | null>(null);
  const saving = useRef(false);
  const latest = useRef<Statement | null>(null);
  const deniedAccess = useRef(false);
  function deny() {
    deniedAccess.current = true;
    latest.current = null;
    setResult("denied");
  }
  const [offline, setOffline] = useState(false);
  useEffect(() => {
    let stopped = false;
    let timer: number | undefined;
    let running = false;
    let queued = false;
    let lastFocus = -Infinity;
    let retry = 60_000;
    const invalidate = () => {
      generation.current++;
      latest.current = null;
    };
    const pause = () => {
      window.clearTimeout(timer);
      invalidate();
      setChecking(true);
    };
    const clear = () => {
      pause();
      setResult(null);
    };
    function schedule() {
      window.clearTimeout(timer);
      if (
        !stopped &&
        !deniedAccess.current &&
        document.visibilityState !== "hidden"
      ) {
        timer = window.setTimeout(() => void check(), retry);
      }
    }
    async function check(revalidate = false) {
      if (
        stopped ||
        deniedAccess.current ||
        document.visibilityState === "hidden"
      )
        return;
      if (saving.current) {
        schedule();
        return;
      }
      window.clearTimeout(timer);
      if (running) {
        if (revalidate) queued = true;
        return;
      }
      running = true;
      const attempt = ++generation.current;
      const current = () => !stopped && attempt === generation.current;
      const previous = active.current;
      const task = (async () => {
        // Serialise a new month with an outstanding check of the previous month.
        if (previous) await previous;
        if (!current() || document.visibilityState === "hidden") return;
        try {
          const response = await api.requestWithCredential<Statement>(
            "/api/hr/impact/" + month,
            {},
            20_000,
          );
          if (!current()) return;
          if (!acceptResponse(response, identity)) {
            deny();
            return;
          }
          const data = response.data;
          if (
            data?.groups?.length !== 6 ||
            !data.months?.includes(data.month) ||
            (month !== "current" && data.month !== month)
          )
            throw new Error("Invalid statement");
          retry = 60_000;
          latest.current = data;
          setOffline(false);
          setResult(data);
        } catch (err) {
          if (!current()) return;
          latest.current = null;
          if (denied(err)) {
            deny();
          } else {
            retry = 120_000;
            // Hide the whole statement on transport failure. Keep its draft private
            // until the same session and revision are confirmed again.
            setOffline(true);
            setResult((prior) => prior ?? "failed");
          }
        }
      })();
      active.current = task;
      try {
        await task;
      } finally {
        if (active.current === task) active.current = null;
        running = false;
        if (current()) setChecking(false);
        if (queued) {
          queued = false;
          void check(true);
        } else schedule();
      }
    }
    const revalidate = () => {
      pause();
      lastFocus = Date.now();
      void check(true);
    };
    const focus = () => {
      if (Date.now() - lastFocus < 1500) return;
      lastFocus = Date.now();
      void check();
    };
    void check(true);
    document.addEventListener("visibilitychange", revalidate);
    window.addEventListener("focus", focus);
    window.addEventListener("pageshow", revalidate);
    window.addEventListener("pagehide", clear);
    return () => {
      stopped = true;
      invalidate();
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", revalidate);
      window.removeEventListener("focus", focus);
      window.removeEventListener("pageshow", revalidate);
      window.removeEventListener("pagehide", clear);
    };
  }, [identity, month, refresh]);

  if (result === "denied")
    return (
      <p className={s.notice} role="status">
        Page unavailable
      </p>
    );
  if (result === "failed") {
    return (
      <p className={s.notice} role="alert">
        Could not load this page.{" "}
        <button onClick={() => reload((n) => n + 1)}>Try again</button>
      </p>
    );
  }
  if (!result || (month !== "current" && result.month !== month))
    return (
      <p className={s.notice} role="status">
        Loading…
      </p>
    );
  // A tab switch to the source register hides the dialog until the server
  // confirms access. Only the same viewer and statement can resume its draft.
  return (
    <>
      {offline ? (
        <p className={s.notice} role="alert">
          Update failed. Figures are hidden until we can check them again.{" "}
          <button onClick={() => reload((n) => n + 1)}>Try again</button>
        </p>
      ) : (
        checking && (
          <p className={s.notice} role="status">
            Checking access…
          </p>
        )
      )}
      <Activity mode={checking || offline ? "hidden" : "visible"}>
        <Impact
          key={JSON.stringify([
            result.owner,
            result.month,
            result.plan,
            result.revision,
            result.closed,
            result.bonus_enabled,
            result.bonus?.month,
            result.bonus?.amount_idr,
          ])}
          data={result}
          navigate={(key) => {
            setResult(null);
            setMonth(key);
          }}
          save={async (body) => {
            const attempt = generation.current;
            if (saving.current || offline)
              throw new Error("Check the current statement first.");
            if (
              checking ||
              document.visibilityState === "hidden" ||
              !isSameIdentity(identity, readSessionIdentity())
            ) {
              deny();
              throw new Error("Check your session.");
            }
            saving.current = true;
            try {
              if (active.current) await active.current;
              const fresh = latest.current;
              if (
                attempt !== generation.current ||
                !fresh ||
                fresh.month !== result.month ||
                fresh.revision !== body.revision ||
                fresh.plan !== body.plan ||
                (body.action === "sign" &&
                  (!fresh.can_sign ||
                    fresh.bonus?.month !== body.bonus?.month ||
                    fresh.bonus?.amount_idr !== body.bonus?.amount_idr)) ||
                (body.reading &&
                  ![...fresh.groups.flatMap((g) => g.items), fresh.award].some(
                    (i) =>
                      i.key === body.metric &&
                      i.reading?.token === body.reading,
                  )) ||
                !isSameIdentity(identity, readSessionIdentity())
              )
                throw new Error("Check the current statement.");
              const response = await api.requestWithCredential(
                "/api/hr/impact/" + result.month,
                {
                  method: "POST",
                  body: JSON.stringify(body),
                },
              );
              if (attempt !== generation.current) return;
              if (!acceptResponse(response, identity)) {
                deny();
                return;
              }
            } catch (err) {
              if (attempt === generation.current && denied(err)) deny();
              throw err;
            } finally {
              saving.current = false;
              if (
                attempt !== generation.current &&
                document.visibilityState === "visible"
              )
                reload((n) => n + 1);
            }
            setResult(null);
            setMonth(result.month);
            reload((n) => n + 1);
          }}
        />
      </Activity>
    </>
  );
}
