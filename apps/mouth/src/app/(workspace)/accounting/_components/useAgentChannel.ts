import { useCallback, useEffect, useRef, useState } from "react";
import { logger } from "@/lib/logger";
import {
  accountingApi,
  type AgentChannelResponse,
} from "@/lib/api/workspace/accounting.api";
import { useAccountingPeriod } from "./accountingPeriod";

export type AgentChannelStatus = "loading" | "ok" | "failed";

const isAgentChannel = (body: unknown): body is AgentChannelResponse => {
  const b = body as Partial<AgentChannelResponse> | null | undefined;
  return Array.isArray(b?.invoices) && typeof b?.totals?.set_aside_count === "number";
};

/** The agent's channel for the page's period; nothing is fetched while there is no label. */
export function useAgentChannel(label: string | null, version: number) {
  const period = useAccountingPeriod();
  const [data, setData] = useState<AgentChannelResponse | null>(null);
  const [status, setStatus] = useState<AgentChannelStatus>("loading");
  // Token of the latest load: an older one answering late changes nothing.
  const loadReq = useRef(0);
  const enabled = label !== null;

  const load = useCallback(async () => {
    if (!enabled) return;
    const token = ++loadReq.current;
    setStatus("loading");
    try {
      const res = await accountingApi.getAgentChannel(period);
      if (!isAgentChannel(res)) throw new Error("agent-channel body malformed");
      if (loadReq.current !== token) return;
      setData(res);
      setStatus("ok");
    } catch (err) {
      logger.error("accounting agent-channel load failed", {}, err as Error);
      if (loadReq.current !== token) return;
      setStatus("failed");
    }
  }, [enabled, period]);

  useEffect(() => {
    void load();
  }, [version, load]);

  return { data, status, retry: load };
}
