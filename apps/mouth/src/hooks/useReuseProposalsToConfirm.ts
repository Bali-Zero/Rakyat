"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

export function useReuseProposalsToConfirm() {
  return useQuery({
    queryKey: [
      "crm",
      "reuse-proposals-to-confirm",
      api.getUserProfile()?.id ?? "cookie-session",
    ],
    queryFn: () => api.crm.getReuseProposalsToConfirm(),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: "always",
    refetchOnMount: true,
    staleTime: 15_000,
    gcTime: 0,
    retry: false,
  });
}
