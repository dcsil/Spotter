import { useEffect, useState } from "react";
import { getSnapshotBlob } from "../api/client";

/** Fetches the snapshot with the bearer token and exposes it as an object URL, revoked on change or unmount. */
export function useSnapshotUrl(
  token: string,
  incidentId: string,
  hasSnapshot: boolean,
) {
  const [state, setState] = useState<{
    id: string;
    url: string | null;
    failed: boolean;
  } | null>(null);

  useEffect(() => {
    if (!hasSnapshot) return;
    let cancelled = false;
    let objectUrl: string | null = null;

    getSnapshotBlob(token, incidentId)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setState({ id: incidentId, url: objectUrl, failed: false });
      })
      .catch(() => {
        if (!cancelled) setState({ id: incidentId, url: null, failed: true });
      });

    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [token, incidentId, hasSnapshot]);

  // Ignore a result that belongs to a previously selected incident.
  const current = state?.id === incidentId ? state : null;
  return { url: current?.url ?? null, failed: current?.failed ?? false };
}
