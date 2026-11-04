# Demo 2 results

## M2: people count from straight above

Held-out DroneCrowd scenes (`eval/dronecrowd-split.csv`, 15 clips, 450 labelled frames, 35–421 people per frame). A frame passes if the count is within ±20% of the labelled count. Target: at least 70% of frames. Run with `uv run python ../eval/score_counts.py MODEL --imgsz 1920` from `ml-workers/`.

| Model | Confidence cutoff | Frames within ±20% |
|---|---|---|
| yolo11n (Demo 1 model) | 0.25 | 0 / 450 (0%) |
| yolo11n fine-tuned on DroneCrowd crops (13 epochs, 1 h) | 0.25 (default) | 63 / 450 (14%) |
| Same model | 0.15 (picked on the training-scene check clips: 16% there vs 1% at 0.25) | 35 / 450 (8%) |
| Fine-tuned overnight on the laptop (about 32 passes in total) | 0.25 | 191 / 450 (42%) |
| Full training on a cloud GPU (yolo11n, 64 passes, 84,514 crops, 4 datasets) | 0.25 | 250 / 450 (56%) |
| **yolo11s on the same 84,514 crops (43 passes)** | 0.25 (picked on the check clips: 78% there) | **353 / 450 (78%)** |

The fine-tuned model finds people from above where the Demo 1 model found none, but its count is not stable enough: at 0.25 it finds about half to two-thirds of the people, and at 0.15 it finds about 1.5 times as many. M2 misses its target.

Fine-tune: `yolo11n.pt` trained 1 hour on 3,455 native-resolution 640×640 crops from the 61 training clips (head points turned into boxes sized by distance to the 3 nearest heads), `imgsz=640`, batch 16, up-down flips added, best epoch picked on 6 check clips from training scenes.

## Full training run (2026-11-03)

One RTX PRO 5000 (48 GB) on RunPod, $2.50 in total. Starts from the public `yolo11n.pt`.

| Source | What went in | Training crops |
|---|---|---|
| DroneCrowd (VisDrone2020-CC) | 61 training clips, every frame | 10,358 |
| DroneCrowd full set (25 fps) | 27 extra clips, every 5th frame; 3 clips that look like held-out places excluded (00088, 00101, 00105) | 1,620 frames |
| MovingDroneCrowd++ | all 120 clips, head boxes, scaled to 1920 px wide | 7,195 frames |
| VisDrone2019-DET train, val, test-dev | 7,482 photos with people; body boxes cut to head boxes | 32,733 |
| **Total** | | **84,514** |

| Run | Data | Passes | Time | Best check-clip mAP50 |
|---|---|---|---|---|
| 1 | 75,244 crops (before the extra DroneCrowd clips arrived) | 13 | 46 min | 0.382 |
| 2 | 84,514 crops, starting from run 1's best | 51 (stopped after 20 passes without improvement) | 2 h 44 min | 0.449 (pass 32) |

Held-out result by place (frames within ±20%):

| Place | People per frame | Overnight laptop model | yolo11n full | yolo11s |
|---|---|---|---|---|
| Street crossing (00089–00092) | ~130–145 | 93 / 120 | 119 / 120 | **119 / 120** |
| Market street (00097–00102) | ~105–417 | 60 / 150 | **115 / 150** | 102 / 150 |
| Overpass (00045–00047) | ~35–45 | 38 / 90 | 14 / 90 | **59 / 90** |
| Plaza (00006–00008) | ~290–390 | 0 / 90 | 2 / 90 | **73 / 90** |

yolo11n counts crowds of about 100 to 400 people well but undercounts the plaza by about a third and misses half the people on the sparse overpass. yolo11s fixes both; its weakest clip is one market scene (00099, about 231 people) where it still undercounts.

yolo11s run: one A40 on RunPod, 5 hours, 43 passes (best at pass 25, check-clip mAP50 0.488 vs 0.449 for yolo11n). Worker speed on the laptop (Apple M5, tracking, 1920 px, 417-person frame): yolo11n 15.9 frames/s, yolo11s 7.6 frames/s. Total cloud cost for both runs: $6.38.

Build: `eval/tools/build_dronecrowd.py` then `eval/tools/build_extra.py` (both run on the pod from the original downloads).
