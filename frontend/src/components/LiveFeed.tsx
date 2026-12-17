import Hls from "hls.js";
import { useEffect, useRef, useState, type RefObject } from "react";
import type { Drone, Zone } from "../api/types";
import ZoneOverlay from "./ZoneOverlay";

const hlsBase = (import.meta.env.VITE_HLS_URL ?? "http://localhost:8888").replace(/\/$/, "");

/** How often to check whether a stream that is down has come back. */
export const PROBE_MS = 5000;

/** Where MediaMTX serves a session's path as HLS. */
export const hlsUrl = (streamPath: string) => `${hlsBase}/${streamPath.replace(/^\//, "")}/index.m3u8`;

export type FeedStatus =
  | "none"
  | "connecting"
  | "waiting"
  | "playing"
  | "stalled"
  | "lost"
  | "unsupported"
  | "unavailable";

export const feedMessages: Record<Exclude<FeedStatus, "playing">, string> = {
  none: "No drone assigned to this event.",
  connecting: "Connecting to live video…",
  waiting: "No live video. Waiting for the drone to stream…",
  stalled: "Live video stalled.",
  lost: "Live video lost. Reconnecting…",
  unsupported: "This browser can't play the live video.",
  unavailable: "Event details unavailable.",
};

const initialStatus = (streamPath: string | null | undefined, failed = false): FeedStatus =>
  failed ? "unavailable" : streamPath === undefined ? "connecting" : !streamPath ? "none" : Hls.isSupported() ? "connecting" : "unsupported";

/**
 * Plays the session's live stream (HLS from MediaMTX, the same path the worker reads). Never anything else: when
 * there is no live picture it says why, keeps checking, and switches back to live by itself when the stream returns.
 */
export default function LiveFeed({
  videoRef,
  streamPath,
  failed = false,
  zones = [],
  drone,
  onStatusChange,
}: {
  videoRef?: RefObject<HTMLVideoElement | null>;
  /** The video session's `stream_path`, e.g. "drone1". Null when the event has none; undefined while it loads. */
  streamPath?: string | null;
  /** The event could not be loaded, so there is no stream path to wait for. */
  failed?: boolean;
  /** Drawn over the video from the drone's pose, only while the live stream plays. */
  zones?: Zone[];
  drone?: Drone;
  onStatusChange?: (status: FeedStatus) => void;
}) {
  const ownRef = useRef<HTMLVideoElement>(null);
  const ref = videoRef ?? ownRef;
  const hlsRef = useRef<Hls | null>(null);
  const [showZones, setShowZones] = useState(true);
  const [status, setStatus] = useState<FeedStatus>(() => initialStatus(streamPath, failed));
  const [path, setPath] = useState(streamPath);
  const [wasFailed, setWasFailed] = useState(failed);
  // Bumped when a stream that was down answers again, to start a fresh player.
  const [attempt, setAttempt] = useState(0);

  if (path !== streamPath || wasFailed !== failed) {
    setPath(streamPath);
    setWasFailed(failed);
    setStatus(initialStatus(streamPath, failed));
  }

  useEffect(() => {
    onStatusChange?.(status);
  }, [status, onStatusChange]);

  // Another stream, or none: don't leave the previous drone's last frame behind the message.
  useEffect(() => {
    const video = ref.current;
    if (!video) return;
    video.removeAttribute("src");
    video.load();
  }, [streamPath, failed, ref]);

  useEffect(() => {
    const video = ref.current;
    if (!streamPath || !video || !Hls.isSupported()) return;
    const url = hlsUrl(streamPath);
    const hls = new Hls({ lowLatencyMode: true });
    hlsRef.current = hls;
    const abort = new AbortController();
    let probe: ReturnType<typeof setTimeout> | undefined;
    let gaveUp = false;
    let manifestLoaded = false;
    let mediaRetried = false;
    let networkRetried = false;

    const onPlaying = () => {
      if (gaveUp) return;
      mediaRetried = false;
      networkRetried = false;
      setStatus("playing");
    };

    const onStall = () => {
      if (gaveUp) return;
      setStatus((s) => (s === "playing" ? "stalled" : s));
    };

    const check = () => {
      fetch(url, { cache: "no-store", signal: abort.signal })
        .then((r) => r.ok, () => false)
        .then((up) => {
          if (abort.signal.aborted) return;
          if (up) setAttempt((n) => n + 1);
          else probe = setTimeout(check, PROBE_MS);
        });
    };

    const giveUp = () => {
      gaveUp = true;
      // Stopped but still attached, so the last frame stays (dimmed) behind the message until a new player starts.
      hls.stopLoad();
      video.pause();
      setStatus((s) => (s === "playing" || s === "stalled" || s === "lost" ? "lost" : "waiting"));
      probe = setTimeout(check, PROBE_MS);
    };

    hls.on(Hls.Events.MANIFEST_PARSED, () => {
      manifestLoaded = true;
    });
    hls.on(Hls.Events.ERROR, (_, data) => {
      if (gaveUp) return;
      if (!data.fatal) {
        if (data.details === Hls.ErrorDetails.BUFFER_STALLED_ERROR) onStall();
        return;
      }
      if (data.type === Hls.ErrorTypes.MEDIA_ERROR && !mediaRetried) {
        mediaRetried = true;
        hls.recoverMediaError();
      } else if (data.type === Hls.ErrorTypes.NETWORK_ERROR && manifestLoaded && !networkRetried) {
        networkRetried = true;
        hls.startLoad();
      } else {
        giveUp();
      }
    });
    video.addEventListener("playing", onPlaying);
    video.addEventListener("waiting", onStall);
    hls.loadSource(url);
    hls.attachMedia(video);
    void video.play().catch(() => {});
    return () => {
      abort.abort();
      clearTimeout(probe);
      video.removeEventListener("playing", onPlaying);
      video.removeEventListener("waiting", onStall);
      hls.destroy();
      hlsRef.current = null;
    };
  }, [streamPath, ref, attempt]);

  const playing = status === "playing";
  return (
    <section className="live-feed" aria-label="Live drone feed">
      <video ref={ref} className={playing ? undefined : "dimmed"} autoPlay muted playsInline />
      {!playing && (
        <p className="feed-status" role="status">
          {feedMessages[status]}
        </p>
      )}
      {playing && showZones && <ZoneOverlay videoRef={ref} zones={zones} drone={drone} />}
      {playing && zones.some((z) => z.geo_polygon) && (
        <label className="zone-toggle">
          <input type="checkbox" checked={showZones} onChange={(e) => setShowZones(e.target.checked)} /> Zones on video
        </label>
      )}
      {import.meta.env.DEV && <DevClock hlsRef={hlsRef} />}
    </section>
  );
}

const pad = (n: number, width = 2) => String(n).padStart(width, "0");

/** HH:MM:SS.mmm in local time. */
export const clockText = (d: Date) =>
  `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${pad(d.getMilliseconds(), 3)}`;

function DevClock({ hlsRef }: { hlsRef: RefObject<Hls | null> }) {
  const [tick, setTick] = useState(() => ({ now: new Date(), latency: hlsRef.current?.latency }));

  useEffect(() => {
    const id = setInterval(() => setTick({ now: new Date(), latency: hlsRef.current?.latency }), 50);
    return () => clearInterval(id);
  }, [hlsRef]);

  const { now, latency } = tick;
  return (
    <p className="dev-clock" aria-label="Dev clock">
      {clockText(now)} · latency {latency ? `${latency.toFixed(2)} s` : "—"}
    </p>
  );
}
