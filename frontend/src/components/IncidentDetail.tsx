import { useState } from "react";
import type { EventDetails, Incident } from "../api/types";
import { incidentKindLabel, isCrowding, zoneForIncident } from "../incidentDisplay";
import { useMarkSeen } from "../hooks/useMarkSeen";
import { useCropUrl, useSnapshotUrl } from "../hooks/useSnapshotUrl";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";

interface Props {
  token: string;
  incident: Incident;
  event: EventDetails | null;
}

export default function IncidentDetail({ token, incident, event }: Props) {
  useMarkSeen(token, incident);
  const snapshot = useSnapshotUrl(token, incident.id, incident.has_snapshot);
  const crop = useCropUrl(token, incident.id, incident.has_crop);
  const zone = zoneForIncident(event?.zones, incident);
  const kind = incidentKindLabel(incident, zone);
  const crowding = isCrowding(incident);
  const [cropOpen, setCropOpen] = useState(false);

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
      {incident.has_crop && (
        <Button type="button" variant="outline" className="mt-2 w-full" onClick={() => setCropOpen(true)}>
          See closeup
        </Button>
      )}
      {incident.has_crop && (
        <Dialog open={cropOpen} onOpenChange={setCropOpen}>
          <DialogContent>
            <DialogTitle>Close-up</DialogTitle>
            {crop.url ? (
              <img
                src={crop.url}
                alt="Close-up of the person"
                className="mx-auto block min-h-[200px] min-w-[200px] max-w-full"
              />
            ) : (
              <p className="hint">{crop.failed ? "Close-up unavailable." : "Loading close-up…"}</p>
            )}
          </DialogContent>
        </Dialog>
      )}
      <p className="detail-meta">
        {Math.round(incident.confidence * 100) / 100} ·{" "}
        {new Date(incident.first_captured_at).toLocaleTimeString()}
      </p>
    </section>
  );
}
