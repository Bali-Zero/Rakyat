"use client";

import React, { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { Impact } from "./Impact";
import type { Statement } from "./impact-types";

const denied = (err: unknown) =>
  [401, 403, 404].includes((err as { statusCode?: number })?.statusCode ?? 0);

export default function ImpactPage() {
  const [month, setMonth] = useState("current");
  const [refresh, reload] = useState(0);
  const [result, setResult] = useState<Statement | "denied" | "failed" | null>(
    null,
  );
  const generation = useRef(0);
  useEffect(() => {
    const invalidate = () => {
      generation.current++;
    };
    const clear = () => {
      invalidate();
      setResult(null);
    };
    const check = () => {
      clear();
      const attempt = generation.current;
      if (document.visibilityState === "hidden") return;
      api
        .get<Statement>("/api/hr/impact/" + month)
        .then((data) => {
          if (attempt === generation.current)
            setResult(
              data?.groups?.length === 6 &&
                data.months?.includes(data.month) &&
                (month === "current" || data.month === month)
                ? data
                : "failed",
            );
        })
        .catch((err) => {
          if (attempt === generation.current)
            setResult(denied(err) ? "denied" : "failed");
        });
    };
    check();
    document.addEventListener("visibilitychange", check);
    window.addEventListener("pageshow", check);
    window.addEventListener("pagehide", clear);
    window.addEventListener("storage", check);
    return () => {
      invalidate();
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("pageshow", check);
      window.removeEventListener("pagehide", clear);
      window.removeEventListener("storage", check);
    };
  }, [month, refresh]);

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
  return (
    <Impact
      data={result}
      navigate={(key) => {
        setResult(null);
        setMonth(key);
      }}
      save={async (body) => {
        const attempt = generation.current;
        try {
          await api.post("/api/hr/impact/" + result.month, body);
        } catch (err) {
          if (attempt === generation.current && denied(err))
            setResult("denied");
          throw err;
        }
        if (attempt === generation.current) {
          setResult(null);
          setMonth(result.month);
          reload((n) => n + 1);
        }
      }}
    />
  );
}
