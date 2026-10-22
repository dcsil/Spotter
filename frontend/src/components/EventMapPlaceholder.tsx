import type { EventDetails, Zone } from "../api/types";
import { useEventMapUrl } from "../hooks/useEventMapUrl";

interface Props {
  event: EventDetails | null;
  zone: Zone | null;
}

export default function EventMapPlaceholder({ event, zone }: Props) {
  const map = useEventMapUrl(event);

  return (
    <section className="panel" aria-label="Event map">
      <div className="map">
        {map.mode === "image" ? (
          <img src={map.url} alt="Event map" />
        ) : (
          <span className="map-label">Event map (coming soon)</span>
        )}
        {zone && (
          <span
            className="pin"
            title={zone.name}
            style={{ left: `${zone.pin_x * 100}%`, top: `${zone.pin_y * 100}%` }}
          />
        )}
      </div>
    </section>
  );
}
