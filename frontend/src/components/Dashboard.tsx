import { useEffect, useRef, useState } from "react";
import { getEvent } from "../api/client";
import type { EventDetails } from "../api/types";
import { useAuth } from "../auth/AuthProvider";
import { useDronePoll } from "../hooks/useDronePoll";
import { useIncidentPoll } from "../hooks/useIncidentPoll";
import DecisionControls from "./DecisionControls";
import GlassSurface from "./GlassSurface";
import EventMapPanel from "./EventMapPanel";
import IncidentDetail from "./IncidentDetail";
import IncidentList from "./IncidentList";
import LiveFeed from "./LiveFeed";
import ZonesPanel from "./ZonesPanel";

const eventId = import.meta.env.VITE_EVENT_ID ?? "evt_demo1";

export default function Dashboard({ token }: { token: string }) {
  const { supervisor, logout } = useAuth();
  const poll = useIncidentPoll(token, eventId);
  const { refresh } = poll;
  const drones = useDronePoll(token);
  const [event, setEvent] = useState<EventDetails | null>(null);
  const [eventError, setEventError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [zonesOpen, setZonesOpen] = useState(false);
  const seenAlertIds = useRef<Set<string> | null>(null);
  const videoRef = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    let cancelled = false;
    getEvent(token, eventId)
      .then((e) => {
        if (!cancelled) setEvent(e);
      })
      .catch((err) => {
        if (!cancelled) {
          setEventError(err instanceof Error ? err.message : "Request failed");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const reloadEvent = async () => setEvent(await getEvent(token, eventId));

  const incidents = poll.incidents;
  const selected = incidents.find((i) => i.id === selectedId) ?? null;

  useEffect(() => {
    if (selectedId && !incidents.some((i) => i.id === selectedId)) {
      setSelectedId(null);
    }
  }, [incidents, selectedId]);

  useEffect(() => {
    const ids = incidents.map((incident) => incident.id);
    const seen = seenAlertIds.current;
    if (seen === null) {
      seenAlertIds.current = new Set(ids);
      if (ids.length > 0) setAlertsOpen(true);
      return;
    }
    const arrived = ids.some((id) => !seen.has(id));
    seenAlertIds.current = new Set(ids);
    if (arrived) setAlertsOpen(true);
  }, [incidents]);

  return (
    <main className="dash">
      <header className="dash-header">
        <h1>Supervisor dashboard</h1>
        <div className="user">
          <span className="live-pill" aria-live="polite">
            Live
          </span>
          <button type="button" aria-pressed={zonesOpen} disabled={!event} onClick={() => setZonesOpen((o) => !o)}>
            Zones
          </button>
          <span>{supervisor?.name}</span>
          <button type="button" onClick={logout}>
            Sign out
          </button>
        </div>
      </header>

      {poll.error && <p className="error banner">Alert feed unavailable ({poll.error}). Retrying…</p>}
      {eventError && <p className="error banner">Event details unavailable ({eventError}).</p>}

      <div className="dash-body">
        <LiveFeed videoRef={videoRef} streamPath={event?.video_sessions[0]?.stream_path} />
        {zonesOpen && event && (
          <ZonesPanel
            token={token}
            event={event}
            drones={drones}
            onChanged={reloadEvent}
            onClose={() => setZonesOpen(false)}
          />
        )}
        <GlassSurface
          className={`alert-rail${alertsOpen ? "" : " is-collapsed"}`}
          width={alertsOpen ? "20%" : "auto"}
          height={alertsOpen ? "calc(100% - 2rem)" : "auto"}
          borderRadius={18}
          backgroundOpacity={0.28}
          saturation={1.2}
          blur={16}
          refraction={false}
          mixBlendMode="normal"
        >
          <div className="alert-rail-head">
            <h2 id="alerts-heading">
              Alerts
              {incidents.length > 0 ? ` (${incidents.length})` : ""}
            </h2>
            <button
              type="button"
              className="alert-toggle"
              aria-expanded={alertsOpen}
              aria-controls="alerts-panel"
              onClick={() => setAlertsOpen((open) => !open)}
            >
              {alertsOpen ? "Hide" : "Show"}
            </button>
          </div>
          {alertsOpen && (
            <div id="alerts-panel" role="region" aria-labelledby="alerts-heading">
              {selected ? (
                // Not keyed by the alert, so the map keeps its zoom when another pin is picked.
                <div className="alert-detail">
                  <button type="button" className="back" onClick={() => setSelectedId(null)}>
                    All alerts
                  </button>
                  <IncidentDetail key={`detail-${selected.id}`} token={token} incident={selected} event={event} />
                  <EventMapPanel
                    token={token}
                    event={event}
                    drones={drones}
                    incidents={incidents}
                    selectedId={selected.id}
                    onSelect={setSelectedId}
                  />
                  <DecisionControls key={`decide-${selected.id}`} token={token} incidentId={selected.id} onDone={refresh} />
                </div>
              ) : (
                <IncidentList
                  incidents={incidents}
                  zones={event?.zones ?? []}
                  selectedId={null}
                  onSelect={setSelectedId}
                />
              )}
            </div>
          )}
        </GlassSurface>
      </div>
    </main>
  );
}
