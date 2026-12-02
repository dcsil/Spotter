import type { Drone, EventDetails, Incident } from "../api/types";
import { useEventMapUrl } from "../hooks/useEventMapUrl";
import { poseOf } from "../map/camera";
import SatelliteMap from "./SatelliteMap";

interface Props {
  token: string;
  event: EventDetails | null;
  drones: Drone[];
  incidents: Incident[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

/**
 * Picked per selected alert: the satellite map if it has a ground position, or has no site-map point and its
 * session's drone is reporting where it is; otherwise the uploaded site map with its 4-point alignment (replays).
 */
export default function EventMapPanel({ token, event, drones, incidents, selectedId, onSelect }: Props) {
  const eventDroneIds = new Set(event?.video_sessions.map((v) => v.drone_id) ?? []);
  const eventDrones = drones.filter((d) => eventDroneIds.has(d.id));
  const selected = incidents.find((i) => i.id === selectedId) ?? null;
  const sessionId = selected
    ? (selected.video_session_id ?? event?.zones.find((z) => z.id === selected.zone_id)?.video_session_id)
    : undefined;
  const droneId = event?.video_sessions.find((v) => v.id === sessionId)?.drone_id;
  const drone = eventDrones.find((d) => d.id === droneId);
  const droneLive = drone !== undefined && drone.online && poseOf(drone.telemetry) !== null;
  if (selected?.geo_point || (!selected?.map_point && droneLive)) {
    return (
      <section className="panel" aria-label="Event map">
        <SatelliteMap
          drones={eventDrones}
          incidents={incidents}
          zones={event?.zones}
          selectedId={selectedId}
          onSelect={onSelect}
        />
      </section>
    );
  }
  return <SiteMap token={token} event={event} incidents={incidents} selectedId={selectedId} onSelect={onSelect} />;
}

function SiteMap({ token, event, incidents, selectedId, onSelect }: Omit<Props, "drones">) {
  const selected = incidents.find((i) => i.id === selectedId) ?? null;
  const zoneOf = (i: Incident) => event?.zones.find((z) => z.id === i.zone_id) ?? null;
  const sessionId = selected ? (zoneOf(selected)?.video_session_id ?? null) : null;
  const map = useEventMapUrl(token, event, sessionId);

  // Only alerts on the map being shown get a dot.
  const onThisMap = incidents.filter(
    (i) => (zoneOf(i)?.video_session_id ?? null) === (sessionId ?? event?.video_sessions[0]?.id ?? null),
  );
  const selectedZone = selected ? zoneOf(selected) : null;

  return (
    <section className="panel" aria-label="Event map">
      <div className="map">
        {map.url ? (
          <img src={map.url} alt="Site map" />
        ) : (
          <p className="hint map-status">{map.failed ? "Site map unavailable." : "Loading site map…"}</p>
        )}
        {map.url && map.boundary && (
          <svg
            className="map-boundary"
            viewBox="0 0 1 1"
            preserveAspectRatio="none"
            aria-label="Monitored area"
          >
            <polygon points={map.boundary.map(([x, y]) => `${x},${y}`).join(" ")} />
          </svg>
        )}
        {onThisMap
          .filter((i) => i.map_point)
          .map((i) => {
            const [x, y] = i.map_point as [number, number];
            return (
              <button
                key={i.id}
                type="button"
                className={
                  i.id === selectedId
                    ? `map-dot selected${i.type === "crowding" ? " crowding" : ""}`
                    : `map-dot${i.type === "crowding" ? " crowding" : ""}`
                }
                style={{ left: `${x * 100}%`, top: `${y * 100}%` }}
                aria-label={`${i.zone_name} ${i.type === "crowding" ? "crowding" : "breach"}`}
                onClick={() => onSelect(i.id)}
              />
            );
          })}
        {selected && !selected.map_point && selectedZone && selectedZone.pin_x != null && selectedZone.pin_y != null && (
          <span
            className="pin"
            title={selectedZone.name}
            style={{ left: `${selectedZone.pin_x * 100}%`, top: `${selectedZone.pin_y * 100}%` }}
          />
        )}
      </div>
    </section>
  );
}
