import { useEffect, useRef } from "react";
import { markSeen } from "../api/client";
import type { Incident } from "../api/types";

/** Calls POST /seen the first time an unseen incident is shown. The ref keeps StrictMode's double effect to one call. */
export function useMarkSeen(token: string, incident: Incident | null) {
  const requested = useRef(new Set<string>());

  useEffect(() => {
    if (!incident || incident.first_seen_at !== null) return;
    if (requested.current.has(incident.id)) return;
    requested.current.add(incident.id);
    markSeen(token, incident.id).catch((err) => {
      requested.current.delete(incident.id);
      console.warn("Could not mark incident seen", err);
    });
  }, [token, incident]);
}
