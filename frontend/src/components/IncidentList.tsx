import { useState } from "react";
import type { Incident, Zone } from "../api/types";
import { isCrowding } from "../incidentDisplay";
import { Item, ItemActions, ItemContent, ItemDescription, ItemTitle } from "@/components/ui/item";
import { ScrollArea } from "@/components/ui/scroll-area";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { cn } from "@/lib/utils";

interface Props {
  incidents: Incident[];
  zones: Zone[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

type Filter = "all" | "breach" | "crowding";

const chip =
  "h-9 rounded-lg border-border px-3 text-muted-foreground data-[state=on]:border-primary data-[state=on]:bg-primary/15 data-[state=on]:text-foreground";

/** New alerts, newest first, with All / Breach / Crowding filters. */
export default function IncidentList({ incidents, selectedId, onSelect }: Props) {
  const [filter, setFilter] = useState<Filter>("all");
  // While the pointer is over the list, keep this order. New alerts are prepended; the rest stay put.
  const [heldIds, setHeldIds] = useState<string[] | null>(null);
  const crowdingCount = incidents.filter(isCrowding).length;
  const counts: Record<Filter, number> = {
    all: incidents.length,
    breach: incidents.length - crowdingCount,
    crowding: crowdingCount,
  };
  const byTime = incidents
    .filter((i) => filter === "all" || (filter === "crowding") === isCrowding(i))
    .sort((a, b) => Date.parse(b.first_captured_at) - Date.parse(a.first_captured_at));
  const shown = heldIds
    ? [
        ...byTime.filter((incident) => !heldIds.includes(incident.id)),
        ...heldIds.flatMap((id) => {
          const incident = byTime.find((item) => item.id === id);
          return incident ? [incident] : [];
        }),
      ]
    : byTime;

  if (incidents.length === 0) {
    return <p className="text-sm text-muted-foreground">No new alerts.</p>;
  }
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      <ToggleGroup
        type="single"
        variant="outline"
        spacing={2}
        value={filter}
        onValueChange={(v) => {
          if (!v) return;
          setFilter(v as Filter);
          setHeldIds(null);
        }}
        aria-label="Filter alerts"
        className="flex-wrap"
      >
        <ToggleGroupItem value="all" className={chip}>
          All {counts.all}
        </ToggleGroupItem>
        <ToggleGroupItem value="breach" className={chip}>
          Breach {counts.breach}
        </ToggleGroupItem>
        <ToggleGroupItem value="crowding" className={chip}>
          Crowding {counts.crowding}
        </ToggleGroupItem>
      </ToggleGroup>
      {shown.length === 0 ? (
        <p className="text-sm text-muted-foreground">No {filter} alerts.</p>
      ) : (
        <ScrollArea className="min-h-0 flex-1">
          <ul
            className="m-0 flex list-none flex-col gap-2.5 p-0 pr-2.5"
            onPointerEnter={() => setHeldIds(shown.map((incident) => incident.id))}
            onPointerLeave={() => setHeldIds(null)}
          >
            {shown.map((incident) => {
              const crowding = isCrowding(incident);
              const onMap = Boolean(incident.geo_point || incident.map_point);
              const time = new Date(incident.first_captured_at).toLocaleTimeString();
              return (
                <li key={incident.id} className="pop-in rounded-lg">
                  <Item asChild variant="outline" size="sm" className="flex-nowrap bg-card hover:bg-accent/60">
                    <button
                      type="button"
                      data-selected={incident.id === selectedId}
                      className="w-full cursor-pointer text-left text-foreground data-[selected=true]:border-primary data-[selected=true]:bg-primary/10"
                      onClick={() => onSelect(incident.id)}
                    >
                      <span
                        aria-hidden="true"
                        className={cn("size-3 shrink-0 rounded-full", crowding ? "bg-alert-crowding" : "bg-alert-breach")}
                      />
                      <ItemContent className="gap-0.5">
                        <ItemTitle className="text-base font-semibold">{crowding ? "Crowding" : "Zone breach"}</ItemTitle>
                        <ItemDescription>
                          {incident.zone_name}
                          {crowding && incident.people_count != null ? ` · ${incident.people_count} people` : ""} · {time}
                        </ItemDescription>
                      </ItemContent>
                      <ItemActions className="flex-col items-end gap-0">
                        <span className="text-lg leading-tight font-semibold">{Math.round(incident.confidence * 100)}%</span>
                        <span className="text-sm text-muted-foreground">{onMap ? "on map" : "no map"}</span>
                      </ItemActions>
                    </button>
                  </Item>
                </li>
              );
            })}
          </ul>
        </ScrollArea>
      )}
    </div>
  );
}
