import { useEffect, useState } from "react";
import { createZone, deleteZone, listStations, updateZone } from "../api/client";
import type { Drone, EventDetails, Station } from "../api/types";
import { type LatLon, poseOf } from "../map/camera";
import {
  centreFor,
  draftOf,
  nearestStation,
  inputOf,
  newDraft,
  problemWith,
  ZONE_TYPES,
  type ZoneDraft,
} from "../map/zoneDraft";
import SatelliteMap from "./SatelliteMap";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Item, ItemActions, ItemContent, ItemDescription, ItemTitle } from "@/components/ui/item";
import { ScrollArea } from "@/components/ui/scroll-area";

interface Props {
  token: string;
  event: EventDetails;
  drones: Drone[];
  /** Called after a zone is saved or removed, to reload the event's zones. */
  onChanged: () => Promise<void>;
  /** Switch over to the fleet panel. */
  onSwitch?: () => void;
  onClose: () => void;
}

/** Draw, edit and remove the zones the drone watches, on the satellite map. The worker picks changes up on its own. */
export default function ZonesPanel({ token, event, drones, onChanged, onSwitch, onClose }: Props) {
  const [stations, setStations] = useState<Station[]>([]);
  const [draft, setDraft] = useState<ZoneDraft | null>(null);
  const [sessionId, setSessionId] = useState(event.video_sessions[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [flyTo, setFlyTo] = useState<{ at: LatLon; n: number } | null>(null);

  useEffect(() => {
    let cancelled = false;
    listStations(token, event.id)
      .then((s) => !cancelled && setStations(s))
      .catch(() => {
        // The map can still open on a zone or the drone.
      });
    return () => {
      cancelled = true;
    };
  }, [token, event.id]);

  const sessionDrones = new Set(event.video_sessions.map((v) => v.drone_id));
  const flying = drones.filter((d) => sessionDrones.has(d.id) && d.online && poseOf(d.telemetry));
  const zones = event.zones.filter((z) => z.geo_polygon || z.polygon);
  const centre = centreFor(event.zones, stations);
  const problem = draft ? problemWith(draft) : null;
  // Where the view can jump to: each flying drone, then each watch station.
  const places: { key: string; label: string; at: LatLon }[] = [
    ...flying.map((d) => {
      const pose = poseOf(d.telemetry)!;
      return { key: `drone:${d.id}`, label: `${d.name} (live)`, at: [pose.latitude, pose.longitude] as LatLon };
    }),
    ...stations.map((s) => ({ key: `station:${s.id}`, label: s.name, at: [s.latitude, s.longitude] as LatLon })),
  ];

  function goTo(key: string) {
    const place = places.find((p) => p.key === key);
    if (place) setFlyTo((prev) => ({ at: place.at, n: (prev?.n ?? 0) + 1 }));
  }

  function nearLabel(z: EventDetails["zones"][number]) {
    const near = nearestStation(z, stations);
    return near ? ` · near ${near.name}` : "";
  }

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      await onChanged();
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request failed");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    if (!draft || problem) return;
    const body = inputOf(draft);
    const saved = await run(() =>
      draft.zoneId ? updateZone(token, event.id, draft.zoneId, body) : createZone(token, event.id, sessionId, body),
    );
    if (saved) setDraft(null);
  }

  async function remove(zoneId: string, name: string) {
    if (!window.confirm(`Remove zone "${name}"? Alerts already raised in it stay.`)) return;
    if (await run(() => deleteZone(token, event.id, zoneId))) setDraft((d) => (d?.zoneId === zoneId ? null : d));
  }

  return (
    <section
      className="zones-panel dark flex flex-col gap-3 rounded-2xl border border-border bg-background/95 p-5 text-foreground shadow-xl backdrop-blur"
      aria-label="Zones"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1" role="group" aria-label="Panel">
          <Button type="button" variant="secondary" size="sm" aria-pressed={true}>
            Zones
          </Button>
          <Button type="button" variant="ghost" size="sm" aria-pressed={false} disabled={!onSwitch} onClick={onSwitch}>
            Fleet
          </Button>
        </div>
        <Button type="button" variant="outline" size="sm" onClick={onClose}>
          Close
        </Button>
      </div>
      {error && <p className="error m-0 text-sm">{error}</p>}
      <ScrollArea className="min-h-0 flex-1">
        <div className="flex flex-col gap-3 pr-3">
          {places.length > 0 && (
            <Label className="go-to flex items-center gap-2 text-muted-foreground">
              Go to
              <NativeSelect value="" onChange={(e) => goTo(e.target.value)} className="min-w-56">
                <NativeSelectOption value="" disabled>
                  Pick a station or the drone
                </NativeSelectOption>
                {places.map((p) => (
                  <NativeSelectOption key={p.key} value={p.key}>
                    {p.label}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </Label>
          )}
          <SatelliteMap
            drones={flying}
            incidents={[]}
            selectedId={null}
            onSelect={() => {}}
            zones={zones}
            draft={draft}
            onDraftChange={setDraft}
            centre={centre}
            flyTo={flyTo}
          />
          {!draft && (
            <>
              <ul className="m-0 flex list-none flex-col gap-2 p-0">
                {event.zones.map((z) => (
                  <li key={z.id}>
                    <Item asChild variant="outline" size="sm" className="bg-card">
                      <div>
                        <ItemContent className="gap-0.5">
                          <ItemTitle className="font-semibold">{z.name}</ItemTitle>
                          <ItemDescription>
                            <span className="sr-only"> · </span>
                            {z.capacity == null ? z.type : `crowd, up to ${z.capacity}`}
                            {z.geo_polygon ? nearLabel(z) : " · frame outline only"}
                          </ItemDescription>
                        </ItemContent>
                        <ItemActions>
                          {z.geo_polygon && (
                            <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => setDraft(draftOf(z))}>
                              Edit
                            </Button>
                          )}
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={busy}
                            onClick={() => remove(z.id, z.name)}
                          >
                            Remove
                          </Button>
                        </ItemActions>
                      </div>
                    </Item>
                  </li>
                ))}
              </ul>
              <Button
                type="button"
                className="self-start"
                onClick={() => setDraft(newDraft())}
                disabled={event.video_sessions.length === 0}
              >
                Draw a new zone
              </Button>
            </>
          )}
          {draft && (
            <form
              className="flex flex-col gap-3"
              onSubmit={(e) => {
                e.preventDefault();
                void save();
              }}
            >
              <div className="grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-3 [&_[data-slot=native-select-wrapper]]:w-full">
                <Label htmlFor="zone-name" className="text-muted-foreground">
                  Name
                </Label>
                <Input id="zone-name" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
                <Label htmlFor="zone-type" className="text-muted-foreground">
                  Type
                </Label>
                <NativeSelect
                  id="zone-type"
                  className="w-full"
                  value={draft.type}
                  onChange={(e) => setDraft({ ...draft, type: e.target.value as ZoneDraft["type"] })}
                >
                  {ZONE_TYPES.map((t) => (
                    <NativeSelectOption key={t} value={t}>
                      {t}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
                <Label htmlFor="zone-capacity" className="text-muted-foreground">
                  Capacity
                </Label>
                <Input
                  id="zone-capacity"
                  inputMode="numeric"
                  placeholder="empty: alert on anyone entering"
                  value={draft.capacity}
                  onChange={(e) => setDraft({ ...draft, capacity: e.target.value })}
                />
                {!draft.zoneId && event.video_sessions.length > 1 && (
                  <>
                    <Label htmlFor="zone-session" className="text-muted-foreground">
                      Watched by
                    </Label>
                    <NativeSelect
                      id="zone-session"
                      className="w-full"
                      value={sessionId}
                      onChange={(e) => setSessionId(e.target.value)}
                    >
                      {event.video_sessions.map((v) => (
                        <NativeSelectOption key={v.id} value={v.id}>
                          {v.drone_name}
                        </NativeSelectOption>
                      ))}
                    </NativeSelect>
                  </>
                )}
              </div>
              <p className={problem ? "m-0 text-sm text-destructive" : "m-0 text-sm text-muted-foreground"}>
                {problem ?? "Drag a corner to move it, click one to remove it. Click the map to add more."}
              </p>
              <div className="flex gap-2">
                <Button type="submit" disabled={busy || problem !== null}>
                  Save zone
                </Button>
                <Button type="button" variant="outline" disabled={busy} onClick={() => setDraft(null)}>
                  Cancel
                </Button>
              </div>
            </form>
          )}
        </div>
      </ScrollArea>
    </section>
  );
}
