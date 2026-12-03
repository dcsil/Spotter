import type { Telemetry } from "../api/types";

/**
 * Where the drone's camera sees the ground. Same flat-ground model as ml-workers/worker/camera.py, which places
 * the alerts; keep the two in step.
 */

const EARTH_RADIUS_M = 6_371_008.8;
const MAX_RANGE_M = 1000;

export type LatLon = [number, number];

export interface CameraPose {
  latitude: number;
  longitude: number;
  /** Above takeoff. */
  altitudeM: number;
  /** Compass bearing the camera faces: 0 north, 90 east. */
  yawDeg: number;
  /** 0 level, -90 straight down. */
  pitchDeg: number;
}

/** DJI reports gimbal yaw as a compass bearing, so it wins over the heading. */
export function poseOf(t: Telemetry | null | undefined): CameraPose | null {
  if (!t) return null;
  const yaw = t.gimbal_yaw_deg ?? t.heading_deg;
  if (t.latitude == null || t.longitude == null || t.altitude_m == null || t.gimbal_pitch_deg == null || yaw == null) {
    return null;
  }
  return {
    latitude: t.latitude,
    longitude: t.longitude,
    altitudeM: t.altitude_m,
    yawDeg: ((yaw % 360) + 360) % 360,
    pitchDeg: t.gimbal_pitch_deg,
  };
}

const rad = (deg: number) => (deg * Math.PI) / 180;

/** (lat, lon) seen at frame point (x, y), fractions of the frame; null at or above the horizon, or too far out. */
export function toGround(pose: CameraPose, hfovDeg: number, aspect: number, x: number, y: number): LatLon | null {
  if (pose.altitudeM <= 0) return null;
  const sy = Math.sin(rad(pose.yawDeg));
  const cy = Math.cos(rad(pose.yawDeg));
  const sp = Math.sin(rad(pose.pitchDeg));
  const cp = Math.cos(rad(pose.pitchDeg));
  const halfW = Math.tan(rad(hfovDeg) / 2);
  const a = (x - 0.5) * 2 * halfW;
  const b = ((y - 0.5) * 2 * halfW) / aspect;
  // forward + a * right + b * down, in east/north/up.
  const east = sy * cp + a * cy + b * sy * sp;
  const north = cy * cp - a * sy + b * cy * sp;
  const up = sp - b * cp;
  if (up >= 0) return null;
  const t = pose.altitudeM / -up;
  if (Math.hypot(t * east, t * north) > MAX_RANGE_M) return null;
  const lat = pose.latitude + (t * north) / EARTH_RADIUS_M / rad(1);
  const lon = pose.longitude + (t * east) / (EARTH_RADIUS_M * Math.cos(rad(pose.latitude))) / rad(1);
  return [lat, lon];
}

/**
 * The frame's outline on the ground. Where the top of the frame is sky (or past 1 km), the outline stops at the
 * highest point on each side that still meets the ground. Null if none of the frame does.
 */
export function footprint(pose: CameraPose, hfovDeg: number, aspect = 16 / 9): LatLon[] | null {
  const steps = 50;
  const highest = (x: number): LatLon | null => {
    for (let i = 0; i <= steps; i++) {
      const g = toGround(pose, hfovDeg, aspect, x, i / steps);
      if (g) return g;
    }
    return null;
  };
  const corners = [highest(0), highest(1), toGround(pose, hfovDeg, aspect, 1, 1), toGround(pose, hfovDeg, aspect, 0, 1)];
  return corners.every((c) => c !== null) ? (corners as LatLon[]) : null;
}

/** Frame point (fractions, may fall outside 0..1) showing this ground spot; null if it is behind the camera. */
export function toFrame(pose: CameraPose, hfovDeg: number, aspect: number, lat: number, lon: number): [number, number] | null {
  const [east, north] = metres(pose.latitude, pose.longitude, [lat, lon]);
  const up = -pose.altitudeM;
  const sy = Math.sin(rad(pose.yawDeg));
  const cy = Math.cos(rad(pose.yawDeg));
  const sp = Math.sin(rad(pose.pitchDeg));
  const cp = Math.cos(rad(pose.pitchDeg));
  const depth = east * sy * cp + north * cy * cp + up * sp;
  if (depth <= 1e-9) return null;
  const a = (east * cy - north * sy) / depth;
  const b = (east * sy * sp + north * cy * sp - up * cp) / depth;
  const halfW = Math.tan(rad(hfovDeg) / 2);
  return [0.5 + a / (2 * halfW), 0.5 + (b * aspect) / (2 * halfW)];
}

/** Metres east and north of (lat0, lon0). */
export function metres(lat0: number, lon0: number, [lat, lon]: LatLon): [number, number] {
  return [rad(lon - lon0) * EARTH_RADIUS_M * Math.cos(rad(lat0)), rad(lat - lat0) * EARTH_RADIUS_M];
}
