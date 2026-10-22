import { useCallback, useEffect, useState } from "react";
import { listNewIncidents } from "../api/client";
import type { Incident } from "../api/types";

const POLL_MS = 1500;

export function useIncidentPoll(token: string, eventId: string) {
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const next = await listNewIncidents(token, eventId);
        if (cancelled) return;
        setIncidents(next);
        setError(null);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Request failed");
        }
      }
    }

    void poll();
    const id = setInterval(() => void poll(), POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [token, eventId, tick]);

  /** Poll again right away, e.g. after a decision. */
  const refresh = useCallback(() => setTick((n) => n + 1), []);

  return { incidents, error, refresh };
}
