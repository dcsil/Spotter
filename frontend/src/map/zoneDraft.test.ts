import { describe, expect, it } from "vitest";
import type { Station, Zone } from "../api/types";
import { addCorner, centreFor, centroidOf, distanceM, draftOf, inputOf, MAX_CORNERS, moveCorner, nearestStation, newDraft, problemWith, removeCorner } from "./zoneDraft";

const zone = (over: Partial<Zone> = {}): Zone => ({
  id: "zone_1",
  name: "Stage",
  type: "restricted",
  video_session_id: "s1",
  polygon: null,
  geo_polygon: [
    { latitude: 43.0, longitude: -79.0 },
    { latitude: 43.0, longitude: -78.9 },
    { latitude: 43.1, longitude: -78.9 },
  ],
  pin_x: null,
  pin_y: null,
  capacity: null,
  revision: 1,
  ...over,
});

const named = (corners: [number, number][]) => ({ ...newDraft(), name: "Stage", corners });
const triangle: [number, number][] = [
  [1, 1],
  [1, 2],
  [2, 2],
];

describe("corners", () => {
  it("adds, moves and removes corners without touching the draft it was given", () => {
    const empty = newDraft();
    const one = addCorner(empty, [1, 2]);
    expect(empty.corners).toEqual([]);
    expect(moveCorner(addCorner(one, [3, 4]), 0, [9, 9]).corners).toEqual([
      [9, 9],
      [3, 4],
    ]);
    expect(removeCorner(addCorner(one, [3, 4]), 0).corners).toEqual([[3, 4]]);
  });

  it("stops adding at the limit the API allows", () => {
    let draft = newDraft();
    for (let i = 0; i < MAX_CORNERS + 5; i++) draft = addCorner(draft, [i / 1000, 0]);
    expect(draft.corners).toHaveLength(MAX_CORNERS);
  });
});

describe("problemWith", () => {
  it("needs a name and three corners", () => {
    expect(problemWith(newDraft())).toMatch(/name/);
    expect(problemWith(named(triangle.slice(0, 2)))).toMatch(/at least 3/);
    expect(problemWith(named(triangle))).toBeNull();
  });

  it("accepts an empty or whole-number capacity only", () => {
    const base = named(triangle);
    expect(problemWith({ ...base, capacity: "" })).toBeNull();
    expect(problemWith({ ...base, capacity: "40" })).toBeNull();
    expect(problemWith({ ...base, capacity: "2.5" })).toMatch(/whole number/);
    expect(problemWith({ ...base, capacity: "-1" })).toMatch(/whole number/);
    expect(problemWith({ ...base, capacity: "many" })).toMatch(/whole number/);
  });
});

describe("inputOf / draftOf", () => {
  it("sends corners as latitude/longitude objects and an empty capacity as null", () => {
    const body = inputOf({ ...named(triangle), name: "  Stage ", capacity: "" });
    expect(body).toEqual({
      name: "Stage",
      type: "restricted",
      capacity: null,
      geo_polygon: [
        { latitude: 1, longitude: 1 },
        { latitude: 1, longitude: 2 },
        { latitude: 2, longitude: 2 },
      ],
    });
    expect(inputOf({ ...named(triangle), capacity: "40" }).capacity).toBe(40);
  });

  it("round-trips a saved zone", () => {
    const z = zone({ capacity: 25 });
    const draft = draftOf(z);
    expect(draft.zoneId).toBe("zone_1");
    expect(draft.capacity).toBe("25");
    expect(inputOf(draft).geo_polygon).toEqual(z.geo_polygon);
  });
});

const around = (lat: number, lon: number): Zone["geo_polygon"] => [
  { latitude: lat + 0.0001, longitude: lon - 0.0001 },
  { latitude: lat + 0.0001, longitude: lon + 0.0001 },
  { latitude: lat - 0.0001, longitude: lon },
];
const stations: Station[] = [
  { id: "far", name: "Far lot", latitude: 43.6086, longitude: -79.6935 },
  { id: "store", name: "Store side", latitude: 43.6078, longitude: -79.6930 },
];

describe("distanceM", () => {
  it("is about 111 km per degree of latitude and shorter east-west", () => {
    expect(distanceM([43, -79], [44, -79])).toBeCloseTo(111_195, -2);
    expect(distanceM([43, -79], [43, -78])).toBeLessThan(distanceM([43, -79], [44, -79]));
    expect(distanceM([43, -79], [43, -79])).toBe(0);
  });
});

describe("nearestStation", () => {
  it("names the lot a zone is in", () => {
    expect(nearestStation(zone({ geo_polygon: around(43.60785, -79.69302) }), stations)?.name).toBe("Store side");
    expect(nearestStation(zone({ geo_polygon: around(43.6085, -79.6934) }), stations)?.name).toBe("Far lot");
  });

  it("has none for a frame-only zone or no stations", () => {
    expect(nearestStation(zone({ geo_polygon: null, polygon: [[0, 0]] }), stations)).toBeNull();
    expect(nearestStation(zone(), [])).toBeNull();
  });
});

describe("centroidOf", () => {
  it("averages the ground corners", () => {
    const c = centroidOf(zone({ geo_polygon: around(43.6, -79.7) }))!;
    expect(c[0]).toBeCloseTo(43.6 + 0.0001 / 3, 6);
    expect(c[1]).toBeCloseTo(-79.7, 6);
    expect(centroidOf(zone({ geo_polygon: null }))).toBeNull();
  });
});

describe("centreFor", () => {
  it("opens on the station nearest the first ground zone, not between lots", () => {
    const here = zone({ geo_polygon: around(43.60785, -79.69302) });
    const farAway = zone({ id: "zone_2", geo_polygon: around(43.6086, -79.6935) });
    expect(centreFor([here, farAway], stations)).toEqual([43.6078, -79.693]);
  });

  it("falls back to the zone with no stations, then the first station, then nothing", () => {
    const z = zone({ geo_polygon: around(43.6, -79.7) });
    expect(centreFor([z], [])).toEqual(centroidOf(z));
    expect(centreFor([zone({ geo_polygon: null, polygon: [[0, 0]] })], stations)).toEqual([43.6086, -79.6935]);
    expect(centreFor([], [])).toBeNull();
  });
});
