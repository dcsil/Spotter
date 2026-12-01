import { useEffect, useState } from "react";
import { listDrones } from "../api/client";
import type { Drone } from "../api/types";

// Adapters report once a second.
const POLL_MS = 1000;

/** Drones and their latest telemetry. Keeps the last good list through errors; the alert feed shows those. */
export function useDronePoll(token: string) {
  const [drones, setDrones] = useState<Drone[]>([]);

  useEffect(() => {
    let cancelled = false;
    async function poll() {
      try {
        const next = await listDrones(token);
        if (!cancelled) setDrones(next);
      } catch {
        // Keep what we had.
      }
    }
    void poll();
    const id = setInterval(() => void poll(), POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [token]);

  return drones;
}
