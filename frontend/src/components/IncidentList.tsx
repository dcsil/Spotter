import type { Incident } from "../api/types";

interface Props {
  incidents: Incident[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

export default function IncidentList({ incidents, selectedId, onSelect }: Props) {
  if (incidents.length === 0) {
    return <p className="hint">No new alerts.</p>;
  }
  return (
    <ul className="incident-list">
      {incidents.map((incident) => (
        <li key={incident.id}>
          <button
            type="button"
            className={incident.id === selectedId ? "selected" : undefined}
            onClick={() => onSelect(incident.id)}
          >
            <strong>{incident.zone_name}</strong>
            <span>
              {Math.round(incident.confidence * 100)}% ·{" "}
              {new Date(incident.first_captured_at).toLocaleTimeString()}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
