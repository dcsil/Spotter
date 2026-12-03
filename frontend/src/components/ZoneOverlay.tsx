import { useEffect, useState, type RefObject } from "react";
import type { Drone, Zone } from "../api/types";
import { poseOf } from "../map/camera";
import { coverPx, zoneInFrame } from "../map/zoneOverlay";

const colourOf = (z: Zone) => (z.capacity != null ? "#f59e0b" : z.type === "restricted" ? "#ef4444" : "#38bdf8");

/**
 * The zones' ground outlines over the live video, projected from the drone's latest pose. The video is shown with
 * object-fit: cover, so the picture is scaled and cropped to the box; the same fit is applied here.
 */
export default function ZoneOverlay({
  videoRef,
  zones,
  drone,
}: {
  videoRef: RefObject<HTMLVideoElement | null>;
  zones: Zone[];
  drone: Drone | undefined;
}) {
  const [size, setSize] = useState<{ video: { width: number; height: number }; box: { width: number; height: number } } | null>(null);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    const measure = () => {
      if (!video.videoWidth || !video.clientWidth) return;
      setSize({
        video: { width: video.videoWidth, height: video.videoHeight },
        box: { width: video.clientWidth, height: video.clientHeight },
      });
    };
    measure();
    video.addEventListener("loadedmetadata", measure);
    video.addEventListener("resize", measure);
    const observer = new ResizeObserver(measure);
    observer.observe(video);
    return () => {
      video.removeEventListener("loadedmetadata", measure);
      video.removeEventListener("resize", measure);
      observer.disconnect();
    };
  }, [videoRef]);

  const pose = drone?.online ? poseOf(drone.telemetry) : null;
  if (!size || !pose || !drone?.camera_hfov_deg) return null;
  const aspect = size.video.width / size.video.height;

  return (
    <svg className="zone-overlay" width={size.box.width} height={size.box.height} aria-label="Zones on the video">
      {zones.map((z) => {
        const f = zoneInFrame(z, pose, drone.camera_hfov_deg!, aspect);
        if (!f) return null;
        const px = f.map((p) => coverPx(p, size.video, size.box));
        const colour = colourOf(z);
        return (
          <g key={z.id}>
            <polygon points={px.map((p) => p.join(",")).join(" ")} fill={colour} fillOpacity={0.12} stroke={colour} strokeWidth={3} />
            <text x={px[0][0] + 6} y={px[0][1] + 18} fill={colour} fontSize={14} fontWeight={600}>
              {z.name}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
