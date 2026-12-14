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
import type { Statement } from "./impact-types";

const denied = (err: unknown) =>
  [401, 403, 404].includes((err as { statusCode?: number })?.statusCode ?? 0);

export default function ImpactPage() {
  const identity = useSessionIdentity();
  if (!identity) return <p role="status">Sign in to view your statement.</p>;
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
  useEffect(() => {
    const invalidate = () => ++generation.current;
    const clear = () => {
      invalidate();
      setResult(null);
    };
    const check = async () => {
      const attempt = invalidate();
      setChecking(true);
      if (document.visibilityState === "hidden") return;
      try {
        const response = await api.requestWithCredential<Statement>(
          "/api/hr/impact/" + month,
        );
        if (attempt !== generation.current) return;
        if (!acceptResponse(response, identity)) {
          setResult("denied");
          return;
        }
        const data = response.data;
        setResult(
          data?.groups?.length === 6 &&
            data.months?.includes(data.month) &&
            (month === "current" || data.month === month)
            ? data
            : "failed",
        );
      } catch (err) {
        if (attempt === generation.current)
          setResult(denied(err) ? "denied" : "failed");
      } finally {
        if (attempt === generation.current) setChecking(false);
      }
    };
    void check();
    document.addEventListener("visibilitychange", check);
    window.addEventListener("pageshow", check);
    window.addEventListener("pagehide", clear);
    return () => {
      invalidate();
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("pageshow", check);
      window.removeEventListener("pagehide", clear);
    };
  }, [identity, month, refresh]);

  if (result === "denied") return <p role="status">Page unavailable</p>;
  if (result === "failed") {
    return (
      <p role="alert">
        Could not load this page.{" "}
        <button className="underline" onClick={() => reload((n) => n + 1)}>
          Try again
        </button>
      </p>
    );
  }
  if (!result || (month !== "current" && result.month !== month))
    return <p role="status">Loading…</p>;
  // A tab switch to the source register hides the dialog until the server
  // confirms access. Only the same viewer and statement can resume its draft.
  return (
    <>
      {checking && <p role="status">Checking access…</p>}
      <Activity mode={checking ? "hidden" : "visible"}>
        <Impact
          key={JSON.stringify([
            result.owner,
            result.month,
            result.plan,
            result.revision,
            result.closed,
          ])}
          data={result}
          navigate={(key) => {
            setResult(null);
            setMonth(key);
          }}
          save={async (body) => {
            const attempt = generation.current;
            if (
              checking ||
              document.visibilityState === "hidden" ||
              !isSameIdentity(identity, readSessionIdentity())
            ) {
              setResult("denied");
              throw new Error("Check your session.");
            }
            try {
              const response = await api.requestWithCredential(
                "/api/hr/impact/" + result.month,
                {
                  method: "POST",
                  body: JSON.stringify(body),
                },
              );
              if (attempt !== generation.current) return;
              if (!acceptResponse(response, identity)) {
                setResult("denied");
                return;
              }
            } catch (err) {
              if (attempt === generation.current && denied(err))
                setResult("denied");
              throw err;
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
