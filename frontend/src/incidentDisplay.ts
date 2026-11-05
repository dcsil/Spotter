import type { EventDetails, Incident, Zone } from "./api/types";

export function zoneForIncident(zones: Zone[] | undefined, incident: Incident): Zone | null {
  return zones?.find((z) => z.id === incident.zone_id) ?? null;
}

/** Short label for feed and detail (C19). */
export function incidentKindLabel(incident: Incident, zone: Zone | null): string {
  if (incident.type === "crowding") {
    const count = incident.people_count ?? "—";
    const cap = zone?.capacity ?? "—";
    return `${count} people / capacity ${cap}`;
  }
  if (incident.type === "zone_breach") return "Zone breach";
  return incident.type;
}

export function isCrowding(incident: Incident): boolean {
  return incident.type === "crowding";
}

export function eventZones(event: EventDetails | null): Zone[] {
  return event?.zones ?? [];
}
