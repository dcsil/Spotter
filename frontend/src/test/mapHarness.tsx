import L from "leaflet";
import { type ComponentProps, useCallback } from "react";
import type { MapContainer as RealMapContainer } from "react-leaflet";

/** Every Leaflet map created since the last `resetMaps()`, so tests can drive the real map instance. */
export const maps: L.Map[] = [];

export const resetMaps = () => {
  maps.length = 0;
};

export const lastMap = (): L.Map => {
  const map = maps[maps.length - 1];
  if (!map) throw new Error("No map was created");
  return map;
};

/**
 * jsdom has no layout, so Leaflet sees a 0x0 container and cannot convert pixels to coordinates. Give every element
 * a fixed size; Leaflet reads clientWidth/clientHeight.
 */
export function stubLayout(width = 800, height = 600) {
  // Radix's ScrollArea observes its viewport; jsdom has no ResizeObserver.
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  Object.defineProperty(HTMLElement.prototype, "clientWidth", { configurable: true, get: () => width });
  Object.defineProperty(HTMLElement.prototype, "clientHeight", { configurable: true, get: () => height });
}

/** Wraps the real MapContainer so the map instance is recorded. Use inside a vi.mock("react-leaflet") factory. */
export function recordingMapContainer(Real: typeof RealMapContainer) {
  return function RecordingMapContainer(props: ComponentProps<typeof RealMapContainer>) {
    const ref = useCallback((map: L.Map | null) => {
      if (map && !maps.includes(map)) maps.push(map);
    }, []);
    return <Real {...props} ref={ref} />;
  };
}

/** The draggable corner markers of the draft, in index order (the order they were added to the map). */
export function cornerMarkers(map: L.Map): L.Marker[] {
  const found: L.Marker[] = [];
  map.eachLayer((l) => {
    if (l instanceof L.Marker && l.options.draggable) found.push(l);
  });
  return found;
}

/** Corner marker DOM elements. */
export const cornerIcons = (container: HTMLElement) => Array.from(container.querySelectorAll<HTMLElement>(".zone-corner"));
