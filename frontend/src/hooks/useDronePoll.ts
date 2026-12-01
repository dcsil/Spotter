import { useEffect, useState } from "react";
import { listDrones } from "../api/client";
import type { Drone } from "../api/types";

// Adapters report once a second.
const POLL_MS = 1000;
// After this many failed polls in a row, stop showing drones as live rather than freeze them on the map.
const FORGET_AFTER_FAILURES = 3;

/** Drones and their latest telemetry. Rides out a blip; the alert feed reports a longer outage. */
export function useDronePoll(token: string) {
  const [drones, setDrones] = useState<Drone[]>([]);

  useEffect(() => {
    let cancelled = false;
    let failures = 0;
    async function poll() {
      try {
        const next = await listDrones(token);
        failures = 0;
        if (!cancelled) setDrones(next);
      } catch {
        failures += 1;
        if (!cancelled && failures >= FORGET_AFTER_FAILURES) setDrones([]);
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
