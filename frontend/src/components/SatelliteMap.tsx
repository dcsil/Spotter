import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { Fragment, useEffect, useRef } from "react";
import { CircleMarker, MapContainer, Marker, Polygon, Polyline, TileLayer, Tooltip, useMap, useMapEvents } from "react-leaflet";
import type { Drone, Incident, Zone } from "../api/types";
import { footprint, type LatLon, poseOf } from "../map/camera";
import { addCorner, moveCorner, removeCorner, type ZoneDraft } from "../map/zoneDraft";

const ESRI_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
const ESRI_ATTRIBUTION =
  "Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community";

interface Props {
  drones: Drone[];
  incidents: Incident[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  /** Saved zones, drawn on the ground: crowd zones (with a capacity) blue, the others red. */
  zones?: Zone[];
  /** Set while a zone is being drawn or edited: clicks add corners, corners drag, a click on a corner removes it. */
  draft?: ZoneDraft | null;
  onDraftChange?: (draft: ZoneDraft) => void;
  /** Where to open when there's no drone or alert to show. */
  centre?: LatLon | null;
  /** Fly the view here whenever `n` changes (a picked station or drone), and otherwise leave it to the supervisor. */
  flyTo?: { at: LatLon; n: number } | null;
}

const zoneColour = (z: Zone) => (z.capacity == null ? "#ef4444" : "#3b82f6");

const cornerIcon = L.divIcon({ className: "zone-corner", iconSize: [16, 16], iconAnchor: [8, 8] });

function FlyTo({ target }: { target: { at: LatLon; n: number } | null }) {
  const map = useMap();
  useEffect(() => {
    if (target) map.flyTo(target.at, Math.max(map.getZoom(), 18), { duration: 0.8 });
  }, [map, target]);
  return null;
}

function ClickToAddCorner({ draft, onChange }: { draft: ZoneDraft; onChange: (d: ZoneDraft) => void }) {
  useMapEvents({
    click: (e) => onChange(addCorner(draft, [e.latlng.lat, e.latlng.lng])),
  });
  return null;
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

export default function SatelliteMap({ drones, incidents, selectedId, onSelect, zones = [], draft = null, onDraftChange, centre = null, flyTo = null }: Props) {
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
    (firstPin ? [firstPin.latitude, firstPin.longitude] : null) ??
    centre;

  if (!start) return <p className="hint map-status">Waiting for the drone's position…</p>;
  const drawn = zones.filter((z) => z.geo_polygon && z.id !== draft?.zoneId);

  return (
    <>
      <MapContainer className="satellite-map" center={start} zoom={18} maxZoom={21} scrollWheelZoom>
        <TileLayer url={ESRI_TILES} attribution={ESRI_ATTRIBUTION} maxNativeZoom={19} maxZoom={21} />
        <FollowSelection id={selectedId} target={selectedAt} />
        <FlyTo target={flyTo} />
        {drawn.map((z) => (
          <Polygon
            key={`${z.id}-${z.revision}`}
            positions={z.geo_polygon!.map((p): LatLon => [p.latitude, p.longitude])}
            pathOptions={{ color: zoneColour(z), weight: 2, fillOpacity: 0.18 }}
            interactive={false}
          />
        ))}
        {draft && onDraftChange && (
          <>
            <ClickToAddCorner draft={draft} onChange={onDraftChange} />
            {draft.corners.length >= 3 ? (
              <Polygon positions={draft.corners} pathOptions={{ color: "#facc15", weight: 2, fillOpacity: 0.2 }} interactive={false} />
            ) : (
              <Polyline positions={draft.corners} pathOptions={{ color: "#facc15", weight: 2 }} interactive={false} />
            )}
            {draft.corners.map((c, i) => (
              <Marker
                // Index keys: a dragged corner keeps its marker, a removed one shifts the rest down.
                key={`${draft.corners.length}-${i}`}
                position={c}
                icon={cornerIcon}
                draggable
                eventHandlers={{
                  dragend: (e) => {
                    const at = (e.target as L.Marker).getLatLng();
                    onDraftChange(moveCorner(draft, i, [at.lat, at.lng]));
                  },
                  click: (e) => {
                    L.DomEvent.stopPropagation(e);
                    onDraftChange(removeCorner(draft, i));
                  },
                }}
              />
            ))}
          </>
        )}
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
