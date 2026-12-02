import { describe, expect, it } from "vitest";
import type { Station, Zone } from "../api/types";
import { addCorner, centreFor, draftOf, inputOf, MAX_CORNERS, moveCorner, newDraft, problemWith, removeCorner } from "./zoneDraft";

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

describe("centreFor", () => {
  const station: Station = { id: "st", name: "Gate", latitude: 10, longitude: 20 };

  it("prefers existing zones, then a station, then nothing", () => {
    expect(centreFor([zone()], [station])![0]).toBeCloseTo(43.0333, 3);
    expect(centreFor([zone({ geo_polygon: null, polygon: [[0, 0]] })], [station])).toEqual([10, 20]);
    expect(centreFor([], [])).toBeNull();
  });
});
