import type { Zone } from "../api/types";
import { type CameraPose, toFrame } from "./camera";

export type Px = [number, number];

/** A zone's ground outline as frame fractions. Corners behind the camera are dropped; null if under 3 remain. */
export function zoneInFrame(zone: Zone, pose: CameraPose, hfovDeg: number, aspect: number): [number, number][] | null {
  if (!zone.geo_polygon) return null;
  const corners = zone.geo_polygon
    .map((p) => toFrame(pose, hfovDeg, aspect, p.latitude, p.longitude))
    .filter((c): c is [number, number] => c !== null);
  return corners.length >= 3 ? corners : null;
}

/**
 * Where a frame fraction lands in a box that shows the video with `object-fit: cover`: scaled until it fills the
 * box, centred, the overflow cropped.
 */
export function coverPx(
  [x, y]: [number, number],
  video: { width: number; height: number },
  box: { width: number; height: number },
): Px {
  const scale = Math.max(box.width / video.width, box.height / video.height);
  const offX = (box.width - video.width * scale) / 2;
  const offY = (box.height - video.height * scale) / 2;
  return [offX + x * video.width * scale, offY + y * video.height * scale];
}
