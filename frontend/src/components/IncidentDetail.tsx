import type { Incident } from "../api/types";
import { useMarkSeen } from "../hooks/useMarkSeen";
import { useSnapshotUrl } from "../hooks/useSnapshotUrl";

interface Props {
  token: string;
  incident: Incident;
}

export default function IncidentDetail({ token, incident }: Props) {
  useMarkSeen(token, incident);
  const snapshot = useSnapshotUrl(token, incident.id, incident.has_snapshot);

  return (
    <section className="panel" aria-label="Alert detail">
      <dl>
        <div>
          <dt>Type</dt>
          <dd>{incident.type}</dd>
        </div>
        <div>
          <dt>Zone</dt>
          <dd>{incident.zone_name}</dd>
        </div>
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
