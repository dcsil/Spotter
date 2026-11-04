#!/usr/bin/env python3
"""Trace a nadir still or clip frame into a site-map SVG.

Outlines the biggest regions. Default ``regions`` mode uses k-means + optional road highlight;
``map`` mode merges Lab-colour regions for a simple zone map (few borders, no road guess).
Use only when the source is a good enough top-down aerial. Overwrite
frontend/public/maps/field.svg or crowd.svg; the dashboard always loads those URLs.

Usage:
  python3 eval/tools/trace_site_map.py data/maps/crowd-still.jpg \\
    --out frontend/public/maps/crowd.svg
  python3 eval/tools/trace_site_map.py data/footage/clip.mp4 --at 0 \\
    --out frontend/public/maps/crowd.svg
  python3 eval/tools/trace_site_map.py data/footage/clip.mp4 --at 0 \\
    --zones worker/zones/clip.json --out frontend/public/maps/field.svg

Shapes: --shape rect (default) | rotrect | hull | poly. To box specific things (say each row of
stalls), add --box x0,y0,x1,y1[,label] with 0..1 fractions of the frame; repeat for more boxes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape

import cv2
import numpy as np

VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".avi", ".webm"}


def load_frame(path: Path, at_s: float) -> np.ndarray:
    if path.suffix.lower() in VIDEO_SUFFIXES:
        cap = cv2.VideoCapture(str(path))
        if not cap.isOpened():
            sys.exit(f"Could not open video {path}")
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(at_s * fps)))
        ok, frame = cap.read()
        cap.release()
        if not ok:
            sys.exit(f"Could not read a frame at --at {at_s} from {path}")
        return frame
    image = cv2.imread(str(path))
    if image is None:
        sys.exit(f"Could not read image {path}")
    return image


Traced = list[tuple[np.ndarray, str]]  # (polygon in frame pixels, "road" | "area" | "region" | "edge")

WORK_WIDTH = 480  # segmentation runs on a downscaled copy; polygons are scaled back up


def trace_edges(frame: np.ndarray, simplify: float, max_paths: int) -> tuple[int, int, Traced]:
    """Debug mode: Canny edge loops. Picks up small high-contrast detail (stall roofs)."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 60, 160)
    found, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    h, w = gray.shape
    min_area = 0.0002 * w * h
    polys = []
    for c in found:
        if cv2.contourArea(c) < min_area:
            continue
        approx = cv2.approxPolyDP(c, simplify * cv2.arcLength(c, True), True)
        if len(approx) >= 3:
            polys.append(approx.reshape(-1, 2))
    polys.sort(key=lambda p: -cv2.contourArea(p.reshape(-1, 1, 2)))
    return w, h, [(p, "edge") for p in polys[:max_paths]]


SHAPES = ("rect", "rotrect", "hull", "poly")


def robust_rect(mask: np.ndarray) -> np.ndarray:
    """Rectangle for a band-like mask: full x extent, median top/bottom edge per column.

    A plain bounding box is stretched by every spike; the median edge ignores them.
    """
    cols = np.flatnonzero(mask.any(axis=0))
    tops = np.array([np.flatnonzero(mask[:, x])[0] for x in cols])
    bottoms = np.array([np.flatnonzero(mask[:, x])[-1] for x in cols])
    x0, x1 = cols[0], cols[-1] + 1
    y0, y1 = int(np.median(tops)), int(np.median(bottoms)) + 1
    return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.int32)


def simplify_shape(contour: np.ndarray, shape: str, simplify: float) -> np.ndarray:
    """Reduce a contour to a basic shape (points in the same pixel space as the contour)."""
    if shape == "rect":
        x, y, bw, bh = cv2.boundingRect(contour)
        return np.array([[x, y], [x + bw, y], [x + bw, y + bh], [x, y + bh]], dtype=np.int32)
    if shape == "rotrect":
        return cv2.boxPoints(cv2.minAreaRect(contour)).astype(np.int32)
    if shape == "hull":
        hull = cv2.convexHull(contour)
        eps = max(simplify, 0.01) * cv2.arcLength(hull, True)
        return cv2.approxPolyDP(hull, eps, True).reshape(-1, 2)
    eps = max(simplify, 0.004) * cv2.arcLength(contour, True)
    return cv2.approxPolyDP(contour, eps, True).reshape(-1, 2)


def _lab_kmeans_labels(lab: np.ndarray, k: int) -> np.ndarray:
    sh, sw = lab.shape[:2]
    cv2.setRNGSeed(0)
    samples = lab.reshape(-1, 3).astype(np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.5)
    _, labels, _ = cv2.kmeans(samples, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    return labels.reshape(sh, sw).astype(np.int32)


def _region_means(lab: np.ndarray, label_map: np.ndarray) -> dict[int, tuple[int, np.ndarray]]:
    out: dict[int, tuple[int, np.ndarray]] = {}
    for rid in np.unique(label_map):
        mask = label_map == rid
        n = int(mask.sum())
        if n == 0:
            continue
        out[int(rid)] = (n, lab[mask].mean(axis=0))
    return out


def _adjacent_pairs(label_map: np.ndarray) -> set[tuple[int, int]]:
    pairs: set[tuple[int, int]] = set()
    a, b = label_map[:, :-1], label_map[:, 1:]
    for x, y in zip(a.ravel(), b.ravel(), strict=True):
        if x != y:
            pairs.add((min(int(x), int(y)), max(int(x), int(y))))
    a, b = label_map[:-1, :], label_map[1:, :]
    for x, y in zip(a.ravel(), b.ravel(), strict=True):
        if x != y:
            pairs.add((min(int(x), int(y)), max(int(x), int(y))))
    return pairs


def _merge_labels(label_map: np.ndarray, a: int, b: int) -> np.ndarray:
    out = label_map.copy()
    out[out == b] = a
    return out


def _merge_to_target(lab: np.ndarray, label_map: np.ndarray, target: int) -> np.ndarray:
    lm = label_map.copy()
    while len(np.unique(lm)) > target:
        stats = _region_means(lab, lm)
        if len(stats) <= target:
            break
        best: tuple[float, int, int] | None = None
        for i, j in _adjacent_pairs(lm):
            if i not in stats or j not in stats:
                continue
            dist = float(np.linalg.norm(stats[i][1] - stats[j][1]))
            if best is None or dist < best[0]:
                best = (dist, i, j)
        if best is None:
            break
        _, i, j = best
        # Merge smaller id into larger area region.
        ai, aj = stats[i][0], stats[j][0]
        keep, drop = (i, j) if ai >= aj else (j, i)
        lm = _merge_labels(lm, keep, drop)
    return lm


def _absorb_small(lab: np.ndarray, label_map: np.ndarray, min_pixels: int) -> np.ndarray:
    lm = label_map.copy()
    changed = True
    while changed:
        changed = False
        stats = _region_means(lab, lm)
        for rid, (area, _) in list(stats.items()):
            if area >= min_pixels or len(stats) <= 1:
                continue
            mask = lm == rid
            best_neighbor: tuple[int, int] = (-1, 0)
            for i, j in _adjacent_pairs(lm):
                if rid not in (i, j):
                    continue
                other = j if i == rid else i
                border = int(((lm[:, :-1] == rid) & (lm[:, 1:] == other)).sum())
                border += int(((lm[:, 1:] == rid) & (lm[:, :-1] == other)).sum())
                border += int(((lm[:-1, :] == rid) & (lm[1:, :] == other)).sum())
                border += int(((lm[1:, :] == rid) & (lm[:-1, :] == other)).sum())
                if border > best_neighbor[1]:
                    best_neighbor = (other, border)
            if best_neighbor[0] >= 0:
                lm = _merge_labels(lm, best_neighbor[0], rid)
                changed = True
    return lm


def _labels_to_polygons(
    label_map: np.ndarray,
    scale: float,
    simplify: float,
    shape: str,
    max_paths: int,
    kind: str = "region",
) -> Traced:
    traced: Traced = []
    ids = np.unique(label_map)
    areas: list[tuple[int, int]] = []
    for rid in ids:
        mask = (label_map == rid).astype(np.uint8) * 255
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            continue
        c = max(contours, key=cv2.contourArea)
        areas.append((int(cv2.contourArea(c)), int(rid)))
    areas.sort(reverse=True)
    for _, rid in areas[:max_paths]:
        mask = (label_map == rid).astype(np.uint8) * 255
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            continue
        c = max(contours, key=cv2.contourArea)
        poly = np.rint(simplify_shape(c, shape, simplify).astype(float) / scale)
        if len(poly) >= 3:
            traced.append((poly, kind))
    return traced


def trace_map(
    frame: np.ndarray,
    simplify: float,
    max_paths: int,
    min_area_frac: float,
    shape: str,
    target_regions: int,
    overseg_k: int | None,
) -> tuple[int, int, Traced]:
    """Few large zones: oversegment in Lab, merge by colour, drop slivers."""
    h, w = frame.shape[:2]
    scale = WORK_WIDTH / w
    small = cv2.resize(frame, (WORK_WIDTH, round(h * scale)), interpolation=cv2.INTER_AREA)
    sh, sw = small.shape[:2]
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2Lab).astype(np.float32)
    lab = cv2.GaussianBlur(lab, (0, 0), sigmaX=max(4.0, sw / 60))

    k = overseg_k if overseg_k is not None else min(16, max(target_regions + 6, 10))
    label_map = _lab_kmeans_labels(lab, k)
    label_map = _merge_to_target(lab, label_map, target_regions)
    min_px = int(min_area_frac * sh * sw)
    label_map = _absorb_small(lab, label_map, min_px)
    return w, h, _labels_to_polygons(label_map, scale, simplify, shape, max_paths, "region")


def trace_regions(
    frame: np.ndarray,
    simplify: float,
    max_paths: int,
    min_area_frac: float,
    shape: str = "rect",
    cluster_k: int = 3,
    highlight_road: bool = True,
) -> tuple[int, int, Traced]:
    """Outline the biggest regions, main road first.

    Blur so small things (stalls, people) merge, split the colours into 3 buckets, join each
    bucket's blobs with morphology, then keep only blobs bigger than min_area_frac of the frame.
    """
    h, w = frame.shape[:2]
    scale = WORK_WIDTH / w
    small = cv2.resize(frame, (WORK_WIDTH, round(h * scale)), interpolation=cv2.INTER_AREA)
    sh, sw = small.shape[:2]
    small = cv2.GaussianBlur(small, (0, 0), sigmaX=max(2.0, sw / 120))

    # k-means (k=3) on colour; deterministic seed so reruns give the same map.
    cv2.setRNGSeed(0)
    samples = small.reshape(-1, 3).astype(np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 1.0)
    _, labels, centers = cv2.kmeans(samples, cluster_k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    labels = labels.reshape(sh, sw)
    brightness = centers.mean(axis=1)

    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(3, sw // 24) | 1,) * 2)
    k_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(3, sw // 48) | 1,) * 2)
    min_area = min_area_frac * sw * sh

    found: list[tuple[float, np.ndarray, int, bool]] = []  # area, polygon (small px), cluster, road-like
    for k in range(cluster_k):
        mask = (labels == k).astype(np.uint8) * 255
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k_close)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k_open)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in contours:
            area = cv2.contourArea(c)
            if area < min_area:
                continue
            x, y, bw, bh = cv2.boundingRect(c)
            # A road spans most of the width and sits in the middle band of the frame.
            road_like = bw >= 0.7 * sw and 0.2 * sh <= y + bh / 2 <= 0.8 * sh
            found.append((area, c, k, road_like))

    if not found:
        return w, h, []

    def to_polygon(contour: np.ndarray) -> np.ndarray:
        return np.rint(simplify_shape(contour, shape, simplify).astype(float) / scale)

    # Asphalt is the darkest colour bucket; stall roofs and buildings are lighter.
    road = None
    if highlight_road:
        darkest = int(np.argmin(brightness))
        roads = [f for f in found if f[3] and f[2] == darkest]
        road = max(roads, key=lambda f: f[0]) if roads else None
    traced: Traced = []
    covered = np.zeros((sh, sw), np.uint8)  # union of everything already outlined
    if road:
        # Round off spikes from stall shadows: heavy blur of the mask, then re-threshold.
        raw = np.zeros((sh, sw), np.uint8)
        cv2.drawContours(raw, [road[1]], -1, 255, cv2.FILLED)
        smooth = cv2.GaussianBlur(raw, (0, 0), sigmaX=max(3.0, sw / 40))
        smooth = (smooth > 127).astype(np.uint8) * 255
        smooth_contours, _ = cv2.findContours(smooth, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        road_contour = max(smooth_contours, key=cv2.contourArea) if smooth_contours else road[1]
        if shape == "rect":
            road_poly = np.rint(robust_rect(smooth).astype(float) / scale)
            road_contour = robust_rect(smooth).reshape(-1, 1, 2)
        else:
            road_poly = to_polygon(road_contour)
        traced.append((road_poly, "road"))
        cv2.drawContours(covered, [road_contour], -1, 255, cv2.FILLED)
    for f in sorted(found, key=lambda f: -f[0]):
        if road and f is road:
            continue
        if len(traced) >= max_paths:
            break
        blob = np.zeros((sh, sw), np.uint8)
        cv2.drawContours(blob, [f[1]], -1, 255, cv2.FILLED)
        # Skip blobs that mostly repeat what is already outlined (e.g. a lighter bucket wrapping the road).
        if cv2.countNonZero(cv2.bitwise_and(blob, covered)) > 0.5 * cv2.countNonZero(blob):
            continue
        traced.append((to_polygon(f[1]), "area"))
        covered = cv2.bitwise_or(covered, blob)
    return w, h, [(p, kind) for p, kind in traced if len(p) >= 3]


def trace(
    frame: np.ndarray,
    mode: str,
    simplify: float,
    max_paths: int,
    min_area_frac: float,
    shape: str = "rect",
    *,
    target_regions: int = 6,
    overseg_k: int | None = None,
    cluster_k: int = 3,
    highlight_road: bool = True,
) -> tuple[int, int, Traced]:
    if mode == "edges":
        return trace_edges(frame, simplify, max_paths)
    if mode == "map":
        return trace_map(frame, simplify, max_paths, min_area_frac, shape, target_regions, overseg_k)
    return trace_regions(
        frame, simplify, max_paths, min_area_frac, shape, cluster_k, highlight_road
    )


def parse_box(text: str, width: int, height: int) -> tuple[str, np.ndarray]:
    """'x0,y0,x1,y1[,label]' as 0..1 fractions of the frame -> (label, rectangle in pixels)."""
    parts = [p.strip() for p in text.split(",")]
    if len(parts) not in (4, 5):
        sys.exit(f"--box needs x0,y0,x1,y1[,label] (fractions 0..1), got {text!r}")
    try:
        x0, y0, x1, y1 = (float(p) for p in parts[:4])
    except ValueError:
        sys.exit(f"--box coordinates must be numbers, got {text!r}")
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        sys.exit(f"--box needs 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1, got {text!r}")
    label = parts[4] if len(parts) == 5 else "box"
    px = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]) * [width, height]
    return label, np.rint(px).astype(int)


def path_d(points: np.ndarray) -> str:
    return "M " + " L ".join(f"{int(x)} {int(y)}" for x, y in points) + " Z"


def load_zones(path: Path, width: int, height: int) -> list[tuple[str, np.ndarray]]:
    out = []
    for z in json.loads(path.read_text()).get("zones", []):
        if "polygon_px" in z:
            pts = np.array(z["polygon_px"], dtype=float)
        elif "polygon" in z:
            pts = np.array(z["polygon"], dtype=float) * [width, height]
        else:
            continue
        if len(pts) >= 3:
            out.append((str(z.get("id", "zone")), pts))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Trace a top-down still or clip frame to a site-map SVG")
    ap.add_argument("source", type=Path, help="Image or video path")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--at", type=float, default=0.0, help="Seconds into a video (default 0). Ignored for stills.")
    ap.add_argument("--zones", type=Path, help="Optional worker/zones JSON to overlay")
    ap.add_argument(
        "--mode",
        choices=["regions", "map", "edges"],
        default="regions",
        help="regions: k-means blobs + optional road. map: Lab merge to few zones. edges: Canny (debug).",
    )
    ap.add_argument(
        "--target-regions",
        type=int,
        default=6,
        help="map mode: stop merging when at most this many colour regions remain (default 6).",
    )
    ap.add_argument(
        "--overseg-k",
        type=int,
        default=None,
        help="map mode: initial Lab k-means clusters before merging (default auto).",
    )
    ap.add_argument(
        "--cluster-k",
        type=int,
        default=3,
        help="regions mode: number of colour buckets (default 3).",
    )
    ap.add_argument(
        "--no-road",
        action="store_true",
        help="regions mode: do not pick a special main-road outline.",
    )
    ap.add_argument(
        "--shape",
        choices=SHAPES,
        default="rect",
        help="regions mode: reduce each region to rect (default; road uses median edges), "
        "rotrect (tilted box), hull (convex, few corners) or poly (detailed outline).",
    )
    ap.add_argument(
        "--box",
        action="append",
        default=[],
        metavar="X0,Y0,X1,Y1[,LABEL]",
        help="Draw a labelled rectangle, coordinates as 0..1 fractions of the frame. Repeatable, "
        "e.g. one per row of stalls.",
    )
    ap.add_argument("--simplify", type=float, default=0.01, help="approxPolyDP epsilon as a fraction of perimeter")
    ap.add_argument("--max-paths", type=int, default=None, help="Default 8 for regions, 400 for edges")
    ap.add_argument(
        "--min-area-frac",
        type=float,
        default=0.015,
        help="regions mode: drop blobs smaller than this fraction of the frame (default 0.015)",
    )
    a = ap.parse_args()
    if not a.source.is_file():
        sys.exit(f"{a.source} is not a file")

    max_paths = a.max_paths if a.max_paths is not None else (400 if a.mode == "edges" else 8)
    w, h, paths = trace(
        load_frame(a.source, a.at),
        a.mode,
        a.simplify,
        max_paths,
        a.min_area_frac,
        a.shape,
        target_regions=a.target_regions,
        overseg_k=a.overseg_k,
        cluster_k=a.cluster_k,
        highlight_road=not a.no_road,
    )
    zones = load_zones(a.zones, w, h) if a.zones else []
    boxes = [parse_box(b, w, h) for b in a.box]

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
        f'<rect width="{w}" height="{h}" fill="#f4f4f5"/>',
    ]
    for p, kind in paths:
        if kind == "road":
            stroke_w, stroke, fill_op = 6, "#27272a", "0"
        elif kind == "region":
            stroke_w, stroke, fill_op = 3, "#3f3f46", "0.08"
        else:
            stroke_w, stroke, fill_op = 3, "#52525b", "0"
        parts.append(
            f'<path d="{path_d(p)}" fill="#71717a" fill-opacity="{fill_op}" stroke="{stroke}" '
            f'stroke-width="{stroke_w}" stroke-linejoin="round" data-kind="{kind}"/>'
        )
    parts += [
        f'<path d="{path_d(p)}" fill="#52525b" fill-opacity="0.12" stroke="#3f3f46" stroke-width="4" '
        f'stroke-linejoin="round" data-kind="box" data-label="{escape(label)}"/>'
        for label, p in boxes
    ]
    parts += [
        f'<path d="{path_d(p)}" fill="#b91c1c" fill-opacity="0.2" stroke="#b91c1c" '
        f'stroke-width="3" data-zone-id="{escape(zid)}"/>'
        for zid, p in zones
    ]
    parts.append("</svg>")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text("\n".join(parts) + "\n", encoding="utf-8")
    print(f"Wrote {a.out} ({w}x{h}, {len(paths)} paths, {len(boxes)} boxes, {len(zones)} zones)")


if __name__ == "__main__":
    main()
