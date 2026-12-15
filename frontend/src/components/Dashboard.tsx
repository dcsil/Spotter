import { useEffect, useRef, useState } from "react";
import { getEvent } from "../api/client";
import type { EventDetails } from "../api/types";
import { useAuth } from "../auth/AuthProvider";
import { useDronePoll } from "../hooks/useDronePoll";
import { useIncidentPoll } from "../hooks/useIncidentPoll";
import DecisionControls from "./DecisionControls";
import EventMapPanel from "./EventMapPanel";
import IncidentDetail from "./IncidentDetail";
import IncidentList from "./IncidentList";
import LiveFeed, { type FeedStatus } from "./LiveFeed";
import ZonesPanel from "./ZonesPanel";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { ChevronsLeftIcon, ChevronsRightIcon } from "lucide-react";
import { cn } from "@/lib/utils";

const eventId = import.meta.env.VITE_EVENT_ID ?? "evt_demo1";

const pillLabels: Record<FeedStatus, string> = {
  playing: "Live",
  connecting: "Connecting",
  waiting: "No live video",
  stalled: "Stalled",
  lost: "Reconnecting",
  none: "No drone",
  unsupported: "No live video",
  unavailable: "No live video",
};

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
  const [feedStatus, setFeedStatus] = useState<FeedStatus>("connecting");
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
          <span className="live-pill" data-live={feedStatus === "playing"} aria-live="polite">
            {pillLabels[feedStatus]}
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
        <LiveFeed
          videoRef={videoRef}
          streamPath={event ? (event.video_sessions[0]?.stream_path ?? null) : undefined}
          failed={!event && !!eventError}
          zones={event?.zones ?? []}
          drone={drones.find((d) => d.id === event?.video_sessions[0]?.drone_id)}
          onStatusChange={setFeedStatus}
        />
        {zonesOpen && event && (
          <ZonesPanel
            token={token}
            event={event}
            drones={drones}
            onChanged={reloadEvent}
            onClose={() => setZonesOpen(false)}
          />
        )}
        <aside
          className={cn(
            "alert-rail dark absolute top-4 right-4 z-[2] flex flex-col gap-4 rounded-2xl border border-border bg-background/95 p-5 text-foreground shadow-xl backdrop-blur",
            alertsOpen ? "bottom-4 w-[clamp(22rem,26%,28rem)]" : "min-w-52",
          )}
        >
          <div className="flex items-center justify-between gap-2">
            <h2 id="alerts-heading" className="m-0 text-xl font-semibold">
              Alerts
              {!alertsOpen && incidents.length > 0 ? ` (${incidents.length})` : ""}
            </h2>
            <div className="flex items-center gap-2">
              {alertsOpen && <span className="text-sm text-muted-foreground">newest first</span>}
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-expanded={alertsOpen}
                aria-controls="alerts-panel"
                aria-label={alertsOpen ? "Hide alerts" : "Show alerts"}
                onClick={() => setAlertsOpen((open) => !open)}
              >
                {alertsOpen ? <ChevronsRightIcon /> : <ChevronsLeftIcon />}
              </Button>
            </div>
          </div>
          {alertsOpen && (
            <div id="alerts-panel" role="region" aria-labelledby="alerts-heading" className="flex min-h-0 flex-1 flex-col">
              {selected ? (
                // Not keyed by the alert, so the map keeps its zoom when another pin is picked.
                <ScrollArea className="min-h-0 flex-1">
                  <div className="alert-detail pr-2.5">
                    <Button type="button" variant="outline" size="sm" className="self-start" onClick={() => setSelectedId(null)}>
                      All alerts
                    </Button>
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
                </ScrollArea>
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
        </aside>
      </div>
    </main>
  );
}
