import type { Incident, Zone } from "../api/types";
import { incidentKindLabel, isCrowding, zoneForIncident } from "../incidentDisplay";

interface Props {
  incidents: Incident[];
  zones: Zone[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

export default function IncidentList({ incidents, zones, selectedId, onSelect }: Props) {
  if (incidents.length === 0) {
    return <p className="hint">No new alerts.</p>;
  }
  return (
    <ul className="incident-list">
      {incidents.map((incident) => {
        const zone = zoneForIncident(zones, incident);
        const kind = incidentKindLabel(incident, zone);
        const crowding = isCrowding(incident);
        return (
          <li key={incident.id} className="pop-in">
            <button
              type="button"
              className={incident.id === selectedId ? "selected" : undefined}
              onClick={() => onSelect(incident.id)}
            >
              <strong className={crowding ? "alert-kind crowding" : "alert-kind breach"}>
                {crowding ? "Crowding" : "Zone breach"}
              </strong>
              <span>
                {incident.zone_name} · {kind}
              </span>
              <span>
                {Math.round(incident.confidence * 100)}% ·{" "}
                {new Date(incident.first_captured_at).toLocaleTimeString()}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
