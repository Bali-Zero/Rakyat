"use client";

import { useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import {
  analyticsApi,
  type FunnelViewResponse,
} from "@/lib/api/workspace/analytics.api";
import { STRINGS } from "@/lib/strings";

const FunnelChart = dynamic(
  () => import("@/components/analytics/FunnelChart"),
  {
    ssr: false,
    loading: () => (
      <div
        style={{ height: 300 }}
        className="animate-pulse rounded bg-[var(--bz-glass-rim)]"
        aria-hidden="true"
      />
    ),
  },
);

export default function FunnelAnalyticsPage() {
  const [data, setData] = useState<FunnelViewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    analyticsApi
      .funnelView()
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(String(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const merged = useMemo(() => {
    if (!data) return [];
    const sessionMap = new Map(data.sessions.map((s) => [s.funnel, s.count]));
    const conversionMap = new Map(
      data.conversions.map((c) => [c.funnel, c.count]),
    );
    const funnels = new Set<string>([
      ...sessionMap.keys(),
      ...conversionMap.keys(),
    ]);
    return Array.from(funnels).map((funnel) => ({
      funnel,
      sessions: sessionMap.get(funnel) ?? 0,
      conversions: conversionMap.get(funnel) ?? 0,
    }));
  }, [data]);

  const totals = useMemo(() => {
    if (!data) return { sessions: 0, conversions: 0, rate: 0 };
    const sessions = data.sessions.reduce((a, b) => a + b.count, 0);
    const conversions = data.conversions.reduce((a, b) => a + b.count, 0);
    const rate = sessions > 0 ? (conversions / sessions) * 100 : 0;
    return { sessions, conversions, rate };
  }, [data]);

  return (
    <section style={{ display: "flex", flexDirection: "column", gap: 24 }}>
      <header>
        <h1 style={{ margin: 0, fontSize: 24 }}>Funnel Analytics</h1>
        <p
          style={{
            margin: "4px 0 0",
            color: "var(--bz-text-2)",
          }}
        >
          Visits of the last 89 days: older ones are deleted. Each conversion
          counts one session linked to a signed-in client. New sessions use the
          entry funnel. Older sessions may show the last funnel visited.
        </p>
      </header>

      {loading ? (
        <p>{STRINGS.common.loading}</p>
      ) : error ? (
        <p role="alert" style={{ color: "var(--state-danger)" }}>
          {STRINGS.common.errorPrefix}: {error}
        </p>
      ) : (
        <>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(3, minmax(0, 1fr))",
              gap: 16,
            }}
          >
            <Kpi
              label={STRINGS.funnel.totalSessionsLabel}
              value={totals.sessions.toLocaleString()}
            />
            <Kpi
              label={STRINGS.funnel.conversionsLabel}
              value={totals.conversions.toLocaleString()}
            />
            <Kpi
              label={STRINGS.funnel.conversionRateLabel}
              value={`${totals.rate.toFixed(2)}%`}
            />
          </div>

          <div
            style={{
              background: "var(--bz-card)",
              border: "1px solid var(--bz-border)",
              borderRadius: 12,
              padding: 16,
              minHeight: 360,
            }}
          >
            <h2 style={{ margin: "0 0 12px", fontSize: 16 }}>
              {STRINGS.funnel.chartTitle}
            </h2>
            {merged.length === 0 ? (
              <p style={{ color: "var(--bz-text-2)" }}>
                {STRINGS.common.noData}
              </p>
            ) : (
              <FunnelChart data={merged} />
            )}
          </div>
        </>
      )}
    </section>
  );
}

function Kpi({ label, value }: { label: string; value: string }) {
  return (
    <div
      style={{
        background: "var(--bz-card)",
        border: "1px solid var(--bz-border)",
        borderRadius: 12,
        padding: 16,
      }}
    >
      <div style={{ fontSize: 12, color: "var(--bz-text-2)" }}>{label}</div>
      <div style={{ fontSize: 28, fontWeight: 600, marginTop: 4 }}>{value}</div>
    </div>
  );
}
