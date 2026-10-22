import type { EventDetails } from "../api/types";

export type EventMap = { mode: "placeholder" } | { mode: "image"; url: string };

/**
 * Placeholder until the event map is stored on S3 and the API can serve it.
 * When that lands, return `{ mode: "image", url }` here for a non-null `event.map_image_ref`;
 * EventMapPlaceholder already renders the image branch and keeps the pin overlay.
 */
export function useEventMapUrl(_event: EventDetails | null): EventMap {
  return { mode: "placeholder" };
}
