import { useState, type RefObject } from "react";

const src = import.meta.env.VITE_LIVE_FEED_URL ?? "/live-feed/dronecrowd-00112.mp4";

export default function LiveFeed({
  videoRef,
}: {
  videoRef?: RefObject<HTMLVideoElement | null>;
}) {
  const [failed, setFailed] = useState(false);

  function startFromBeginning() {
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
          ref={videoRef}
          src={src}
          autoPlay
          muted
          playsInline
          loop
          onLoadedMetadata={startFromBeginning}
          onError={() => setFailed(true)}
        />
      )}
    </section>
  );
}
