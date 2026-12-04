import Hls from "hls.js";
import { useEffect, useState, type RefObject } from "react";
import type { Drone, Zone } from "../api/types";
import ZoneOverlay from "./ZoneOverlay";

const fallbackSrc = import.meta.env.VITE_LIVE_FEED_URL ?? "/live-feed/dronecrowd-00112.mp4";
const hlsBase = (import.meta.env.VITE_HLS_URL ?? "http://localhost:8888").replace(/\/$/, "");

/** Where MediaMTX serves a session's path as HLS. */
export const hlsUrl = (streamPath: string) => `${hlsBase}/${streamPath.replace(/^\//, "")}/index.m3u8`;

/**
 * Plays the session's live stream (HLS from MediaMTX, the same path the worker reads). When there is none, or it
 * stops being reachable, falls back to the demo clip so the dashboard is never empty.
 */
export default function LiveFeed({
  videoRef,
  streamPath,
  zones = [],
  drone,
}: {
  videoRef?: RefObject<HTMLVideoElement | null>;
  /** The video session's `stream_path`, e.g. "drone1". Without one the demo clip plays. */
  streamPath?: string | null;
  /** Drawn over the video from the drone's pose, only while the live stream plays (never over the demo clip). */
  zones?: Zone[];
  drone?: Drone;
}) {
  const [showZones, setShowZones] = useState(true);
  const [failed, setFailed] = useState(false);
  const [live, setLive] = useState(Boolean(streamPath) && Hls.isSupported());

  useEffect(() => {
    setLive(Boolean(streamPath) && Hls.isSupported());
    setFailed(false);
  }, [streamPath]);

  useEffect(() => {
    const video = videoRef?.current;
    if (!live || !streamPath || !video) return;
    const hls = new Hls({ lowLatencyMode: true });
    hls.on(Hls.Events.ERROR, (_, data) => {
      // Not published yet (404), network gone, or undecodable: stop retrying and show the clip instead.
      if (data.fatal) setLive(false);
    });
    hls.loadSource(hlsUrl(streamPath));
    hls.attachMedia(video);
    void video.play().catch(() => {});
    return () => hls.destroy();
  }, [live, streamPath, videoRef]);

  // A fatal error shows the clip, but the stream may recover (the publisher restarts between clips):
  // retry the live feed every few seconds instead of sitting on the clip forever.
  useEffect(() => {
    if (live || !streamPath) return;
    const retry = setTimeout(() => setLive(true), 5000);
    return () => clearTimeout(retry);
  }, [live, streamPath]);

  function startFromBeginning() {
    // Only the clip has a beginning; a live stream plays from its edge.
    if (live) return;
    const video = videoRef?.current;
    if (!video) return;
    video.currentTime = 0;
    void video.play();
  }

  return (
    <section className="live-feed" aria-label="Live drone feed">
      {failed ? (
        <p className="hint feed-empty">Live feed unavailable.</p>
      ) : (
        <video
          // A new element when switching between the stream and the clip, so no old source lingers.
          key={live ? "live" : "clip"}
          ref={videoRef}
          src={live ? undefined : fallbackSrc}
          autoPlay
          muted
          playsInline
          onLoadedMetadata={startFromBeginning}
          onError={() => !live && setFailed(true)}
        />
      )}
      {live && videoRef && showZones && <ZoneOverlay videoRef={videoRef} zones={zones} drone={drone} />}
      {live && zones.some((z) => z.geo_polygon) && (
        <label className="zone-toggle">
          <input type="checkbox" checked={showZones} onChange={(e) => setShowZones(e.target.checked)} /> Zones on video
        </label>
      )}
    </section>
  );
}
