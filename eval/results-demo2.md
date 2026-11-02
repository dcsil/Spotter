# Demo 2 results

## M2: people count from straight above

Held-out DroneCrowd scenes (`eval/dronecrowd-split.csv`, 15 clips, 450 labelled frames, 35–421 people per frame). A frame passes if the count is within ±20% of the labelled count. Target: at least 70% of frames. Run with `uv run python ../eval/score_counts.py MODEL --imgsz 1920` from `ml-workers/`.

| Model | Confidence cutoff | Frames within ±20% |
|---|---|---|
| yolo11n (Demo 1 model) | 0.25 | 0 / 450 (0%) |
| yolo11n fine-tuned on DroneCrowd crops (13 epochs, 1 h) | 0.25 (default) | 63 / 450 (14%) |
| Same model | 0.15 (picked on the training-scene check clips: 16% there vs 1% at 0.25) | 35 / 450 (8%) |

The fine-tuned model finds people from above where the Demo 1 model found none, but its count is not stable enough: at 0.25 it finds about half to two-thirds of the people, and at 0.15 it finds about 1.5 times as many. M2 misses its target.

Fine-tune: `yolo11n.pt` trained 1 hour on 3,455 native-resolution 640×640 crops from the 61 training clips (head points turned into boxes sized by distance to the 3 nearest heads), `imgsz=640`, batch 16, up-down flips added, best epoch picked on 6 check clips from training scenes.
