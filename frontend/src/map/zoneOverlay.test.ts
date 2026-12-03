import { describe, expect, it } from "vitest";
import type { Zone } from "../api/types";
import type { CameraPose } from "./camera";
import { coverPx, zoneInFrame } from "./zoneOverlay";

const pose: CameraPose = { latitude: 43.6, longitude: -79.7, altitudeM: 50, yawDeg: 0, pitchDeg: -90 };
const zone = (geo: { latitude: number; longitude: number }[] | null): Zone => ({
  id: "z",
  name: "Z",
  type: "monitor",
  video_session_id: "s",
  polygon: null,
  geo_polygon: geo,
  pin_x: null,
  pin_y: null,
  revision: 1,
});

describe("zoneInFrame", () => {
  it("centres a zone around the point under the drone", () => {
    const d = 0.0001;
    const geo = [
      { latitude: 43.6 - d, longitude: -79.7 - d },
      { latitude: 43.6 - d, longitude: -79.7 + d },
      { latitude: 43.6 + d, longitude: -79.7 + d },
      { latitude: 43.6 + d, longitude: -79.7 - d },
    ];
    const f = zoneInFrame(zone(geo), pose, 64, 16 / 9)!;
    const cx = f.reduce((s, p) => s + p[0], 0) / 4;
    const cy = f.reduce((s, p) => s + p[1], 0) / 4;
    expect(cx).toBeCloseTo(0.5, 3);
    expect(cy).toBeCloseTo(0.5, 3);
  });

  it("is null for a zone without a ground outline", () => {
    expect(zoneInFrame(zone(null), pose, 64, 16 / 9)).toBeNull();
  });
});

describe("coverPx", () => {
  const video = { width: 1920, height: 1080 };
  it("is a plain scale in a 16:9 box", () => {
    expect(coverPx([0.5, 0.25], video, { width: 960, height: 540 })).toEqual([480, 135]);
  });
  it("crops the sides in a narrower box", () => {
    // 540 high box: scale 0.5 wide would be 960; box is 480 wide, so 240 px is cropped each side.
    const [x, y] = coverPx([0.5, 0.5], video, { width: 480, height: 540 });
    expect([x, y]).toEqual([240, 270]);
    expect(coverPx([0, 0], video, { width: 480, height: 540 })[0]).toBe(-240);
  });
  it("crops top and bottom in a wider box", () => {
    const [, y] = coverPx([0.5, 0], video, { width: 1920, height: 540 });
    expect(y).toBe(-270);
  });
});
