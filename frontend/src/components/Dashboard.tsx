import { Fragment, useEffect, useState } from "react";
import { getEvent } from "../api/client";
import type { EventDetails } from "../api/types";
import { useAuth } from "../auth/AuthProvider";
import { useIncidentPoll } from "../hooks/useIncidentPoll";
import DecisionControls from "./DecisionControls";
import EventMapPanel from "./EventMapPanel";
import IncidentDetail from "./IncidentDetail";
import IncidentList from "./IncidentList";

const eventId = import.meta.env.VITE_EVENT_ID ?? "evt_demo1";

export default function Dashboard({ token }: { token: string }) {
  const { supervisor, logout } = useAuth();
  const poll = useIncidentPoll(token, eventId);
  const { refresh } = poll;
  const [event, setEvent] = useState<EventDetails | null>(null);
  const [eventError, setEventError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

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

  const incidents = poll.incidents;
  const selected = incidents.find((i) => i.id === selectedId) ?? incidents[0] ?? null;
  return (
    <main className="app wide">
      <header className="topbar">
        <div>
          <h1>Spotter</h1>
          <p className="tagline">{event?.name ?? "Supervisor dashboard"}</p>
        </div>
        <div className="user">
          <span>{supervisor?.name}</span>
          <button type="button" onClick={logout}>
            Sign out
          </button>
        </div>
      </header>

      {poll.error && <p className="error">Alert feed unavailable ({poll.error}). Retrying…</p>}
      {eventError && <p className="error">Event details unavailable ({eventError}).</p>}

      <div className="layout">
        <section className="panel" aria-label="Alert feed">
          <h2>New alerts ({incidents.length})</h2>
          <IncidentList
            incidents={incidents}
            zones={event?.zones ?? []}
            selectedId={selected?.id ?? null}
            onSelect={setSelectedId}
          />
        </section>

        <div className="column">
          {selected ? (
            <Fragment key={selected.id}>
              <IncidentDetail token={token} incident={selected} event={event} />
              <DecisionControls token={token} incidentId={selected.id} onDone={refresh} />
            </Fragment>
          ) : (
            <section className="panel">
              <p className="hint">Waiting for alerts…</p>
            </section>
          )}
          <EventMapPanel
            token={token}
            event={event}
            incidents={incidents}
            selectedId={selected?.id ?? null}
            onSelect={setSelectedId}
          />
        </div>
      </div>
    </main>
  );
}
