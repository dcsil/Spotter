// Temporary: stands in for C18 (`map_point`, per-session maps) so dots can be clicked.
// Delete this file and VITE_MOCK_DEMO2 once the API returns these fields.
import type { EventDetails, Incident } from "../api/types";

export const useDemo2Mocks = import.meta.env.VITE_MOCK_DEMO2 === "true";

export const demo2Event: EventDetails = {
  id: "evt_demo2_mock",
  name: "Spotter Demo 2 (mock)",
  map_image_ref: null,
  video_sessions: [
    {
      id: "drone1",
      drone_id: "drn_01",
      drone_name: "Drone 1",
      stream_path: "drone1",
      map: { image: "/maps/field.svg" },
    },
    {
      id: "drone2",
      drone_id: "drn_02",
      drone_name: "Drone 2",
      stream_path: "drone2",
      map: { image: "/maps/dronecrowd-00112.svg" },
    },
  ],
  zones: [
    {
      id: "zone_restricted_1",
      name: "Restricted Area",
      type: "restricted",
      video_session_id: "drone1",
      polygon: [],
      pin_x: 0.6,
      pin_y: 0.4,
    },
    {
      id: "zone_crowd_1",
      name: "Plaza",
      type: "monitor",
      video_session_id: "drone2",
      polygon: [],
      pin_x: 0.5,
      pin_y: 0.53,
      capacity: 6,
    },
  ],
};

const now = Date.now();
const base = {
  status: "new" as const,
  has_snapshot: false,
  detection_count: 1,
  created_at: new Date(now).toISOString(),
  first_seen_at: null,
  decided_by: null,
  decided_at: null,
  dismiss_reason: null,
};

export const demo2Incidents: Incident[] = [
  {
    ...base,
    id: "00000000-0000-4000-8000-000000000001",
    zone_id: "zone_restricted_1",
    zone_name: "Restricted Area",
    type: "zone_breach",
    confidence: 0.91,
    track_id: 7,
    map_point: [0.72, 0.55],
    first_captured_at: new Date(now - 60_000).toISOString(),
    last_captured_at: new Date(now - 55_000).toISOString(),
  },
  {
    ...base,
    id: "00000000-0000-4000-8000-000000000002",
    zone_id: "zone_crowd_1",
    zone_name: "Plaza",
    type: "crowding",
    confidence: 0.8,
    people_count: 9,
    map_point: [0.5, 0.52],
    first_captured_at: new Date(now - 30_000).toISOString(),
    last_captured_at: new Date(now - 5_000).toISOString(),
  },
  {
    ...base,
    id: "00000000-0000-4000-8000-000000000003",
    zone_id: "zone_restricted_1",
    zone_name: "Restricted Area",
    type: "zone_breach",
    confidence: 0.77,
    track_id: 9,
    map_point: null,
    first_captured_at: new Date(now - 10_000).toISOString(),
    last_captured_at: new Date(now - 8_000).toISOString(),
  },
];
