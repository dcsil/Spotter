import "leaflet/dist/leaflet.css";
import { Fragment, useEffect, useRef } from "react";
import { CircleMarker, MapContainer, Polygon, TileLayer, Tooltip, useMap } from "react-leaflet";
import type { Drone, Incident } from "../api/types";
import { footprint, type LatLon, poseOf } from "../map/camera";

const ESRI_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
const ESRI_ATTRIBUTION =
  "Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community";

interface Props {
  drones: Drone[];
  incidents: Incident[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

const pinColour = (i: Incident, selected: boolean) =>
  selected ? (i.type === "crowding" ? "#1d4ed8" : "#b91c1c") : i.type === "crowding" ? "#2563eb" : "#f59e0b";

/** Moves to the selected alert when the selection changes, and otherwise leaves the view to the supervisor. */
function FollowSelection({ id, target }: { id: string | null; target: LatLon | null }) {
  const map = useMap();
  // Read at selection time only: a pin that moves on the next poll mustn't pull the view back.
  const latest = useRef(target);
  latest.current = target;
  useEffect(() => {
    if (latest.current) map.panTo(latest.current);
  }, [map, id]);
  return null;
}

export default function SatelliteMap({ drones, incidents, selectedId, onSelect }: Props) {
  const selected = incidents.find((i) => i.id === selectedId) ?? null;
  const selectedAt: LatLon | null = selected?.geo_point
    ? [selected.geo_point.latitude, selected.geo_point.longitude]
    : null;
  const flying = drones
    .filter((d) => d.online)
    .map((d) => ({ drone: d, pose: poseOf(d.telemetry) }))
    .filter((d) => d.pose !== null);
  // Selected last, so it's drawn on top of earlier alerts at the same spot.
  const pinned = incidents
    .filter((i) => i.geo_point)
    .sort((a, b) => Number(a.id === selectedId) - Number(b.id === selectedId));
  const firstPin = pinned[0]?.geo_point;
  const start: LatLon | null =
    selectedAt ??
    (flying[0]?.pose ? [flying[0].pose.latitude, flying[0].pose.longitude] : null) ??
    (firstPin ? [firstPin.latitude, firstPin.longitude] : null);

  if (!start) return <p className="hint map-status">Waiting for the drone's position…</p>;

  return (
    <>
      <MapContainer className="satellite-map" center={start} zoom={18} maxZoom={21} scrollWheelZoom>
        <TileLayer url={ESRI_TILES} attribution={ESRI_ATTRIBUTION} maxNativeZoom={19} maxZoom={21} />
        <FollowSelection id={selectedId} target={selectedAt} />
        {flying.map(({ drone, pose }) => {
          const outline = drone.camera_hfov_deg ? footprint(pose!, drone.camera_hfov_deg) : null;
          return (
            <Fragment key={drone.id}>
              {outline && (
                <Polygon
                  positions={outline}
                  pathOptions={{ color: "#22d3ee", weight: 2, fillOpacity: 0.12 }}
                  interactive={false}
                />
              )}
              <CircleMarker
                center={[pose!.latitude, pose!.longitude]}
                radius={7}
                pathOptions={{ color: "#fff", weight: 2, fillColor: "#0891b2", fillOpacity: 1 }}
              >
                <Tooltip>
                  {drone.name} · {Math.round(pose!.altitudeM)} m
                </Tooltip>
              </CircleMarker>
            </Fragment>
          );
        })}
        {pinned.map((i) => {
          const isSelected = i.id === selectedId;
          return (
            <CircleMarker
              // A new key re-adds the layer, and Leaflet stacks layers in the order they're added.
              key={isSelected ? `${i.id}-selected` : i.id}
              center={[i.geo_point!.latitude, i.geo_point!.longitude]}
              radius={isSelected ? 10 : 7}
              pathOptions={{ color: "#fff", weight: 2, fillColor: pinColour(i, isSelected), fillOpacity: 1 }}
              eventHandlers={{ click: () => onSelect(i.id) }}
            >
              <Tooltip>
                {i.zone_name} {i.type === "crowding" ? "crowding" : "breach"}
              </Tooltip>
            </CircleMarker>
          );
        })}
      </MapContainer>
      {selected && !selected.geo_point && <p className="hint">This alert has no ground position.</p>}
    </>
  );
}
