"""Add MovingDroneCrowd++ and VisDrone-DET to the training split built by build_dronecrowd.py.

Neither dataset overlaps the held-out DroneCrowd scenes, so every labelled image goes to training.
Usage: python eval/tools/build_extra.py data/dronecrowd/yolo --mdc data/mdc/MovingDroneCrowd++ \
    --visdrone data/visdrone/*/ --dronecrowd-full data/dronecrowd/full/test_data
"""

import argparse
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import scipy.io

sys.path.insert(0, str(Path(__file__).parent))
from build_dronecrowd import boxes, write_tiles

# MovingDroneCrowd ranges up to 4K; scale to DroneCrowd's 1920 width so heads are a similar size.
MAX_WIDTH = 1920
PEDESTRIAN, PEOPLE = "1", "2"
# DroneCrowd test clips that look like held-out places (same market block, next to the crossing).
DRONECROWD_LOOKALIKES = {"088", "101", "105"}
# The full DroneCrowd set is 25 fps, so neighbouring frames are near-identical.
FULL_EVERY = 5


def add_dronecrowd_full(root):
    frames_done = 0
    for img_path in sorted((root / "images").glob("img*.jpg")):
        seq, f = img_path.stem[3:6], int(img_path.stem[6:])
        if seq in DRONECROWD_LOOKALIKES or (f - 1) % FULL_EVERY:
            continue
        gt = scipy.io.loadmat(root / "ground_truth" / f"GT_{img_path.stem}.mat")["image_info"][0, 0]["location"][0, 0]
        if len(gt) == 0:
            continue
        write_tiles(cv2.imread(str(img_path)), boxes(gt[:, :2].tolist()), out_dir, "train", f"dcf{seq}_{f:03d}")
        frames_done += 1
    return frames_done


def add_mdc(root, out):
    frames_done = 0
    for csv_path in sorted((root / "annotations").glob("*/*.csv")):
        scene, seq = csv_path.parent.name, csv_path.stem
        heads = defaultdict(list)
        for line in csv_path.read_text().split():
            f, _, x, y, w, h = line.split(",")[:6]
            heads[int(f)].append((float(x) + float(w) / 2, float(y) + float(h) / 2, max(float(w), float(h))))
        for img_path in (root / "frames" / scene / seq).glob("*.jpg"):
            f = int(img_path.stem)
            # Annotation frames start at 0, image names at 1.
            boxes = heads.get(f - 1, [])
            if not boxes:
                continue
            image = cv2.imread(str(img_path))
            scale = min(1.0, MAX_WIDTH / image.shape[1])
            if scale < 1:
                image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            write_tiles(
                image,
                [(x * scale, y * scale, s * scale) for x, y, s in boxes],
                out,
                "train",
                f"mdc{scene}-{seq}_{f:05d}",
            )
            frames_done += 1
    return frames_done


def add_visdrone(root, out):
    images = 0
    for ann in sorted((root / "annotations").glob("*.txt")):
        sized = []
        for line in ann.read_text().split():
            x, y, w, h, _, cat = line.split(",")[:6]
            if cat in (PEDESTRIAN, PEOPLE):
                x, y, w, h = map(float, (x, y, w, h))
                # VisDrone boxes the whole body; the head sits at the top.
                side = max(4.0, min(w, h) * 0.6)
                sized.append((x + w / 2, y + side / 2, side))
        if sized:
            write_tiles(cv2.imread(str(root / "images" / f"{ann.stem}.jpg")), sized, out, "train", f"vd{ann.stem}")
            images += 1
    return images


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--mdc", type=Path)
    ap.add_argument("--visdrone", type=Path, nargs="*", default=[])
    ap.add_argument("--dronecrowd-full", type=Path)
    a = ap.parse_args()
    global out_dir
    out_dir = a.out
    if a.dronecrowd_full:
        print("DroneCrowd full frames:", add_dronecrowd_full(a.dronecrowd_full), flush=True)
    if a.mdc:
        print("MovingDroneCrowd frames:", add_mdc(a.mdc, a.out), flush=True)
    for root in a.visdrone:
        print(f"VisDrone {root.name} images:", add_visdrone(root, a.out), flush=True)


if __name__ == "__main__":
    main()
