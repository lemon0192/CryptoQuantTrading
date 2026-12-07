import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { SituationLiveQuote, SituationRoomPayload } from "../api/types";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

export function usePageVisible() {
  const [visible, setVisible] = useState(
    () => (typeof document === "undefined" ? true : document.visibilityState !== "hidden"),
  );
  useEffect(() => {
    if (typeof document === "undefined") return;
    const onChange = () => setVisible(document.visibilityState !== "hidden");
    document.addEventListener("visibilitychange", onChange);
    return () => document.removeEventListener("visibilitychange", onChange);
  }, []);
  return visible;
}

export function getLiveQuoteIntervalMs(theater?: string): number | false {
  if (theater === "crypto") return 5_000;
  if (theater === "kr_equity") return 15_000;
  if (theater === "us_equity") return 30_000;
  return false;
}

export function useSituationLiveQuote(data?: SituationRoomPayload) {
  const liveSyncEnabled = useWorkspaceStore((s) => s.liveSyncEnabled);
  const pageVisible = usePageVisible();
  const baseInterval = getLiveQuoteIntervalMs(data?.theater);
  const supported = Boolean(data && baseInterval !== false);

  const query = useQuery<SituationLiveQuote>({
    queryKey: ["situation-live-quote", data?.symbol],
    queryFn: ({ signal }) => api.getSituationLiveQuote(data?.symbol ?? "", signal),
    enabled: supported && liveSyncEnabled,
    refetchInterval: supported && liveSyncEnabled && pageVisible ? baseInterval : false,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: liveSyncEnabled,
  });

  return {
    ...query,
    liveSyncEnabled,
    supported,
    intervalMs: baseInterval,
  };
}
