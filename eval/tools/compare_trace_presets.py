#!/usr/bin/env python3
"""Run trace_site_map presets on stills and write comparison JPEGs to eval/.scratch/compare/."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import cv2
import numpy as np
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eval" / "tools"))
import trace_site_map as tsm  # noqa: E402

PRESETS: list[tuple[str, dict]] = [
    (
        "1-baseline-regions",
        {"mode": "regions", "shape": "rect", "simplify": 0.01, "max_paths": 8, "min_area_frac": 0.015},
    ),
    (
        "2-regions-k6-noroad-poly",
        {
            "mode": "regions",
            "shape": "poly",
            "simplify": 0.025,
            "max_paths": 6,
            "min_area_frac": 0.03,
            "cluster_k": 6,
            "highlight_road": False,
        },
    ),
    (
        "3-map-6-poly",
        {
            "mode": "map",
            "shape": "poly",
            "simplify": 0.025,
            "max_paths": 6,
            "min_area_frac": 0.02,
            "target_regions": 6,
        },
    ),
    (
        "4-map-4-poly",
        {
            "mode": "map",
            "shape": "poly",
            "simplify": 0.035,
            "max_paths": 5,
            "min_area_frac": 0.03,
            "target_regions": 4,
        },
    ),
    (
        "5-map-6-coarse",
        {
            "mode": "map",
            "shape": "poly",
            "simplify": 0.045,
            "max_paths": 6,
            "min_area_frac": 0.04,
            "target_regions": 6,
            "overseg_k": 12,
        },
    ),
]

SOURCES = [
    (
        "baseball",
        Path("/Users/felixtran/.cursor/projects/Users-felixtran-Spotter/assets/Screenshot_2026-11-03_at_8.04.23_PM-53454b28-bfb2-49d8-9d1a-b4de131f7dc9.jpg"),
    ),
    (
        "market",
        ROOT / "frontend/public/maps/dronecrowd-00112-frame0.jpg",
    ),
    (
        "court",
        Path("/Users/felixtran/.cursor/projects/Users-felixtran-Spotter/assets/Screenshot_2026-11-03_at_8.05.26_PM-5b6ab98a-78e0-49d1-a75f-6601e406614d.png"),
    ),
]


def render_map_panel(w: int, h: int, paths: tsm.Traced) -> np.ndarray:
    panel = np.full((h, w, 3), 244, np.uint8)
    for p, kind in paths:
        pts = p.astype(np.int32)
        fill = 0.12 if kind == "region" else 0.0
        if fill:
            overlay = panel.copy()
            cv2.fillPoly(overlay, [pts], (113, 113, 122))
            panel = cv2.addWeighted(overlay, fill, panel, 1 - fill, 0)
        cv2.polylines(panel, [pts], True, (39, 39, 42), 6 if kind == "road" else 3)
    return panel


def overlay(frame: np.ndarray, paths: tsm.Traced) -> np.ndarray:
    ov = frame.copy()
    for p, kind in paths:
        pts = p.astype(np.int32)
        color = (0, 0, 255) if kind == "road" else (255, 128, 0)
        cv2.polylines(ov, [pts], True, color, 5 if kind == "road" else 3)
    return ov


def run_preset(name: str, kwargs: dict, frame: np.ndarray) -> tsm.Traced:
    kw = dict(kwargs)
    mode = kw.pop("mode")
    shape = kw.pop("shape", "rect")
    simplify = kw.pop("simplify", 0.01)
    max_paths = kw.pop("max_paths", 8)
    min_area_frac = kw.pop("min_area_frac", 0.015)
    target_regions = kw.pop("target_regions", 6)
    overseg_k = kw.pop("overseg_k", None)
    cluster_k = kw.pop("cluster_k", 3)
    highlight_road = kw.pop("highlight_road", True)
    w, h, paths = tsm.trace(
        frame,
        mode,
        simplify,
        max_paths,
        min_area_frac,
        shape,
        target_regions=target_regions,
        overseg_k=overseg_k,
        cluster_k=cluster_k,
        highlight_road=highlight_road,
    )
    return paths


def label_bar(text: str, width: int, height: int = 36) -> np.ndarray:
    bar = np.full((height, width, 3), 30, np.uint8)
    cv2.putText(bar, text, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (240, 240, 240), 1, cv2.LINE_AA)
    return bar


def main() -> None:
    out_dir = ROOT / "eval" / ".scratch" / "compare"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_lines: list[str] = ["# trace_site_map preset comparison", ""]

    for src_name, src_path in SOURCES:
        frame = tsm.load_frame(src_path, 0.0)
        h, w = frame.shape[:2]
        rows: list[np.ndarray] = []
        summary_lines.append(f"## {src_name} (`{src_path.name}`)")
        summary_lines.append("")
        summary_lines.append("| Preset | Regions drawn |")
        summary_lines.append("|--------|---------------|")

        for preset_name, kwargs in PRESETS:
            paths = run_preset(preset_name, kwargs, frame)
            summary_lines.append(f"| {preset_name} | {len(paths)} |")
            side = np.hstack([overlay(frame, paths), render_map_panel(w, h, paths)])
            scale = 900 / side.shape[1]
            side = cv2.resize(side, None, fx=scale, fy=scale)
            row = np.vstack(
                [label_bar(f"{preset_name}  ({len(paths)} regions)", side.shape[1]), side]
            )
            rows.append(row)
            preset_dir = out_dir / preset_name
            preset_dir.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(preset_dir / f"{src_name}.jpg"), side)

        grid = np.vstack(rows)
        grid_path = out_dir / f"{src_name}-all-presets.jpg"
        cv2.imwrite(str(grid_path), grid)
        summary_lines.append("")
        summary_lines.append(f"Grid: `{grid_path.relative_to(ROOT)}`")
        summary_lines.append("")

    (out_dir / "README.md").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    print(f"Wrote comparisons under {out_dir}")


if __name__ == "__main__":
    main()
