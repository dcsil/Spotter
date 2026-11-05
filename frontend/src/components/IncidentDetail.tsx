import type { EventDetails, Incident } from "../api/types";
import { incidentKindLabel, isCrowding, zoneForIncident } from "../incidentDisplay";
import { useMarkSeen } from "../hooks/useMarkSeen";
import { useSnapshotUrl } from "../hooks/useSnapshotUrl";

interface Props {
  token: string;
  incident: Incident;
  event: EventDetails | null;
}

export default function IncidentDetail({ token, incident, event }: Props) {
  useMarkSeen(token, incident);
  const snapshot = useSnapshotUrl(token, incident.id, incident.has_snapshot);
  const zone = zoneForIncident(event?.zones, incident);
  const kind = incidentKindLabel(incident, zone);
  const crowding = isCrowding(incident);

  return (
    <section aria-label="Alert detail">
      <h2 className={crowding ? "alert-kind crowding" : "alert-kind breach"}>
        {crowding ? "Crowding" : "Zone breach"}
      </h2>
      <p className="detail-meta">
        {incident.zone_name} · {kind}
      </p>
      {incident.has_snapshot ? (
        snapshot.url ? (
          <img className="snapshot" src={snapshot.url} alt="Alert snapshot" />
        ) : (
          <p className="hint">{snapshot.failed ? "Snapshot unavailable." : "Loading snapshot…"}</p>
        )
      ) : (
        <p className="hint">No snapshot for this alert.</p>
      )}
      <p className="detail-meta">
        {Math.round(incident.confidence * 100) / 100} ·{" "}
        {new Date(incident.first_captured_at).toLocaleTimeString()}
      </p>
    </section>
  );
}
