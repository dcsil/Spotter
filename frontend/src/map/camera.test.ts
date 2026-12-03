import { describe, expect, it } from "vitest";
import { type CameraPose, footprint, metres, poseOf, toFrame, toGround } from "./camera";

// Same cases as ml-workers/tests/test_camera.py, so the outline drawn here matches where the worker puts alerts.
const HOME: [number, number] = [43.6629, -79.3957];
const ASPECT = 16 / 9;
const HALF_W = Math.tan((35 * Math.PI) / 180);

const pose = (over: Partial<CameraPose> = {}): CameraPose => ({
  latitude: HOME[0],
  longitude: HOME[1],
  altitudeM: 50,
  yawDeg: 0,
  pitchDeg: -90,
  ...over,
});

const offset = (p: CameraPose, x: number, y: number) => {
  const g = toGround(p, 70, ASPECT, x, y);
  expect(g).not.toBeNull();
  return metres(HOME[0], HOME[1], g!);
};

describe("toGround", () => {
  it("puts the centre of a straight-down frame under the drone", () => {
    const [e, n] = offset(pose(), 0.5, 0.5);
    expect(Math.abs(e)).toBeLessThan(0.01);
    expect(Math.abs(n)).toBeLessThan(0.01);
  });

  it("has north at the top and east on the right when facing north", () => {
    expect(offset(pose(), 0.5, 0)[1]).toBeCloseTo((50 * HALF_W) / ASPECT, 1);
    expect(offset(pose(), 1, 0.5)[0]).toBeCloseTo(50 * HALF_W, 1);
  });

  it("turns with the yaw", () => {
    expect(offset(pose({ yawDeg: 90 }), 0.5, 0)[0]).toBeCloseTo((50 * HALF_W) / ASPECT, 1);
    expect(offset(pose({ yawDeg: 90 }), 1, 0.5)[1]).toBeCloseTo(-50 * HALF_W, 1);
  });

  it("looks one altitude ahead at 45 degrees", () => {
    const [e, n] = offset(pose({ altitudeM: 30, pitchDeg: -45 }), 0.5, 0.5);
    expect(n).toBeCloseTo(30, 1);
    expect(Math.abs(e)).toBeLessThan(0.05);
  });

  it("returns nothing at or above the horizon, or too far out", () => {
    expect(toGround(pose({ pitchDeg: 0 }), 70, ASPECT, 0.5, 0.5)).toBeNull();
    expect(toGround(pose({ pitchDeg: -10 }), 70, ASPECT, 0.5, 0)).toBeNull();
    expect(toGround(pose({ altitudeM: 10, pitchDeg: -0.3 }), 70, ASPECT, 0.5, 0.5)).toBeNull();
    expect(toGround(pose({ altitudeM: 0 }), 70, ASPECT, 0.5, 0.5)).toBeNull();
  });
});

describe("footprint", () => {
  it("is a rectangle around a straight-down drone", () => {
    const corners = footprint(pose(), 70)!.map((c) => metres(HOME[0], HOME[1], c));
    const w = 50 * HALF_W;
    const h = w / ASPECT;
    const expected = [
      [-w, h],
      [w, h],
      [w, -h],
      [-w, -h],
    ];
    corners.forEach(([e, n], i) => {
      expect(e).toBeCloseTo(expected[i][0], 1);
      expect(n).toBeCloseTo(expected[i][1], 1);
    });
  });

  it("stops short of the sky when tilted up", () => {
    const corners = footprint(pose({ pitchDeg: -15 }), 70)!;
    for (const c of corners) {
      const [e, n] = metres(HOME[0], HOME[1], c);
      expect(Math.hypot(e, n)).toBeLessThanOrEqual(1000);
    }
  });

  it("is nothing when the whole frame is sky", () => {
    expect(footprint(pose({ pitchDeg: 30 }), 70)).toBeNull();
  });
});

describe("poseOf", () => {
  const t = { latitude: 43.6, longitude: -79.4, altitude_m: 40, heading_deg: 10, gimbal_pitch_deg: -60 };

  it("prefers the gimbal yaw over the heading", () => {
    expect(poseOf(t)!.yawDeg).toBe(10);
    expect(poseOf({ ...t, gimbal_yaw_deg: -170 })!.yawDeg).toBe(190);
  });

  it("needs position, altitude, tilt and a yaw", () => {
    expect(poseOf({ ...t, gimbal_pitch_deg: null })).toBeNull();
    expect(poseOf({ ...t, heading_deg: null })).toBeNull();
    expect(poseOf(null)).toBeNull();
  });
});

describe("toFrame", () => {
  it("is the inverse of toGround", () => {
    for (const [yawDeg, pitchDeg] of [[0, -90], [308, -90], [90, -45], [200, -30]]) {
      const p = pose({ yawDeg, pitchDeg });
      for (const [x, y] of [[0.5, 0.5], [0.2, 0.8], [0.9, 0.7]]) {
        const g = toGround(p, 70, ASPECT, x, y)!;
        const f = toFrame(p, 70, ASPECT, g[0], g[1])!;
        expect(f[0]).toBeCloseTo(x, 4);
        expect(f[1]).toBeCloseTo(y, 4);
      }
    }
  });

  it("puts the ground under a straight-down drone at the frame centre", () => {
    const f = toFrame(pose(), 70, ASPECT, HOME[0], HOME[1])!;
    expect(f[0]).toBeCloseTo(0.5, 6);
    expect(f[1]).toBeCloseTo(0.5, 6);
  });

  it("is null behind the camera", () => {
    expect(toFrame(pose({ pitchDeg: 0, altitudeM: 1 }), 70, ASPECT, HOME[0] - 0.01, HOME[1])).toBeNull();
  });
});
