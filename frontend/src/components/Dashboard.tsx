import { Fragment, useEffect, useState } from "react";
import { getEvent } from "../api/client";
import type { EventDetails } from "../api/types";
import { useAuth } from "../auth/AuthProvider";
import { demo2Event, demo2Incidents, useDemo2Mocks } from "../fixtures/demo2";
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
  const [liveEvent, setEvent] = useState<EventDetails | null>(null);
  // Temporary until C18: fixtures supply map_point and per-session maps.
  const incidents = useDemo2Mocks ? demo2Incidents : poll.incidents;
  const error = useDemo2Mocks ? null : poll.error;
  const event = useDemo2Mocks ? demo2Event : liveEvent;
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

  // Fall back to the newest alert when nothing is selected or the selection was decided.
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

      {error && <p className="error">Alert feed unavailable ({error}). Retrying…</p>}
      {eventError && !useDemo2Mocks && <p className="error">Event details unavailable ({eventError}).</p>}

      <div className="layout">
        <section className="panel" aria-label="Alert feed">
          <h2>New alerts ({incidents.length})</h2>
          <IncidentList
            incidents={incidents}
            selectedId={selected?.id ?? null}
            onSelect={setSelectedId}
          />
        </section>

        <div className="column">
          {selected ? (
            // One key on the wrapper: sibling keys must be unique, or React keeps stale panels.
            <Fragment key={selected.id}>
              <IncidentDetail token={token} incident={selected} />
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
