export type IncidentStatus = "new" | "dispatched" | "dismissed";

export interface Incident {
  id: string;
  zone_id: string;
  zone_name: string;
  /** Session whose site map `map_point` is on. */
  video_session_id: string;
  type: "zone_breach" | "crowding" | (string & {});
  confidence: number;
  /** zone_breach only. */
  track_id: number | null;
  /** Latest count, crowding only. */
  people_count: number | null;
  /** Latest [x, y] on the site map, fractions 0..1. */
  map_point: [number, number] | null;
  status: IncidentStatus;
  has_snapshot: boolean;
  detection_count: number;
  first_captured_at: string;
  last_captured_at: string;
  created_at: string;
  first_seen_at: string | null;
  decided_by: string | null;
  decided_at: string | null;
  dismiss_reason: string | null;
}

export interface Zone {
  id: string;
  name: string;
  type: "restricted" | "monitor" | "landing";
  video_session_id: string;
  polygon: number[][];
  pin_x: number;
  pin_y: number;
  /** Set means the zone is counted for crowding. */
  capacity: number | null;
}

export interface SiteMap {
  /** Static path under frontend/public, e.g. "/maps/field.svg". */
  image: string;
}

export interface VideoSession {
  id: string;
  drone_id: string;
  drone_name: string;
  stream_path: string;
  map: SiteMap | null;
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
