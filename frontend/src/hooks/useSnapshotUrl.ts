import { useEffect, useState } from "react";
import { getCropBlob, getSnapshotBlob } from "../api/client";

type Loader = (token: string, id: string) => Promise<Blob>;

/** Fetches an incident image with the bearer token and exposes it as an object URL, revoked on change or unmount. */
function useBlobUrl(token: string, incidentId: string, enabled: boolean, load: Loader) {
  const [state, setState] = useState<{
    id: string;
    url: string | null;
    failed: boolean;
  } | null>(null);

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    let objectUrl: string | null = null;

    load(token, incidentId)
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
  }, [token, incidentId, enabled, load]);

  // Ignore a result that belongs to a previously selected incident.
  const current = state?.id === incidentId ? state : null;
  return { url: current?.url ?? null, failed: current?.failed ?? false };
}

export function useSnapshotUrl(token: string, incidentId: string, hasSnapshot: boolean) {
  return useBlobUrl(token, incidentId, hasSnapshot, getSnapshotBlob);
}

export function useCropUrl(token: string, incidentId: string, hasCrop: boolean) {
  return useBlobUrl(token, incidentId, hasCrop, getCropBlob);
}
