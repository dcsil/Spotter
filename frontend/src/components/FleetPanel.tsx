import { useEffect, useState } from "react";
import { createTask, listStations } from "../api/client";
import type { Drone, EventDetails, Station } from "../api/types";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Item, ItemContent, ItemDescription, ItemTitle } from "@/components/ui/item";
import { ScrollArea } from "@/components/ui/scroll-area";

interface Props {
  token: string;
  event: EventDetails;
  drones: Drone[];
  /** Switch over to the zones panel. */
  onSwitch?: () => void;
  onClose: () => void;
}

const TASK_LABELS: Record<string, string> = {
  pending: "queued",
  accepted: "flying",
  enroute: "flying",
  arrived: "holding at",
};

/** Select value for flying back to the drone's reported home point and landing there. */
const HOME_VALUE = "__home__";
/** Lowest pose altitude the API accepts: touchdown. */
const LANDING_ALTITUDE_M = 2;

/** Send a drone to a watch station. The adapter picks the task up and flies there. */
export default function FleetPanel({ token, event, drones, onSwitch, onClose }: Props) {
  const [stations, setStations] = useState<Station[]>([]);
  const [droneId, setDroneId] = useState("");
  const [stationId, setStationId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    listStations(token, event.id)
      .then((s) => !cancelled && setStations(s))
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Stations unavailable");
      });
    return () => {
      cancelled = true;
    };
  }, [token, event.id]);

  useEffect(() => {
    if (!droneId && drones.length > 0) setDroneId(drones[0].id);
  }, [drones, droneId]);

  const drone = drones.find((d) => d.id === droneId) ?? null;
  const stationName = (id: string | null) => stations.find((s) => s.id === id)?.name ?? null;
  const taskOpen = drone?.task && drone.task.status !== "done" && drone.task.status !== "cancelled" && drone.task.status !== "failed";
  const homeKnown = drone?.telemetry?.home_latitude != null && drone?.telemetry?.home_longitude != null;

  async function fly() {
    if (!drone || !stationId || busy) return;
    setBusy(true);
    setError(null);
    setSent(null);
    try {
      if (stationId === HOME_VALUE) {
        const t = drone.telemetry!;
        await createTask(token, drone.id, {
          pose: {
            latitude: t.home_latitude!,
            longitude: t.home_longitude!,
            altitude_m: LANDING_ALTITUDE_M,
            heading_deg: 0,
            gimbal_pitch_deg: -90,
          },
        });
        setSent(`Sent ${drone.name} home to land.`);
      } else {
        await createTask(token, drone.id, { station_id: stationId });
        setSent(`Sent ${drone.name} to ${stationName(stationId) ?? "the station"} — the drone turns there next telemetry tick.`);
      }
      setStationId("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      className="zones-panel dark flex flex-col gap-3 rounded-2xl border border-border bg-background/95 p-5 text-foreground shadow-xl backdrop-blur"
      aria-label="Fleet"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1" role="group" aria-label="Panel">
          <Button type="button" variant="ghost" size="sm" aria-pressed={false} disabled={!onSwitch} onClick={onSwitch}>
            Zones
          </Button>
          <Button type="button" variant="secondary" size="sm" aria-pressed={true}>
            Fleet
          </Button>
        </div>
        <Button type="button" variant="outline" size="sm" onClick={onClose}>
          Close
        </Button>
      </div>
      {error && <p className="error m-0 text-sm">{error}</p>}
      {sent && <p className="m-0 text-sm text-muted-foreground">{sent}</p>}
      <ScrollArea className="min-h-0 flex-1">
        <div className="flex flex-col gap-3 pr-3">
          <form
            className="grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-3 [&_[data-slot=native-select-wrapper]]:w-full"
            onSubmit={(e) => {
              e.preventDefault();
              void fly();
            }}
          >
            <Label htmlFor="fleet-drone" className="text-muted-foreground">
              Drone
            </Label>
            <NativeSelect id="fleet-drone" className="w-full" value={droneId} onChange={(e) => setDroneId(e.target.value)}>
              {drones.length === 0 && <NativeSelectOption value="">No drones registered</NativeSelectOption>}
              {drones.map((d) => (
                <NativeSelectOption key={d.id} value={d.id}>
                  {d.name}
                  {d.online ? "" : " (offline)"}
                </NativeSelectOption>
              ))}
            </NativeSelect>
            <Label htmlFor="fleet-station" className="text-muted-foreground">
              Fly to
            </Label>
            <NativeSelect
              id="fleet-station"
              className="w-full"
              value={stationId}
              onChange={(e) => setStationId(e.target.value)}
            >
              <NativeSelectOption value="" disabled>
                Pick a watch station
              </NativeSelectOption>
              {stations.map((s) => (
                <NativeSelectOption key={s.id} value={s.id}>
                  {s.name}
                </NativeSelectOption>
              ))}
              <NativeSelectOption value={HOME_VALUE} disabled={!homeKnown}>
                Land at home
              </NativeSelectOption>
            </NativeSelect>
            <span />
            <Button type="submit" className="self-start" disabled={busy || !drone || !drone.online || !stationId}>
              Fly there
            </Button>
          </form>
          {drone && (
            <Item asChild variant="outline" size="sm" className="bg-card">
              <div>
                <ItemContent className="gap-0.5">
                  <ItemTitle className="font-semibold">
                    {drone.name} · {drone.online ? "online" : "offline"}
                  </ItemTitle>
                  <ItemDescription>
                    {taskOpen
                      ? `Task: ${TASK_LABELS[drone!.task!.status] ?? drone!.task!.status}${stationName(drone!.task!.station_id) ? ` ${stationName(drone!.task!.station_id)}` : ""}`
                      : "No open task"}
                    {drone.telemetry?.battery_percent != null ? ` · battery ${Math.round(drone.telemetry.battery_percent)}%` : ""}
                  </ItemDescription>
                </ItemContent>
              </div>
            </Item>
          )}
        </div>
      </ScrollArea>
    </section>
  );
}
