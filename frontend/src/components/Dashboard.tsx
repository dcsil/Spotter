import { useEffect, useRef, useState } from "react";
import { getEvent } from "../api/client";
import type { EventDetails } from "../api/types";
import { useAuth } from "../auth/AuthProvider";
import { useDronePoll } from "../hooks/useDronePoll";
import { useIncidentPoll } from "../hooks/useIncidentPoll";
import DecisionControls from "./DecisionControls";
import EventMapPanel from "./EventMapPanel";
import FleetPanel from "./FleetPanel";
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
  const [hasNewAlert, setHasNewAlert] = useState(false);
  const [controlsOpen, setControlsOpen] = useState(false);
  const [controlsTab, setControlsTab] = useState<"zones" | "fleet">("zones");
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
      if (ids.length > 0) setHasNewAlert(true);
      return;
    }
    const arrived = ids.some((id) => !seen.has(id));
    seenAlertIds.current = new Set(ids);
    // Never force the panel open; pulse the closed rail so it draws the eye instead.
    if (arrived) setHasNewAlert(true);
  }, [incidents]);

  useEffect(() => {
    // Clear once the newest alert is actually visible: rail open on the list,
    // not while the supervisor is inside a decision on another alert.
    if (alertsOpen && !selected) setHasNewAlert(false);
  }, [alertsOpen, selected, incidents]);

  return (
    <main className="dash">
      <header className="dash-header">
        <h1>Supervisor dashboard</h1>
        <div className="user">
          <span className="live-pill" data-live={feedStatus === "playing"} aria-live="polite">
            {pillLabels[feedStatus]}
          </span>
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
        {!controlsOpen && (
          <aside className="dark absolute top-4 left-4 z-[2] rounded-2xl border border-border bg-background/95 text-foreground shadow-xl backdrop-blur">
            <button
              type="button"
              className="flex cursor-pointer items-center justify-between gap-3 rounded-2xl px-3 py-2"
              aria-expanded={false}
              aria-label="Show controls"
              disabled={!event}
              onClick={() => setControlsOpen(true)}
            >
              <span className="text-base font-semibold">Controls</span>
              <ChevronsRightIcon className="size-4" />
            </button>
          </aside>
        )}
        {controlsOpen && event && controlsTab === "zones" && (
          <ZonesPanel
            token={token}
            event={event}
            drones={drones}
            onChanged={reloadEvent}
            onSwitch={() => setControlsTab("fleet")}
            onClose={() => setControlsOpen(false)}
          />
        )}
        {controlsOpen && event && controlsTab === "fleet" && (
          <FleetPanel
            token={token}
            event={event}
            drones={drones}
            onSwitch={() => setControlsTab("zones")}
            onClose={() => setControlsOpen(false)}
          />
        )}
        <aside
          className={cn(
            "alert-rail dark absolute top-4 right-4 z-[2] rounded-2xl border bg-background/95 text-foreground shadow-xl backdrop-blur",
            alertsOpen ? "flex flex-col gap-4 border-border p-5 bottom-4 w-[clamp(22rem,26%,28rem)]" : "border-border",
            hasNewAlert && !alertsOpen && "alert-pulse",
          )}
        >
          {alertsOpen ? (
            <>
              <div className="flex items-center justify-between gap-2">
                <h2 id="alerts-heading" className="m-0 text-xl font-semibold">
                  Alerts
                </h2>
                <div className="flex items-center gap-2">
                  {hasNewAlert ? (
                    <span className="alert-pulse-text text-sm font-semibold">new alert</span>
                  ) : (
                    <span className="text-sm text-muted-foreground">newest first</span>
                  )}
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    aria-expanded={true}
                    aria-controls="alerts-panel"
                    aria-label="Hide alerts"
                    onClick={() => setAlertsOpen(false)}
                  >
                    <ChevronsRightIcon />
                  </Button>
                </div>
              </div>
              <div id="alerts-panel" role="region" aria-labelledby="alerts-heading" className="flex min-h-0 flex-1 flex-col gap-3">
                {selected ? (
                  <>
                    {/* Not keyed by the alert, so the map keeps its zoom when another pin is picked. */}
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
                      </div>
                    </ScrollArea>
                    <DecisionControls key={`decide-${selected.id}`} token={token} incidentId={selected.id} onDone={refresh} />
                  </>
                ) : (
                  <IncidentList
                    incidents={incidents}
                    zones={event?.zones ?? []}
                    selectedId={null}
                    onSelect={setSelectedId}
                  />
                )}
              </div>
            </>
          ) : (
            <button
              type="button"
              className="flex cursor-pointer items-center justify-between gap-3 rounded-2xl px-3 py-2"
              aria-expanded={false}
              aria-controls="alerts-panel"
              aria-label="Show alerts"
              onClick={() => setAlertsOpen(true)}
            >
              <span className={cn("text-base font-semibold", hasNewAlert && "alert-pulse-text")}>
                Alerts{incidents.length > 0 ? ` (${incidents.length})` : ""}
              </span>
              <ChevronsLeftIcon className="size-4" />
            </button>
          )}
        </aside>
      </div>
    </main>
  );
}
