import { useEffect, useState } from "react";
import { getMapImageBlob } from "../api/client";
import type { EventDetails, VideoSession } from "../api/types";

export type EventMap = {
  mode: "image";
  /** Null while an uploaded site map is still loading or failed to load. */
  url: string | null;
  failed: boolean;
  /** Monitored-area outline as fractions (0..1) of the image. */
  boundary: [number, number][] | null;
};

const SAMPLE_MAPS: Record<string, string> = {
  drone1: "/maps/field.svg",
  drone2: "/maps/crowd.svg",
};
const DEFAULT_MAP = "/maps/field.svg";

/** Sample SVG for a session that has no uploaded site map (replace those files to change them). */
export function sampleMapUrl(session: VideoSession | undefined): string {
  return (session && SAMPLE_MAPS[session.id]) || DEFAULT_MAP;
}

/**
 * Site map for a video session: the uploaded reference frame (fetched with the bearer token) when the API
 * sends a border, a fixed `map.image` URL when given, otherwise the sample SVG.
 */
export function useEventMapUrl(
  token: string,
  event: EventDetails | null,
  videoSessionId: string | null,
): EventMap {
  const session =
    event?.video_sessions.find((s) => s.id === videoSessionId) ?? event?.video_sessions[0];
  const eventId = event?.id;
  const uploaded = !!session?.map?.boundary && !session.map.image;
  const sessionId = session?.id;

  const [state, setState] = useState<{
    key: string;
    url: string | null;
    failed: boolean;
  } | null>(null);
  const key = `${eventId}/${sessionId}`;

  useEffect(() => {
    if (!uploaded || !eventId || !sessionId) return;
    let cancelled = false;
    let objectUrl: string | null = null;

    getMapImageBlob(token, eventId, sessionId)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setState({ key, url: objectUrl, failed: false });
      })
      .catch(() => {
        if (!cancelled) setState({ key, url: null, failed: true });
      });

    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [token, eventId, sessionId, uploaded, key]);

  const boundary = session?.map?.boundary ?? null;
  if (!uploaded) {
    return {
      mode: "image",
      url: session?.map?.image ?? sampleMapUrl(session),
      failed: false,
      boundary,
    };
  }
  // Ignore a result that belongs to a previously shown session.
  const current = state?.key === key ? state : null;
  return { mode: "image", url: current?.url ?? null, failed: current?.failed ?? false, boundary };
}
