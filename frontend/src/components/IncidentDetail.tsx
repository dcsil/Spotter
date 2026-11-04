import type { EventDetails, Incident } from "../api/types";
import { incidentKindLabel, zoneForIncident } from "../incidentDisplay";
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

  return (
    <section className="panel" aria-label="Alert detail">
      <dl>
        <div>
          <dt>Alert</dt>
          <dd className={incident.type === "crowding" ? "alert-kind crowding" : "alert-kind breach"}>
            {kind}
          </dd>
        </div>
        <div>
          <dt>Zone</dt>
          <dd>{incident.zone_name}</dd>
        </div>
        {incident.type === "crowding" && (
          <div>
            <dt>People</dt>
            <dd>
              {incident.people_count ?? "—"}
              {zone?.capacity != null ? ` (capacity ${zone.capacity})` : null}
            </dd>
          </div>
        )}
        <div>
          <dt>Confidence</dt>
          <dd>{Math.round(incident.confidence * 100)}%</dd>
        </div>
        <div>
          <dt>Time</dt>
          <dd>{new Date(incident.first_captured_at).toLocaleString()}</dd>
        </div>
      </dl>
      {incident.has_snapshot ? (
        snapshot.url ? (
          <img className="snapshot" src={snapshot.url} alt="Alert snapshot" />
        ) : (
          <p className="hint">
            {snapshot.failed ? "Snapshot unavailable." : "Loading snapshot…"}
          </p>
        )
      ) : (
        <p className="hint">No snapshot for this alert.</p>
      )}
    </section>
  );
}
