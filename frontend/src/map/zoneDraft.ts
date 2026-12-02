import type { GeoPoint, Station, Zone, ZoneInput } from "../api/types";
import type { LatLon } from "./camera";

export const ZONE_TYPES = ["restricted", "monitor", "landing"] as const;
export type ZoneType = (typeof ZONE_TYPES)[number];

/** A zone being drawn or edited. `zoneId` is null for one that hasn't been saved yet. */
export interface ZoneDraft {
  zoneId: string | null;
  name: string;
  type: ZoneType;
  /** Only crowd-watched zones have one; empty means the zone is only watched for breaches. */
  capacity: string;
  corners: LatLon[];
}

export const MIN_CORNERS = 3;
export const MAX_CORNERS = 100;

export const newDraft = (): ZoneDraft => ({ zoneId: null, name: "", type: "restricted", capacity: "", corners: [] });

export function draftOf(zone: Zone): ZoneDraft {
  return {
    zoneId: zone.id,
    name: zone.name,
    type: ZONE_TYPES.includes(zone.type as ZoneType) ? (zone.type as ZoneType) : "restricted",
    capacity: zone.capacity == null ? "" : String(zone.capacity),
    corners: (zone.geo_polygon ?? []).map((p) => [p.latitude, p.longitude]),
  };
}

export function addCorner(draft: ZoneDraft, at: LatLon): ZoneDraft {
  if (draft.corners.length >= MAX_CORNERS) return draft;
  return { ...draft, corners: [...draft.corners, at] };
}

export function moveCorner(draft: ZoneDraft, index: number, to: LatLon): ZoneDraft {
  return { ...draft, corners: draft.corners.map((c, i) => (i === index ? to : c)) };
}

export function removeCorner(draft: ZoneDraft, index: number): ZoneDraft {
  return { ...draft, corners: draft.corners.filter((_, i) => i !== index) };
}

/** Why the draft can't be saved yet, or null. The API checks the outline's shape (crossing edges, size) itself. */
export function problemWith(draft: ZoneDraft): string | null {
  if (!draft.name.trim()) return "Give the zone a name.";
  if (draft.corners.length < MIN_CORNERS) return `Click the map to place at least ${MIN_CORNERS} corners.`;
  if (draft.capacity.trim() !== "") {
    const n = Number(draft.capacity);
    if (!Number.isInteger(n) || n < 0 || n > 100_000) return "Capacity is a whole number of people, or empty.";
  }
  return null;
}

export function inputOf(draft: ZoneDraft): ZoneInput {
  const capacity = draft.capacity.trim();
  return {
    name: draft.name.trim(),
    type: draft.type,
    capacity: capacity === "" ? null : Number(capacity),
    geo_polygon: draft.corners.map(([latitude, longitude]): GeoPoint => ({ latitude, longitude })),
  };
}

const M_PER_DEG = 111_195;

/** Metres between two spots; flat-earth is plenty at the distances between lots. */
export function distanceM(a: LatLon, b: LatLon): number {
  const north = (b[0] - a[0]) * M_PER_DEG;
  const east = (b[1] - a[1]) * M_PER_DEG * Math.cos((((a[0] + b[0]) / 2) * Math.PI) / 180);
  return Math.hypot(north, east);
}

/** The middle of a zone's ground outline, or null for a zone with only a frame outline. */
export function centroidOf(zone: Zone): LatLon | null {
  const corners = zone.geo_polygon ?? [];
  if (corners.length === 0) return null;
  return [
    corners.reduce((s, p) => s + p.latitude, 0) / corners.length,
    corners.reduce((s, p) => s + p.longitude, 0) / corners.length,
  ];
}

/** The watch station closest to a zone, so a list of zones tells which lot each is in. Null with no stations. */
export function nearestStation(zone: Zone, stations: Station[]): Station | null {
  const at = centroidOf(zone);
  if (!at || stations.length === 0) return null;
  return stations.reduce((best, s) =>
    distanceM(at, [s.latitude, s.longitude]) < distanceM(at, [best.latitude, best.longitude]) ? s : best,
  );
}

/**
 * Where to open the editor when no drone is flying: the station nearest the first zone drawn on the ground (an
 * average over zones in different lots would land between them), else that zone, else the first station, else
 * nowhere. A drone with a pose wins over all of this (the map opens on it).
 */
export function centreFor(zones: Zone[], stations: Station[]): LatLon | null {
  const first = zones.find((z) => centroidOf(z));
  if (first) {
    const near = nearestStation(first, stations);
    return near ? [near.latitude, near.longitude] : centroidOf(first);
  }
  return stations[0] ? [stations[0].latitude, stations[0].longitude] : null;
}
