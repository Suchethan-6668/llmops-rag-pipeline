import { useQuery } from "@tanstack/react-query";
import { useRef } from "react";
import { api } from "../api/client";
import {
  HEALTH_RETRIES,
  HEALTH_RETRY_DELAY_MS,
  STARTUP_GRACE_MS,
} from "../lib/constants";

export type BackendStatus = "online" | "starting" | "offline";

export function useBackendHealth() {
  const bootTime = useRef(Date.now());

  const query = useQuery({
    queryKey: ["health"],
    queryFn: async () => {
      let lastError: unknown;
      for (let i = 0; i < HEALTH_RETRIES; i++) {
        try {
          return await api.health();
        } catch (err) {
          lastError = err;
          if (i < HEALTH_RETRIES - 1) {
            await new Promise((r) => setTimeout(r, HEALTH_RETRY_DELAY_MS));
          }
        }
      }
      throw lastError;
    },
    refetchInterval: 30_000,
    retry: false,
  });

  // Derive from the shared query cache so every caller agrees on the first render.
  const status: BackendStatus = (() => {
    if (query.isSuccess || query.data !== undefined) return "online";
    if (query.isError) {
      const elapsed = Date.now() - bootTime.current;
      return elapsed < STARTUP_GRACE_MS ? "starting" : "offline";
    }
    return "starting";
  })();

  return {
    status,
    backendUp: status === "online",
    lastSync: query.dataUpdatedAt ? new Date(query.dataUpdatedAt) : null,
  };
}
