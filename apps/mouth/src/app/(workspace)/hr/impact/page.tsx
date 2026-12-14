"use client";

import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { workDayOf } from "@/lib/format/work-day";
import { Impact, type Statement } from "./Impact";

const denied = (err: unknown) =>
  [401, 403, 404].includes((err as { statusCode?: number })?.statusCode ?? 0);

export default function ImpactPage() {
  const [month, setMonth] = useState(() => workDayOf().slice(0, 7));
  const [refresh, reload] = useState(0);
  const [result, setResult] = useState<Statement | "denied" | "failed" | null>(null);

  useEffect(() => {
    let live = true;
    let serial = 0;
    const check = () => {
      const attempt = ++serial;
      setResult(null);
      if (document.visibilityState === "hidden") return;
      api.get<Statement>("/api/hr/impact/" + month).then((data) => {
        if (live && attempt === serial) setResult(data?.month === month ? data : "failed");
      }).catch((err) => {
        if (live && attempt === serial) setResult(denied(err) ? "denied" : "failed");
      });
    };
    check();
    document.addEventListener("visibilitychange", check);
    window.addEventListener("pageshow", check);
    window.addEventListener("storage", check);
    return () => {
      live = false;
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("pageshow", check);
      window.removeEventListener("storage", check);
    };
  }, [month, refresh]);

  if (result === "denied") return <p role="status">Page unavailable</p>;
  if (result === "failed") {
    return (
      <p role="alert">
        Could not load this page.{" "}
        <button className="underline" onClick={() => reload((n) => n + 1)}>Try again</button>
      </p>
    );
  }
  if (!result || result.month !== month) return <p role="status">Loading…</p>;
  return (
    <Impact
      data={result}
      navigate={setMonth}
      save={async (body) => {
        try {
          await api.post("/api/hr/impact/" + month, body);
        } catch (err) {
          if (denied(err)) setResult("denied");
          throw err;
        }
        setResult(null);
        reload((n) => n + 1);
      }}
    />
  );
}
