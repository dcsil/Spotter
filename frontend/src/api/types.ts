export type IncidentStatus = "new" | "dispatched" | "dismissed";

export interface Incident {
  id: string;
  zone_id: string;
  zone_name: string;
  /** Session whose site map `map_point` is on (the API always sends it; the demo fixtures don't). */
  video_session_id?: string;
  type: "zone_breach" | "crowding" | (string & {});
  confidence: number;
  track_id?: number | null;
  /** C18: crowding alerts carry a head count. */
  people_count?: number | null;
  /** C18: [x, y] as fractions (0..1) of the site map image. */
  map_point?: [number, number] | null;
  /** Where it is on the ground, from the drone's pose; null without telemetry (replayed footage). */
  geo_point?: GeoPoint | null;
  status: IncidentStatus;
  has_snapshot: boolean;
  /** Close-up of the person from the same frame. False on alerts saved before crops existed. */
  has_crop: boolean;
  detection_count: number;
  first_captured_at: string;
  last_captured_at: string;
  created_at: string;
  first_seen_at: string | null;
  decided_by: string | null;
  decided_at: string | null;
  dismiss_reason: string | null;
}

export interface GeoPoint {
  latitude: number;
  longitude: number;
}

/** What the drone adapter reports; every field may be missing. Altitude is above takeoff. */
export interface Telemetry {
  latitude?: number | null;
  longitude?: number | null;
  altitude_m?: number | null;
  heading_deg?: number | null;
  gimbal_pitch_deg?: number | null;
  gimbal_yaw_deg?: number | null;
  battery_percent?: number | null;
  manual_override?: boolean | null;
  home_latitude?: number | null;
  home_longitude?: number | null;
}

/** Where to watch from, as a fly-to target. */
export interface PoseInput {
  latitude: number;
  longitude: number;
  altitude_m: number;
  heading_deg: number;
  gimbal_pitch_deg: number;
}

export interface DroneTask {
  id: string;
  status: "pending" | "accepted" | "enroute" | "arrived" | "cancelled" | "done" | "failed";
  station_id: string | null;
  created_by: string | null;
}

export interface Drone {
  id: string;
  name: string;
  model: string | null;
  online: boolean;
  last_seen_at: string | null;
  telemetry: Telemetry | null;
  /** Horizontal field of view of its video; null if its model isn't configured. */
  camera_hfov_deg: number | null;
  /** The open task: pending, accepted or arrived. */
  task: DroneTask | null;
}

export interface Zone {
  id: string;
  name: string;
  type: "restricted" | "monitor" | "landing";
  video_session_id: string;
  /** Outline on the video frame (fractions). Null for a zone drawn on the map. */
  polygon: number[][] | null;
  /** Outline on the ground. Null for a zone that only has a frame outline. */
  geo_polygon: GeoPoint[] | null;
  pin_x: number | null;
  pin_y: number | null;
  capacity?: number | null;
  /** Goes up when the outline, type or capacity changes. */
  revision: number;
}

export interface GeoPoint {
  latitude: number;
  longitude: number;
}

/** What a supervisor sets on a zone. A capacity makes it a crowd zone. */
export interface ZoneInput {
  name: string;
  type: "restricted" | "monitor" | "landing";
  capacity: number | null;
  geo_polygon: GeoPoint[];
}

export interface Station {
  id: string;
  name: string;
  latitude: number;
  longitude: number;
}

export interface VideoSession {
  id: string;
  drone_id: string;
  drone_name: string;
  stream_path: string;
  /**
   * Uploaded site map: the API sends the border (fractions of the map image) and the image is fetched with the token.
   * Before an upload: `image` is a static fallback under frontend/public, e.g. "/maps/field.svg".
   */
  map?: { image?: string; boundary?: [number, number][] } | null;
}

export interface EventDetails {
  id: string;
  name: string;
  map_image_ref: string | null;
  video_sessions: VideoSession[];
  zones: Zone[];
}

export interface Supervisor {
  id: string;
  email: string;
  name: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}
