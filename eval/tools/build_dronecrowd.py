"""Build the DroneCrowd split and a YOLO dataset from VisDrone2020-CC head points.

Usage: python eval/tools/build_dronecrowd.py data/dronecrowd/VisDrone2020-CC data/dronecrowd/yolo
"""

import csv
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

# Whole places held out for testing (contract M2). Never trained on.
HELD_OUT = {
    "plaza": ["00006", "00007", "00008"],
    "overpass": ["00045", "00046", "00047"],
    "crossing": ["00089", "00090", "00091", "00092"],
    "market": ["00097", "00098", "00099", "00100", "00102"],
}
# Training-scene clips used only to pick the best epoch, so the held-out set stays untouched.
VAL = ["00013", "00036", "00055", "00079", "00094", "00109"]
TRAIN_EVERY = 3
W, H = 1920, 1080
# Train on native-resolution crops so people keep their real pixel size; the worker runs full frames at imgsz=1920.
TILE = 640
TILE_X, TILE_Y = (0, 640, 1280), (0, 440)


def heads(path):
    frames = defaultdict(list)
    for line in path.read_text().split():
        f, x, y = map(int, line.split(","))
        frames[f].append((x, y))
    return frames


def boxes(points):
    # Box side from the distance to the 3 nearest heads, so dense crowds get smaller boxes.
    p = np.array(points, dtype=float)
    if len(p) < 4:
        side = np.full(len(p), 20.0)
    else:
        d = np.sqrt(((p[:, None] - p[None]) ** 2).sum(-1))
        d.sort(axis=1)
        side = np.clip(0.6 * d[:, 1:4].mean(1), 6, 48)
    return [(x, y, s) for (x, y), s in zip(p, side)]


def write_tiles(image_path, points, out, split, name):
    image = cv2.imread(str(image_path))
    for tx in TILE_X:
        for ty in TILE_Y:
            inside = [(x - tx, y - ty, s) for x, y, s in boxes(points) if tx <= x < tx + TILE and ty <= y < ty + TILE]
            if not inside:
                continue
            stem = f"{name}_{tx}_{ty}"
            img = out / "images" / split / f"{stem}.jpg"
            img.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(img), image[ty : ty + TILE, tx : tx + TILE], [cv2.IMWRITE_JPEG_QUALITY, 92])
            lbl = out / "labels" / split / f"{stem}.txt"
            lbl.parent.mkdir(parents=True, exist_ok=True)
            lbl.write_text("".join(f"0 {x / TILE:.6f} {y / TILE:.6f} {s / TILE:.6f} {s / TILE:.6f}\n" for x, y, s in inside))


def main(src, out):
    held = {c: scene for scene, clips in HELD_OUT.items() for c in clips}
    clips = sorted(p.stem for p in (src / "annotations").glob("*.txt"))
    split_rows = []
    for c in clips:
        split = "test" if c in held else "val" if c in VAL else "train"
        split_rows.append({"clip": c, "split": split, "scene": held.get(c, "")})
        if split == "test":
            continue
        frames = heads(src / "annotations" / f"{c}.txt")
        for f in sorted(frames)[::TRAIN_EVERY] if split == "train" else sorted(frames)[::5]:
            write_tiles(src / "sequences" / c / f"{f:05d}.jpg", frames[f], out, split, f"{c}_{f:05d}")
    (out / "data.yaml").write_text(f"path: {out.resolve()}\ntrain: images/train\nval: images/val\nnames:\n  0: person\n")
    split_csv = Path(__file__).resolve().parents[1] / "dronecrowd-split.csv"
    with split_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["clip", "split", "scene"], lineterminator="\n")
        w.writeheader()
        w.writerows(split_rows)
    counts = defaultdict(int)
    for r in split_rows:
        counts[r["split"]] += 1
    print(dict(counts), "->", split_csv)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
